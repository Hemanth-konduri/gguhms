import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hostel_attendance/api.dart';
import 'package:hostel_attendance/screens/warden_home.dart';
import 'package:hostel_attendance/session.dart';

class ShiftApi extends Api {
  bool active = true;
  bool whole = false;

  @override
  Future<dynamic> get(String path) async {
    if (path == '/auth/me') {
      return {
        'hostel_ids': [],
        'server_time': '2030-01-01T00:00:00Z',
        'temporary_coverage': [
          if (active)
            {'block': whole ? null : 'A', 'ends_at': '2030-01-01T00:01:00Z'}
        ]
      };
    }
    if (path.startsWith('/leaves/requests')) return {'total': 0, 'items': []};
    if (path.startsWith('/students?')) return {'total': 0, 'items': []};
    if (path.startsWith('/reports/overview'))
      return {
        'blocks': [],
        'pending_beds': 0,
        'finalized': 0,
        'unfinished': 0,
        'totals': {'present': 0, 'late': 0, 'absent': 0, 'leave': 0}
      };
    if (path == '/attendance/rounds') return [];
    if (path.startsWith('/device-change-requests')) return [];
    throw StateError(path);
  }
}

class ShiftSession extends Session {
  @override
  final ShiftApi api = ShiftApi();
}

void main() {
  testWidgets('Chief dashboard opens read-only rounds on a narrow screen',
      (tester) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(320, 640);
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final session = ShiftSession()
      ..profile = {'role': 'chief_warden', 'name': 'Chief'};
    await tester.pumpWidget(ProviderScope(
        overrides: [sessionProvider.overrideWith((_) => session)],
        child: const MaterialApp(home: WardenHome())));
    await tester.pumpAndSettle();
    expect(find.textContaining('Read only'), findsOneWidget);
    await tester.scrollUntilVisible(
        find.text('View room rounds').hitTestable(), 110,
        scrollable: find.byType(Scrollable).first);
    await tester.pumpAndSettle();
    await tester.pumpAndSettle();
    await tester.tap(find.text('View room rounds'));
    await tester.pumpAndSettle();
    expect(find.textContaining('No open roll calls in your assigned'),
        findsOneWidget);
    expect(tester.takeException(), isNull);
  });
  testWidgets(
      'Only whole-hostel coverage enables surveys and expiry removes access',
      (tester) async {
    final session = ShiftSession()..profile = {'role': 'warden'};
    await tester.pumpWidget(ProviderScope(
        overrides: [sessionProvider.overrideWith((_) => session)],
        child: const MaterialApp(home: WardenHome())));
    await tester.pumpAndSettle();
    expect(find.textContaining('05:31 IST'), findsOneWidget);
    expect(find.text('Start room rounds'), findsOneWidget);
    expect(find.byIcon(Icons.explore), findsNothing);
    session.api.whole = true;
    await tester.tap(find.byIcon(Icons.refresh));
    await tester.pumpAndSettle();
    expect(find.byIcon(Icons.explore), findsOneWidget);
    session.api.active = false;
    await tester.pump(const Duration(minutes: 1));
    await tester.pumpAndSettle();
    expect(find.byIcon(Icons.explore), findsNothing);
    expect(find.textContaining('Temporary assignments'), findsNothing);
  });
}
