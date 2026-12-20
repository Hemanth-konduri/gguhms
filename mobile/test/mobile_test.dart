import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hostel_attendance/config.dart';
import 'package:hostel_attendance/screens/login_screen.dart';
import 'package:hostel_attendance/session.dart';

class FakeSession extends Session {
  String? identifier;
  String? password;
  bool? student;
  @override
  Future<String?> requestOtp(String identifier, {String? password}) async {
    this.identifier = identifier;
    this.password = password;
    return '123456';
  }

  @override
  Future<void> verifyOtp(String identifier, String otp,
      {required bool isStudent}) async {
    student = isStudent;
  }
}

void main() {
  test('local HTTP is restricted to debug and known loopback routes', () {
    for (final host in ['localhost', '10.0.2.2', '127.0.0.1']) {
      final url = 'http://$host:8000/api/v1';
      expect(validateApiUrl(url, debug: true), url);
      expect(() => validateApiUrl(url, debug: false), throwsStateError);
    }
    for (final url in [
      'http://campus.test/api/v1',
      'https://user:pass@campus.test',
      'file:///secret',
      'https://campus.test?secret=1',
      ''
    ]) {
      expect(() => validateApiUrl(url, debug: true), throwsStateError);
    }
    expect(validateApiUrl('https://campus.test/api/v1/', debug: false),
        'https://campus.test/api/v1');
  });

  for (final student in [true, false]) {
    testWidgets(student ? 'student OTP flow' : 'warden password and OTP flow',
        (tester) async {
      final session = FakeSession();
      await tester.pumpWidget(ProviderScope(
          overrides: [sessionProvider.overrideWith((_) => session)],
          child: const MaterialApp(home: LoginScreen())));
      if (!student) {
        await tester.tap(find.text('Warden'));
        await tester.pumpAndSettle();
      }
      final id = student ? '23CS001' : 'warden@example.edu';
      await tester.enterText(find.byType(TextField).first, id);
      if (!student)
        await tester.enterText(find.byType(TextField).last, 'test-password');
      await tester.tap(find.text('Send code'));
      await tester.pumpAndSettle();
      expect(session.identifier, id);
      expect(session.password, student ? null : 'test-password');
      expect(find.textContaining('123456'), findsOneWidget);
      await tester.enterText(find.byType(TextField), '123');
      await tester.tap(find.text('Sign in'));
      await tester.pumpAndSettle();
      expect(session.student, isNull);
      await tester.enterText(find.byType(TextField), '123456');
      await tester.tap(find.text('Sign in'));
      await tester.pumpAndSettle();
      expect(session.student, student);
    });
  }
}
