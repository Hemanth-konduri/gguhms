import 'dart:convert';
import 'dart:io';

import 'package:camera/camera.dart';
import 'package:cryptography/cryptography.dart';
import 'package:flutter/material.dart';

import '../api.dart';
import '../config.dart';
import '../device_key.dart';

class IdentityScreen extends StatefulWidget {
  const IdentityScreen(this.api, {super.key});
  final Api api;
  @override
  State<IdentityScreen> createState() => _IdentityState();
}

class _IdentityState extends State<IdentityScreen> {
  Map<String, dynamic>? state;
  bool busy = false;
  String? message;
  @override
  void initState() {
    super.initState();
    run();
  }

  Future<void> run([Future<String?> Function()? action]) async {
    if (busy) return;
    setState(() {
      busy = true;
      message = null;
    });
    try {
      final result = await action?.call();
      if (!mounted) return;
      state = await widget.api.get('/biometrics/consent');
      message = result;
    } on ApiException catch (e) {
      message = e.message;
    } catch (_) {
      message =
          'Unable to complete the check. Refresh or ask your warden for help.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> request(String kind) => run(() async {
        await widget.api.post('/biometrics/reviews', {'kind': kind});
        return kind == 'manual'
            ? 'Bring your university ID to your warden.'
            : 'Sent to the Super Admin for review.';
      });

  Future<void> consent(bool grant) async {
    final version = state!['active_consent_version'];
    final ok = await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
                title: Text(grant ? 'Allow face checks?' : 'Withdraw consent?'),
                content: Text(grant
                    ? 'Notice v$version\n\n${state!["notice"]}'
                    : 'Your face template will be deleted. Consent and review records remain. You can still request an in-person check.'),
                actions: [
                  TextButton(
                      onPressed: () => Navigator.pop(context, false),
                      child: const Text('Cancel')),
                  FilledButton(
                      onPressed: () => Navigator.pop(context, true),
                      child: Text(grant ? 'I agree' : 'Withdraw'))
                ]));
    if (ok != true || !mounted) return;
    await run(() async {
      await widget.api.post('/biometrics/consent', {
        'decision': grant ? 'granted' : 'withdrawn',
        'consent_version': version
      });
      return grant ? 'Consent recorded.' : 'Consent withdrawn.';
    });
  }

  Future<void> capture(String purpose) => run(() async {
        if (!apiUrl.startsWith('https://'))
          return 'Face checks require a secure HTTPS connection.';
        final cameras = await availableCameras();
        final front = cameras
            .firstWhere((c) => c.lensDirection == CameraLensDirection.front);
        final challenge = await widget.api
            .post('/biometrics/challenge', {'purpose': purpose});
        if (!mounted) return null;
        final frames = await Navigator.push<List<String>>(
            context,
            MaterialPageRoute(
                builder: (_) =>
                    _Capture(front, List<String>.from(challenge['poses']))));
        if (frames == null || !mounted) return 'Check cancelled.';
        final hash = await Sha256().hash(utf8.encode(frames.join('.')));
        final digest =
            hash.bytes.map((b) => b.toRadixString(16).padLeft(2, '0')).join();
        final nonce = challenge['nonce'];
        final signature = await (await DeviceKey.load())
            .signBase64('face-v1:$purpose:$nonce:$digest');
        if (!mounted) return null;
        final result = await widget.api.post('/biometrics/capture',
            {'nonce': nonce, 'signature': signature, 'frames': frames});
        return result['status'] == 'verified'
            ? 'Identity verified. No attendance was marked.'
            : 'Ask your supervising warden to confirm enrollment.';
      });

  @override
  Widget build(BuildContext context) {
    final data = state;
    final reviews = data?['reviews'] as List? ?? [];
    final pending = reviews.any((r) => r['status'] == 'pending');
    final enrolled = data?['enrolled'] == true;
    final enabled = data?['biometrics_enabled'] == true;
    final granted = data?['consented_for_current_version'] == true;
    return Scaffold(
        appBar: AppBar(title: const Text('Identity checks'), actions: [
          IconButton(
              onPressed: busy ? null : () => run(),
              icon: const Icon(Icons.refresh),
              tooltip: 'Refresh')
        ]),
        body: ListView(padding: const EdgeInsets.all(20), children: [
          if (busy) const LinearProgressIndicator(),
          if (message != null)
            Text(message!, style: Theme.of(context).textTheme.titleMedium),
          if (data != null) ...[
            Text('In-person review',
                style: Theme.of(context).textTheme.titleLarge),
            const Text(
                'Show your university ID to your warden. For a disputed result, ask the Super Admin to review it. These checks do not mark attendance.'),
            if (!pending) ...[
              FilledButton(
                  onPressed: busy ? null : () => request('manual'),
                  child: const Text('Request in-person check')),
              TextButton(
                  onPressed: busy ? null : () => request('appeal'),
                  child: const Text('Request an appeal')),
            ] else
              const Text(
                  'Your request is pending. Refresh to see the decision.'),
            const Divider(height: 32),
            Text('Optional face checks',
                style: Theme.of(context).textTheme.titleLarge),
            if (!enabled) const Text('Face checks are currently disabled.'),
            if (enabled) Text(data['notice']),
            if (enabled && !granted)
              OutlinedButton(
                  onPressed: busy ? null : () => consent(true),
                  child: const Text('Review consent')),
            if (enabled && granted && !pending) ...[
              Text(enrolled
                  ? 'Face enrollment confirmed.'
                  : 'Enroll with your warden present. Have your university ID ready.'),
              FilledButton(
                  onPressed: busy
                      ? null
                      : () => capture(enrolled ? 'verify' : 'enroll'),
                  child: Text(enrolled
                      ? 'Check identity'
                      : 'Start supervised enrollment')),
            ],
            if (data['consent_status'] == 'granted')
              TextButton(
                  onPressed: busy ? null : () => consent(false),
                  child: const Text('Withdraw consent')),
            if (reviews.isNotEmpty) ...[
              const Divider(height: 32),
              Text('Recent requests',
                  style: Theme.of(context).textTheme.titleLarge),
              for (final r in reviews)
                ListTile(
                    contentPadding: EdgeInsets.zero,
                    title: Text("${r['kind']} · ${r['status']}"),
                    subtitle: Text(r['outcome'] ??
                        r['submitted_at'].toString().split('T').first)),
            ],
          ]
        ]));
  }
}

class _Capture extends StatefulWidget {
  const _Capture(this.front, this.poses);
  final CameraDescription front;
  final List<String> poses;
  @override
  State<_Capture> createState() => _CaptureState();
}

class _CaptureState extends State<_Capture> with WidgetsBindingObserver {
  late final CameraController camera;
  final frames = <String>[];
  bool busy = true;
  bool closing = false;
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    camera = CameraController(widget.front, ResolutionPreset.medium,
        enableAudio: false);
    start();
  }

  Future<void> start() async {
    try {
      await camera.initialize();
      if (mounted) setState(() => busy = false);
    } catch (_) {
      close();
    }
  }

  void close([List<String>? result]) {
    if (!mounted || closing || ModalRoute.of(context)?.isCurrent != true)
      return;
    closing = true;
    Navigator.pop(context, result);
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.paused || state == AppLifecycleState.hidden)
      close();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    camera.dispose();
    super.dispose();
  }

  Future<void> take() async {
    setState(() => busy = true);
    try {
      final file = await camera.takePicture();
      try {
        frames.add(base64Encode(await file.readAsBytes()));
      } finally {
        await File(file.path).delete();
      }
      if (!mounted) return;
      if (frames.length == widget.poses.length) {
        close(frames);
      } else {
        setState(() => busy = false);
      }
    } catch (_) {
      close();
    }
  }

  @override
  Widget build(BuildContext context) {
    final pose = widget.poses[frames.length.clamp(0, widget.poses.length - 1)];
    return Scaffold(
        appBar: AppBar(title: const Text('Face check')),
        body: SafeArea(
            child: Column(children: [
          Expanded(
              child: Center(
                  child: camera.value.isInitialized
                      ? CameraPreview(camera)
                      : const CircularProgressIndicator())),
          Text(
              pose == 'center'
                  ? 'Look straight ahead'
                  : 'Turn slightly to your $pose',
              style: Theme.of(context).textTheme.titleLarge),
          const Text('Keep both eyes visible. Finish within 90 seconds.'),
          FilledButton(
              onPressed: busy ? null : take,
              child: Text('Take photo ${(frames.length + 1).clamp(1, 3)} of 3'))
        ])));
  }
}
