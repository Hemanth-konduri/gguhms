import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:flutter_localizations/flutter_localizations.dart';
import 'screens/gate_home.dart';
import 'screens/login_screen.dart';
import 'screens/student_home.dart';
import 'screens/warden_home.dart';
import 'session.dart';
import 'strings.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await restoreLanguage();
  runApp(const ProviderScope(child: HostelApp()));
}

class HostelApp extends ConsumerWidget {
  const HostelApp({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final session = ref.watch(sessionProvider);
    Widget home;
    if (!session.ready) {
      home = const Scaffold(body: Center(child: CircularProgressIndicator()));
    } else if (!session.loggedIn) {
      home = const LoginScreen();
    } else if (session.role == 'student') {
      home = const StudentHome();
    } else if (session.role == 'gate_security') {
      home = const GateHome();
    } else {
      home = const WardenHome();
    }
    return ValueListenableBuilder<String>(
        valueListenable: language,
        builder: (context, code, _) => MaterialApp(
              key: ValueKey(session.profile?['id']),
              locale: Locale(code),
              supportedLocales: const [
                Locale('en'),
                Locale('te'),
                Locale('hi')
              ],
              localizationsDelegates: GlobalMaterialLocalizations.delegates,
              title: t('appTitle'),
              debugShowCheckedModeBanner: false,
              builder: (_, child) => PrivacyCover(child: child!),
              theme: ThemeData(
                  colorScheme:
                      ColorScheme.fromSeed(seedColor: const Color(0xFF432070))
                          .copyWith(
                              primary: const Color(0xFF432070),
                              secondary: const Color(0xFFAA1942)),
                  scaffoldBackgroundColor: Colors.white,
                  filledButtonTheme: FilledButtonThemeData(
                      style: FilledButton.styleFrom(
                    minimumSize: const Size(0, 50),
                    backgroundColor: const Color(0xFFAA1942),
                    shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(10)),
                  )),
                  useMaterial3: true),
              home: KeyedSubtree(key: ValueKey(code), child: home),
            ));
  }
}

/// Keep navigation and form state, but hide the entire navigator including dialogs.
class PrivacyCover extends StatefulWidget {
  const PrivacyCover({required this.child, super.key});
  final Widget child;

  @override
  State<PrivacyCover> createState() => _PrivacyCoverState();
}

class _PrivacyCoverState extends State<PrivacyCover>
    with WidgetsBindingObserver {
  bool covered = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    final initial = WidgetsBinding.instance.lifecycleState;
    covered = initial != null && initial != AppLifecycleState.resumed;
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    final next = state != AppLifecycleState.resumed;
    if (next != covered) setState(() => covered = next);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Stack(fit: StackFit.expand, children: [
        Offstage(offstage: covered, child: widget.child),
        if (covered)
          const ColoredBox(
            color: Colors.white,
            child: Center(
              child:
                  Icon(Icons.lock_outline, color: Color(0xff432070), size: 40),
            ),
          ),
      ]);
}
