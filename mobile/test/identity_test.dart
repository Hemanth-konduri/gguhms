import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import '../lib/api.dart';
import '../lib/screens/identity_screen.dart';

class FakeApi extends Api {
  final requests = <Map<String, dynamic>>[];
  @override
  Future<dynamic> get(String path) async => {
        'reviews': requests,
        'biometrics_enabled': false,
        'consent_status': 'none'
      };
  @override
  Future<dynamic> post(String path, [Map<String, dynamic>? body]) async {
    expect(path, '/biometrics/reviews');
    requests.add({...body!, 'status': 'pending', 'submitted_at': '2026-12-21'});
  }
}

void main() {
  testWidgets('Manual fallback works without face access', (tester) async {
    final api = FakeApi();
    await tester.pumpWidget(MaterialApp(home: IdentityScreen(api)));
    await tester.pumpAndSettle();
    expect(find.text('Review consent'), findsNothing);
    expect(find.text('Face checks are currently disabled.'), findsOneWidget);
    await tester.tap(find.text('Request in-person check'));
    await tester.pumpAndSettle();
    expect(api.requests.single['kind'], 'manual');
    expect(find.text('Request an appeal'), findsNothing);
    expect(find.text('manual · pending'), findsOneWidget);
  });
}
