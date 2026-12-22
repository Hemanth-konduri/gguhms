import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hostel_attendance/api.dart';
import 'package:hostel_attendance/screens/gate_home.dart';
import 'package:hostel_attendance/screens/leaves_screen.dart';
import 'package:hostel_attendance/session.dart';
import 'package:qr_flutter/qr_flutter.dart';

const ticket = {
  'id': 'pass',
  'student_name': 'Example Resident',
  'hostel_name': 'River',
  'pass_code': 'HL-261222-ABCD1234',
  'roll_number': 'TEST01',
  'kind': 'home_leave',
  'departure_at': '2026-12-22T01:30:00Z',
  'expected_return_at': '2026-12-23T03:00:00Z',
  'destination': 'Home',
  'reason': 'Family',
  'revision': 3,
  'status': 'approved',
};

class LeaveApi extends Api {
  final writes = <String>[];
  @override
  Future<dynamic> get(String path) async {
    if (path == '/leaves/outings') return [];
    if (path == '/leaves/requests/mine') return [ticket];
    if (path.endsWith('/qr')) return {...ticket, 'qr_token': 'signed'};
    if (path.startsWith('/leaves/requests?'))
      return {
        'total': 1,
        'items': [
          {...ticket, 'status': 'pending', 'parent_phone': '1234567890'}
        ]
      };
    if (path == '/gate/active')
      return {
        'currently_out': [],
        'ready_to_depart': [ticket]
      };
    throw StateError(path);
  }

  @override
  Future<dynamic> post(String path, [Map<String, dynamic>? body]) async {
    writes.add(path);
    if (path == '/gate/lookup') {
      expect(body?['q'], 'TEST01');
      return [ticket];
    }
    if (path.endsWith('checkout'))
      expect(body, {'expected_revision': 3, 'checked_id': true});
    return {...ticket, 'status': 'out'};
  }
}

class GuardSession extends Session {
  @override
  final LeaveApi api = LeaveApi();
}

void narrow(WidgetTester tester) {
  tester.view.devicePixelRatio = 1;
  tester.view.physicalSize = const Size(320, 640);
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
}

void main() {
  testWidgets('Student shows signed QR without revealing token as text',
      (tester) async {
    narrow(tester);
    await tester.pumpWidget(MaterialApp(home: StudentLeavesScreen(LeaveApi())));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Gate Pass'));
    await tester.tap(find.text('Gate Pass'));
    await tester.pumpAndSettle();
    expect(find.byType(QrImageView), findsOneWidget);
    expect(find.text('signed'), findsNothing);
    expect(tester.takeException(), isNull);
  });
  testWidgets(
      'Guardian call requires confirmation and uses the current revision',
      (tester) async {
    narrow(tester);
    final api = LeaveApi();
    await tester.pumpWidget(MaterialApp(home: WardenLeavesScreen(api)));
    await tester.pumpAndSettle();
    expect(find.textContaining('1234567890'), findsOneWidget);
    expect(find.textContaining('07:00 IST'), findsOneWidget);
    await tester.tap(find.text('Parent YES'));
    await tester.pumpAndSettle();
    expect(api.writes, isEmpty);
    await tester.tap(find.text('Confirm'));
    await tester.pumpAndSettle();
    expect(api.writes, ['/leaves/requests/pass/parent-verify']);
    expect(tester.takeException(), isNull);
  });
  testWidgets('Guard looks up an exact ID and confirms a physical check',
      (tester) async {
    narrow(tester);
    final session = GuardSession()
      ..profile = {'role': 'gate_security', 'name': 'Gate'};
    await tester.pumpWidget(ProviderScope(
        overrides: [sessionProvider.overrideWith((_) => session)],
        child: const MaterialApp(home: GateHome())));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField), 'TEST01');
    await tester.tap(find.text('Verify'));
    await tester.pumpAndSettle();
    await tester.scrollUntilVisible(find.text('Mark OUT').hitTestable(), 110,
        scrollable: find.byType(Scrollable).first);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Mark OUT'));
    await tester.pumpAndSettle();
    expect(session.api.writes, ['/gate/lookup']);
    await tester.tap(find.text('Confirm'));
    await tester.pumpAndSettle();
    expect(session.api.writes.last, '/gate/passes/pass/checkout');
    expect(tester.takeException(), isNull);
  });
}
