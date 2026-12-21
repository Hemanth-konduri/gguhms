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
    if (path.startsWith('/students?')) return {'total': 0, 'items': []};
    if (path.startsWith('/device-change-requests')) return [];
    throw StateError(path);
  }
}

class ShiftSession extends Session {
  @override
  final ShiftApi api = ShiftApi();
}

void main() {
  testWidgets(
      'Only whole-hostel coverage enables surveys and expiry removes access',
      (tester) async {
    final session = ShiftSession()..profile = {'role': 'warden'};
    await tester.pumpWidget(ProviderScope(
        overrides: [sessionProvider.overrideWith((_) => session)],
        child: const MaterialApp(home: WardenHome())));
    await tester.pumpAndSettle();
    expect(find.textContaining('05:31 IST'), findsOneWidget);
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
