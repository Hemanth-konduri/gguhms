import 'dart:async';
import 'dart:convert';
import 'dart:io' show SocketException;

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:http/http.dart' as http;

import 'config.dart';
import 'strings.dart';

class ApiException implements Exception {
  ApiException(this.status, this.code, this.message);
  final int status;
  final String code;
  final String message;
  @override
  String toString() => message;
}

class Tokens {
  Tokens(this.access, this.refresh, this.role, this.name);
  final String access;
  final String refresh;
  final String role;
  final String name;

  factory Tokens.fromJson(Map<String, dynamic> j) =>
      Tokens(j['access_token'], j['refresh_token'], j['role'], j['name']);
  Map<String, dynamic> toJson() => {
        'access_token': access,
        'refresh_token': refresh,
        'role': role,
        'name': name
      };
}

/// HTTP client: attaches the access token, renews it once on 401, and turns
/// server errors into [ApiException] with the server's plain-language message.
class Api {
  static const _storage = FlutterSecureStorage(
      iOptions:
          IOSOptions(accessibility: KeychainAccessibility.unlocked_this_device),
      aOptions: AndroidOptions(encryptedSharedPreferences: true));
  static const _tokensKey = 'tokens';

  int _generation = 0;
  Future<void> _pendingWrite = Future.value();
  Tokens? tokens;
  void Function()? onSessionLost;

  Future<void> restore() async {
    final generation = _generation;
    await _pendingWrite;
    final saved = await _storage.read(key: _tokensKey);
    if (generation == _generation && saved != null) {
      tokens = Tokens.fromJson(jsonDecode(saved));
    }
  }

  Future<void> saveTokens(Tokens? value) async {
    _generation++;
    tokens = value;
    await _persist(value);
  }

  // Keep logout and account changes ordered behind any in-flight token rotation.
  Future<void> _persist(Tokens? value) {
    final write = _pendingWrite.then((_) => value == null
        ? _storage.delete(key: _tokensKey)
        : _storage.write(key: _tokensKey, value: jsonEncode(value.toJson())));
    _pendingWrite = write.catchError((Object _) {});
    return write;
  }

  Future<dynamic> get(String path) => _send('GET', path);
  Future<dynamic> post(String path, [Map<String, dynamic>? body]) =>
      _send('POST', path, body);
  Future<dynamic> patch(String path, [Map<String, dynamic>? body]) =>
      _send('PATCH', path, body);

  Future<dynamic> _send(String method, String path,
      [Map<String, dynamic>? body, bool retried = false]) async {
    final generation = _generation;
    final sent = tokens;
    final request = http.Request(method, Uri.parse('$apiUrl$path'))
      ..followRedirects = false;
    request.headers['Content-Type'] = 'application/json';
    if (tokens != null)
      request.headers['Authorization'] = 'Bearer ${tokens!.access}';
    if (body != null) request.body = jsonEncode(body);

    http.Response response;
    try {
      response = await request
          .send()
          .then(http.Response.fromStream)
          .timeout(const Duration(seconds: 20));
    } on SocketException {
      throw ApiException(0, 'NETWORK', t('networkError'));
    } on TimeoutException {
      throw ApiException(0, 'NETWORK', t('networkError'));
    } on http.ClientException {
      throw ApiException(0, 'NETWORK', t('networkError'));
    }

    if (generation != _generation)
      throw ApiException(
          401, 'SESSION_CHANGED', 'Session changed. Please retry.');
    final isAuthCall = path.startsWith('/auth/otp') ||
        path == '/auth/refresh' ||
        path == '/auth/logout';
    if (response.statusCode == 401 &&
        sent != null &&
        tokens != null &&
        !retried &&
        !isAuthCall) {
      if ((sent != tokens || await renewOnce()) && generation == _generation)
        return _send(method, path, body, true);
      if (generation == _generation) await saveTokens(null);
      if (generation + 1 == _generation && tokens == null)
        onSessionLost?.call();
    }
    if ((response.statusCode >= 300 && response.statusCode < 400) ||
        response.statusCode >= 500) {
      throw ApiException(response.statusCode, 'NETWORK', t('networkError'));
    }
    dynamic decoded;
    try {
      if (response.bodyBytes.isNotEmpty)
        decoded = jsonDecode(utf8.decode(response.bodyBytes));
    } on FormatException {
      throw ApiException(response.statusCode, 'NETWORK', t('networkError'));
    }
    if (response.statusCode >= 400) {
      final detail = decoded is Map ? decoded['detail'] : null;
      if (detail is Map) {
        throw ApiException(
            response.statusCode, '${detail['code']}', '${detail['message']}');
      }
      throw ApiException(response.statusCode, 'ERROR',
          'Request failed (${response.statusCode}).');
    }
    return decoded;
  }

  Future<bool>? _renewing;
  Future<bool> renewOnce() => _renewing ??= _renew().whenComplete(() {
        _renewing = null;
      });
  Future<void> finishRenewal() async {
    try {
      await _renewing;
    } on ApiException {/* Continue local logout while offline. */}
  }

  Future<bool> _renew() async {
    final prior = tokens;
    final generation = _generation;
    if (prior == null) return false;
    try {
      final body =
          await post('/auth/refresh', {'refresh_token': prior.refresh});
      if (generation != _generation || prior != tokens) return false;
      final next = Tokens.fromJson(Map<String, dynamic>.from(body));
      await _persist(next);
      if (generation != _generation || prior != tokens) return false;
      tokens = next;
      return true;
    } on ApiException catch (e) {
      if (e.status == 401 || e.status == 403) return false;
      rethrow;
    }
  }
}
