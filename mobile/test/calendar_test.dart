import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import '../lib/api.dart';
import '../lib/screens/calendar.dart';
import '../lib/strings.dart';

class CalendarApi extends Api {
  bool submitted = false;
  @override
  Future<dynamic> get(String path) async {
    final args = Uri.parse(path).queryParameters;
    final date = '${args['year']}-${args['month']!.padLeft(2, '0')}-01';
    return {
      'totals': {
        'rate': 50.0,
        'present': 1,
        'late': 0,
        'absent': 1,
        'leave': 0
      },
      'items': [
        for (int i = 0; i < 2; i++)
          {
            'id': 'c$i',
            'status': i == 0 ? 'absent' : 'present',
            'revision': 1,
            'start': '${date}T${i == 0 ? '20' : '08'}:00:00+05:30',
            'finalized': true,
            'review': submitted && i == 0 ? 'pending' : null,
            'can_request': !submitted && i == 0
          }
      ]
    };
  }

  @override
  Future<dynamic> post(String path, [Map<String, dynamic>? body]) async {
    expect(path, '/student-calendar/requests/c0');
    expect(body, {'revision': 1, 'reason': 'Check register'});
    submitted = true;
  }
}

void main() {
  for (final code in ['en', 'te', 'hi']) {
    testWidgets('Personal calendar, multiple calls and correction in $code',
        (tester) async {
      language.value = code;
      addTearDown(() => language.value = 'en');
      tester.view.physicalSize = const Size(320, 700);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetDevicePixelRatio);
      addTearDown(tester.view.resetPhysicalSize);
      final api = CalendarApi();
      await tester.pumpWidget(MaterialApp(
          locale: Locale(code),
          supportedLocales: [Locale(code)],
          localizationsDelegates: GlobalMaterialLocalizations.delegates,
          home: Scaffold(body: AttendanceCalendar(api))));
      await tester.pumpAndSettle();
      expect(find.text('50.0%'), findsOneWidget);
      await tester.tap(find.byTooltip(t('prev')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('1'));
      await tester.pumpAndSettle();
      final button = find.text(t('correction'));
      await tester.scrollUntilVisible(button.hitTestable(), 100);
      await tester.scrollUntilVisible(
          find.text(t('present')).hitTestable(), 80);
      expect(find.text(t('present')), findsOneWidget);
      await tester.ensureVisible(button);
      await tester.pumpAndSettle();
      await tester.tap(button);
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextField), 'Check register');
      await tester.pumpAndSettle();
      await tester.tap(find.text(t('submit')));
      await tester.pumpAndSettle();
      expect(api.submitted, true);
      expect(tester.takeException(), isNull);
    });
  }
}
