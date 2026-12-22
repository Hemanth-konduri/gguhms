import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'api.dart';
import 'alerts.dart';
import 'device_key.dart';

/// Login state for the whole app.
class Session extends ChangeNotifier {
  Session() {
    api.onSessionLost = () {
      clearPush();
      profile = null;
      notifyListeners();
    };
  }

  final api = Api();
  bool ready = false;
  Map<String, dynamic>? profile; // result of GET /auth/me

  bool get loggedIn => api.tokens != null && profile != null;
  String get role => profile?['role'] ?? '';

  Future<void> start() async {
    try {
      await api.restore();
    } on Exception {
      // Leave encrypted data untouched if the OS has locked storage.
      ready = true;
      notifyListeners();
      return;
    }
    if (api.tokens != null) {
      try {
        profile = Map<String, dynamic>.from(await api.get('/auth/me'));
      } on ApiException catch (e) {
        // offline: stay on the login screen; a 401 has already cleared the tokens
        if (e.code != 'NETWORK') await api.saveTokens(null);
      }
    }
    ready = true;
    notifyListeners();
  }

  /// Returns the test-mode OTP when the server runs with DEV_MODE=true, otherwise null.
  Future<String?> requestOtp(String identifier, {String? password}) async {
    final r = await api.post(
        '/auth/otp/request', {'identifier': identifier, 'password': password});
    return r['dev_otp'] as String?;
  }

  Future<void> verifyOtp(String identifier, String otp,
      {required bool isStudent}) async {
    final body = <String, dynamic>{'identifier': identifier, 'otp': otp};
    if (isStudent) {
      final key = await DeviceKey.load();
      body['device'] = await key.loginProof(identifier, otp);
    }
    final r = await api.post('/auth/otp/verify', body);
    await api.saveTokens(Tokens.fromJson(Map<String, dynamic>.from(r)));
    profile = Map<String, dynamic>.from(await api.get('/auth/me'));
    notifyListeners();
  }

  Future<void> refreshProfile() async {
    final previous = profile;
    if (previous == null) return;
    final fresh = Map<String, dynamic>.from(await api.get('/auth/me'));
    if (identical(previous, profile) && fresh['id'] == previous['id']) {
      profile = fresh;
      notifyListeners();
    }
  }

  Future<void> logout() async {
    if (role == 'student') await clearPush();
    await api.finishRenewal();
    final refresh = api.tokens?.refresh;
    if (refresh != null) {
      try {
        await api.post('/auth/logout', {'refresh_token': refresh});
      } on ApiException {
        // ignore: logging out locally is enough
      }
    }
    await api.saveTokens(null);
    profile = null;
    notifyListeners();
  }
}

final sessionProvider =
    ChangeNotifierProvider<Session>((ref) => Session()..start());
