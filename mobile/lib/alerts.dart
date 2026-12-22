import 'dart:async';
import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter/material.dart';
import 'api.dart';
import 'strings.dart';

const client = FirebaseOptions(
    apiKey: String.fromEnvironment('FCM_API_KEY'),
    appId: String.fromEnvironment('FCM_APP_ID'),
    messagingSenderId: String.fromEnvironment('FCM_SENDER_ID'),
    projectId: String.fromEnvironment('FCM_PROJECT_ID'));
bool get configured => [
      client.apiKey,
      client.appId,
      client.messagingSenderId,
      client.projectId
    ].every((v) => v.isNotEmpty);
Future<void> clearPush() async {
  if (!configured || Firebase.apps.isEmpty) return;
  try {
    await FirebaseMessaging.instance
        .deleteToken()
        .timeout(const Duration(seconds: 5));
  } catch (_) {}
}

class Alerts extends StatefulWidget {
  const Alerts({super.key, required this.api, required this.child});
  final Api api;
  final Widget child;
  @override
  State<Alerts> createState() => _AlertsState();
  static Widget controls(BuildContext context) {
    context.dependOnInheritedWidgetOfExactType<_AlertStateScope>();
    return context.findAncestorStateOfType<_AlertsState>()!.controls();
  }
}

class AlertControls extends StatelessWidget {
  const AlertControls({super.key});
  @override
  Widget build(BuildContext context) => Alerts.controls(context);
}

class _AlertsState extends State<Alerts> with WidgetsBindingObserver {
  static const path = '/student-calendar/preferences';
  bool reminders = false, results = false, busy = false, available = false;
  String? error;
  StreamSubscription<String>? rotation;
  StreamSubscription<RemoteMessage>? foreground;
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    if (configured) sync();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    rotation?.cancel();
    foreground?.cancel();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed && configured && !busy) sync();
  }

  Future<void> sync() async {
    setState(() {
      busy = true;
      error = null;
    });
    try {
      final state = await widget.api.get(path);
      if (!mounted) return;
      available = state['available'];
      reminders = state['reminders'];
      results = state['results'];
      if (available && (reminders || results))
        await update(reminders, results, prompt: false);
    } catch (_) {
      error = t('failed');
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> update(bool remind, bool result,
      {bool prompt = true, String? token}) async {
    setState(() {
      busy = true;
      error = null;
    });
    try {
      if (remind || result) {
        if (Firebase.apps.isEmpty)
          await Firebase.initializeApp(options: client);
        if (!mounted) return;
        final messaging = FirebaseMessaging.instance;
        final permission = prompt
            ? await messaging.requestPermission()
            : await messaging.getNotificationSettings();
        if (!mounted) return;
        if (permission.authorizationStatus != AuthorizationStatus.authorized &&
            permission.authorizationStatus != AuthorizationStatus.provisional) {
          await update(false, false);
          error = t('denied');
          return;
        }
        token ??= await messaging.getToken();
        if (token == null) throw StateError('token unavailable');
        rotation ??= messaging.onTokenRefresh.listen((v) {
          if (mounted && !busy && (reminders || results))
            unawaited(update(reminders, results, prompt: false, token: v));
        }, onError: (_) {
          if (mounted) setState(() => error = t('failed'));
        });
        foreground ??= FirebaseMessaging.onMessage.listen((_) {
          if (mounted && (reminders || results))
            ScaffoldMessenger.of(context)
                .showSnackBar(SnackBar(content: Text(t('generic'))));
        });
      }
      if (!mounted) return;
      await widget.api.post(path, {
        'language': language.value,
        'reminders': remind,
        'results': result,
        'token': token
      });
      reminders = remind;
      results = result;
      if (!remind && !result) await clearPush();
    } catch (_) {
      error = t('failed');
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Widget controls() =>
      Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(t('alerts'), style: Theme.of(context).textTheme.titleMedium),
        if (busy) const LinearProgressIndicator(),
        if (error != null) ...[
          Text(error!),
          TextButton(onPressed: busy ? null : sync, child: Text(t('retry')))
        ],
        if (!available && !busy && error == null) Text(t('disabled')),
        if (available) ...[
          SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: Text(t('reminders')),
              value: reminders,
              onChanged: busy ? null : (v) => update(v, results)),
          SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: Text(t('results')),
              value: results,
              onChanged: busy ? null : (v) => update(reminders, v)),
        ]
      ]);
  @override
  Widget build(BuildContext context) =>
      _AlertStateScope(revision: Object(), child: widget.child);
}

class _AlertStateScope extends InheritedWidget {
  const _AlertStateScope({required this.revision, required super.child});
  final Object revision;
  @override
  bool updateShouldNotify(_AlertStateScope oldWidget) =>
      revision != oldWidget.revision;
}
