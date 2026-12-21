import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hostel_attendance/api.dart';
import 'package:hostel_attendance/screens/student_home.dart';
import 'package:hostel_attendance/session.dart';

class HousingApi extends Api {
  @override
  Future<dynamic> get(String path) async {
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
  final api = HousingApi();
}

void main() {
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
