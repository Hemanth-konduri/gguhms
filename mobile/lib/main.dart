import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:flutter_localizations/flutter_localizations.dart';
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
