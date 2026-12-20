import 'package:flutter/foundation.dart';

const _localHosts = {'10.0.2.2', 'localhost', '127.0.0.1'};

String validateApiUrl(String value, {required bool debug}) {
  final uri = Uri.tryParse(value);
  if (uri == null ||
      uri.host.isEmpty ||
      uri.userInfo.isNotEmpty ||
      uri.hasQuery ||
      uri.hasFragment ||
      (uri.scheme != 'https' &&
          !(debug && uri.scheme == 'http' && _localHosts.contains(uri.host)))) {
    throw StateError('Set API_URL to an HTTPS server including /api/v1.');
  }
  return value.replaceFirst(RegExp(r'/+$'), '');
}

String get apiUrl => validateApiUrl(
    const String.fromEnvironment('API_URL',
        defaultValue: 'http://10.0.2.2:8000/api/v1'),
    debug: kDebugMode);
