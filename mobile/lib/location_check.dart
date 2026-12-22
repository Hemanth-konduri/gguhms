import 'strings.dart';
import 'package:geolocator/geolocator.dart';
import 'package:network_info_plus/network_info_plus.dart';

import 'api.dart';
import 'device_key.dart';

Future<String> submitLocation(
    Api api, String nonce, Position fix, String? accessPoint,
    {String? callId}) async {
  final lat = (fix.latitude * 1e7).round();
  final lng = (fix.longitude * 1e7).round();
  final accuracy = (fix.accuracy * 1000).ceil();
  final stamp = fix.timestamp.millisecondsSinceEpoch;
  final raw = accessPoint?.trim().toLowerCase() ?? '';
  final ap =
      RegExp(r'^(?:[a-f0-9]{2}:){5}[a-f0-9]{2}$').hasMatch(raw) ? raw : null;
  final key = await DeviceKey.load();
  final purpose = callId == null ? 'location-v1' : 'attendance-v1|$callId';
  final endpoint = callId == null ? '/location' : '/attendance/$callId';
  final proof = await key.signBase64(
      '$purpose|$nonce|$lat|$lng|$accuracy|$stamp|${fix.isMocked ? 1 : 0}|${ap ?? "-"}');
  final response = await api.post('$endpoint/verify', {
    'nonce': nonce,
    'lat_e7': lat,
    'lng_e7': lng,
    'accuracy_mm': accuracy,
    'timestamp_ms': stamp,
    'mock': fix.isMocked,
    'bssid': ap,
    'signature': proof,
  });
  if (callId != null && response['result'] == 'awaiting_identity') {
    return 'AWAITING_IDENTITY';
  }
  return response['reason'] as String;
}

Future<String> checkLocation(Api api, {String? callId}) async {
  if (!await Geolocator.isLocationServiceEnabled())
    return t('Turn on location services and try again.');
  var permission = await Geolocator.checkPermission();
  if (permission == LocationPermission.denied)
    permission = await Geolocator.requestPermission();
  if (permission != LocationPermission.always &&
      permission != LocationPermission.whileInUse) {
    return t('Allow precise location while using the app in phone settings.');
  }
  final endpoint = callId == null ? '/location' : '/attendance/$callId';
  final challenge = await api.post('$endpoint/challenge', {});
  final fix = await Geolocator.getCurrentPosition(
      locationSettings: const LocationSettings(
          accuracy: LocationAccuracy.best, timeLimit: Duration(seconds: 25)));
  if (!fix.accuracy.isFinite || fix.accuracy <= 0)
    return t('GPS accuracy unavailable. Try again.');
  String? wifi;
  try {
    wifi =
        await NetworkInfo().getWifiBSSID().timeout(const Duration(seconds: 5));
  } catch (_) {
    // Missing Wi-Fi evidence cannot produce a pass.
  }
  final result =
      await submitLocation(api, challenge['nonce'], fix, wifi, callId: callId);
  return {
        'AWAITING_IDENTITY': t(
            'Show your student ID to your warden within five minutes and before the roll call ends.'),
        'VERIFIED': t('Location verified for this check only.'),
        'MOCK_LOCATION': t('Simulated location detected. Contact your warden.'),
        'STALE_FIX':
            t('Check your phone clock and try again for a fresh GPS reading.'),
        'LOW_ACCURACY':
            t('Weak GPS signal. Move closer to a window and retry.'),
        'BOUNDARY_UNCERTAIN':
            t('Too close to the boundary. Try farther inside.'),
        'OUTSIDE': t('Location is outside your assigned area.'),
        'WIFI_MISMATCH':
            t('Connect to the registered Wi-Fi for your assigned area.'),
        'WIFI_UNAVAILABLE': t(
            'Wi-Fi details unavailable. Check Wi-Fi and precise location permissions.'),
      }[result] ??
      t('Could not verify location. Contact your warden.');
}
