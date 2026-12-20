// Launched by backend/tests/mobile_acceptance.py with a disposable API.
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hostel_attendance/api.dart';
import 'package:hostel_attendance/config.dart';
import 'package:hostel_attendance/session.dart';
import 'package:hostel_attendance/location_check.dart';
import 'package:geolocator/geolocator.dart';

Future<void> login(Session s, {bool staff = false}) async {
  final id = staff ? 'wa@test.edu' : '21cs001';
  final otp =
      await s.requestOtp(id, password: staff ? 'warden-password-1' : null);
  await s.verifyOtp(id, otp!, isStudent: !staff);
}

void main() {
  test('Flutter session and device changes against FastAPI', () async {
    expect(Uri.parse(apiUrl).host, '127.0.0.1');
    FlutterSecureStorage.setMockInitialValues({});
    final first = Session();
    await login(first);
    expect(first.role, 'student');
    final challenge = await first.api.post('/location/challenge', {});
    final fix = Position(
        latitude: 17.0005,
        longitude: 81.0005,
        timestamp: DateTime.now(),
        accuracy: 4,
        altitude: 0,
        altitudeAccuracy: 0,
        heading: 0,
        headingAccuracy: 0,
        speed: 0,
        speedAccuracy: 0);
    expect(
        await submitLocation(
            first.api, challenge['nonce'], fix, '10:22:33:44:55:66'),
        'VERIFIED');
    final restored = Session();
    await restored.start();
    expect(restored.loggedIn, isTrue);
    final before = restored.api.tokens!;
    expect(
        await Future.wait([restored.api.renewOnce(), restored.api.renewOnce()]),
        [true, true]);
    expect(restored.api.tokens!.refresh != before.refresh, isTrue);
    final current = restored.api.tokens!;
    restored.api.tokens =
        Tokens('expired', current.refresh, current.role, current.name);
    expect((await restored.api.get('/auth/me'))['role'], 'student');
    final revoked = Api()..tokens = restored.api.tokens;
    await restored.logout();
    final signedOut = Session();
    await signedOut.start();
    expect(signedOut.loggedIn, isFalse);
    expect(await revoked.renewOnce(), isFalse);
    await login(restored);
    expect(restored.loggedIn, isTrue);

    FlutterSecureStorage.setMockInitialValues({});
    final warden = Session();
    await login(warden, staff: true);
    expect(warden.role, 'warden');
    expect((await warden.api.get('/students'))['total'], 1);
    FlutterSecureStorage.setMockInitialValues({});
    final replacement = Session();
    for (final approve in [false, true]) {
      await expectLater(
          login(replacement),
          throwsA(isA<ApiException>()
              .having((e) => e.code, 'code', 'DEVICE_CHANGE_PENDING')));
      expect(replacement.loggedIn, isFalse);
      final requests = await warden.api
          .get('/device-change-requests?status=pending') as List;
      await warden.api.post(
          '/device-change-requests/${requests.single['id']}/decision',
          {'approve': approve, 'note': 'Test decision'});
      if (!approve)
        expect((await restored.api.get('/auth/me'))['role'], 'student');
    }
    await expectLater(restored.api.get('/auth/me'),
        throwsA(isA<ApiException>().having((e) => e.status, 'status', 401)));
    expect(restored.loggedIn, isFalse);
    await login(replacement);
    expect(replacement.role, 'student');
    await replacement.logout();
    await warden.logout();
  });
}
