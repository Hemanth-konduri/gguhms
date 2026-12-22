import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hostel_attendance/api.dart';
import 'package:hostel_attendance/screens/student_home.dart';
import 'package:hostel_attendance/session.dart';

class HousingApi extends Api {
  bool ready = false;
  @override
  Future<dynamic> get(String path) async {
    if (path == '/attendance/current')
      return ready
          ? {'status': 'ready', 'ends_at': '2027-01-01T17:00:00Z'}
          : {'status': 'unavailable'};
    if (path == '/attendance/latest')
      return {'starts_at': '2027-01-01T20:00:00Z', 'status': 'leave'};
    if (path.startsWith('/student-calendar')) return {'totals': {}};
    expect(path, '/auth/me');
    return {
      'id': 'student',
      'student': {
        'hostel': 'Hall',
        'block': 'A',
        'floor': 0,
        'room': '101',
        'bed': 2
      }
    };
  }
}

class HousingSession extends Session {
  @override
  final HousingApi api = HousingApi();
}

void main() {
  testWidgets('Open call preview never starts location automatically',
      (tester) async {
    final session = HousingSession()..profile = {'name': 'Student'};
    session.api.ready = true;
    await tester.pumpWidget(ProviderScope(
        overrides: [sessionProvider.overrideWith((_) => session)],
        child: const MaterialApp(home: StudentHome())));
    await tester.pumpAndSettle();
    expect(find.text('Roll call open until 22:30 IST'), findsOneWidget);
    expect(find.byType(AlertDialog), findsNothing);
    await tester.ensureVisible(find.text('Verify location'));
    await tester.tap(find.text('Verify location'));
    await tester.pumpAndSettle();
    expect(find.byType(AlertDialog), findsOneWidget);
    await tester.tap(find.text('Cancel'));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
  });
  testWidgets(
      'Student can find account actions and review the location prompt on a narrow phone',
      (tester) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(320, 640);
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final session = HousingSession()
      ..profile = {
        'id': 'student',
        'name': 'Ananya Rao',
        'email': 'pilot@example.edu',
        'student': {'hostel': 'APJ Abdul Kalam Hostel', 'roll_number': 'TEST01'}
      };
    await tester.pumpWidget(ProviderScope(
        overrides: [sessionProvider.overrideWith((_) => session)],
        child: const MaterialApp(home: StudentHome())));
    await tester.pumpAndSettle();
    expect(find.textContaining(', Ananya'), findsOneWidget);
    await tester.tap(find.text('Account'));
    await tester.pumpAndSettle();
    expect(find.text('TEST01'), findsOneWidget);
    await tester.scrollUntilVisible(find.text('Confirm email change'), 150);
    await tester.pumpAndSettle();
    expect(find.text('Confirm email change'), findsOneWidget);
    await tester.tap(find.text('Home'));
    await tester.pumpAndSettle();
    final roll = find.text('Check roll call');
    await tester.scrollUntilVisible(roll.hitTestable(), 120);
    await tester.pumpAndSettle();
    await tester.tap(roll);
    await tester.pumpAndSettle();
    expect(find.text('Latest roll call · 2027-01-02 01:30 IST\nOn leave'),
        findsOneWidget);
    final location = find.text('Check hostel location');
    await tester.scrollUntilVisible(location.hitTestable(), 120,
        scrollable: find.byType(Scrollable).first);
    await tester.pumpAndSettle();
    await tester.tap(location);
    await tester.pumpAndSettle();
    expect(find.widgetWithText(FilledButton, 'Check location'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets(
      'Refresh replaces a provisional label with the verified placement',
      (tester) async {
    final session = HousingSession()
      ..profile = {
        'id': 'student',
        'student': {'block': 'A', 'room': 'old'}
      };
    await tester.pumpWidget(ProviderScope(
        overrides: [sessionProvider.overrideWith((_) => session)],
        child: const MaterialApp(home: StudentHome())));
    await tester.pumpAndSettle();
    expect(find.text('No confirmed bed assignment'), findsOneWidget);
    await tester.tap(find.byTooltip('Refresh allocation'));
    await tester.pumpAndSettle();
    expect(find.text('Hall'), findsOneWidget);
    expect(find.textContaining('Floor 0'), findsOneWidget);
    expect(find.textContaining('Room 101 · Bed 2'), findsOneWidget);
  });
}
