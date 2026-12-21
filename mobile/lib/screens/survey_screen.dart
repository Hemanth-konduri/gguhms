import 'dart:async';
import 'dart:io' show Platform;

import 'package:device_info_plus/device_info_plus.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:geolocator/geolocator.dart';
import 'package:network_info_plus/network_info_plus.dart';

import '../api.dart';
import '../session.dart';
import '../strings.dart';

/// Phase 0 pilot survey. A warden stands at a spot, picks what kind of spot it
/// is, and taps Record. The app takes 5 fresh GPS readings of the current
/// location, notes the Wi-Fi access point the phone is connected to, and
/// uploads both. The admin panel turns the samples into the survey report.
class SurveyScreen extends ConsumerStatefulWidget {
  const SurveyScreen({super.key});

  @override
  ConsumerState<SurveyScreen> createState() => _SurveyScreenState();
}

const _places = [
  'room',
  'corridor',
  'courtyard',
  'terrace',
  'common_area',
  'corner',
  'outside_5m',
  'outside_10m',
  'outside_20m',
];
const _readingsWanted = 5;
const _timeout = Duration(seconds: 45);

class _SurveyScreenState extends ConsumerState<SurveyScreen> {
  List<dynamic> _hostels = [];
  String? _hostelId;
  String _place = 'room';
  final _corner = TextEditingController(text: '1');
  final _floor = TextEditingController(text: '0');
  final _note = TextEditingController();
  bool _recording = false;
  String _status = '';
  String? _error;
  int _saved = 0;
  StreamSubscription<Position>? _subscription;

  @override
  void initState() {
    super.initState();
    _loadHostels();
  }

  @override
  void dispose() {
    _subscription?.cancel();
    _corner.dispose();
    _floor.dispose();
    _note.dispose();
    super.dispose();
  }

  Future<void> _loadHostels() async {
    try {
      final hostels =
          await ref.read(sessionProvider).api.get('/hostels') as List<dynamic>;
      if (!mounted) return;
      setState(() {
        _hostels = hostels.where((h) => h['whole_hostel'] == true).toList();
        if (_hostels.isNotEmpty) _hostelId = '${_hostels.first['id']}';
      });
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    }
  }

  Future<bool> _ensurePermission() async {
    if (!await Geolocator.isLocationServiceEnabled()) {
      if (mounted) setState(() => _error = t('surveyLocationOff'));
      return false;
    }
    var permission = await Geolocator.checkPermission();
    if (!mounted) return false;
    if (permission == LocationPermission.denied) {
      permission = await Geolocator.requestPermission();
    }
    if (permission == LocationPermission.denied ||
        permission == LocationPermission.deniedForever) {
      if (mounted) setState(() => _error = t('surveyPermission'));
      return false;
    }
    return true;
  }

  Future<void> _record() async {
    if (_hostelId == null || _recording) return;
    setState(() {
      _recording = true;
      _error = null;
      _status = '';
    });
    try {
      if (!await _ensurePermission() || !mounted) return;
      setState(() => _status = t('surveyWaiting'));
      await _collectSample();
    } on PlatformException {
      if (mounted) setState(() => _error = t('surveyPermission'));
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _recording = false);
    }
  }

  Future<void> _collectSample() async {
    // Android: read the satellite receiver directly (no Wi-Fi/cell positioning mixed in).
    final LocationSettings settings = Platform.isAndroid
        ? AndroidSettings(
            accuracy: LocationAccuracy.best,
            distanceFilter: 0,
            intervalDuration: const Duration(seconds: 2),
            forceLocationManager: true,
          )
        : AppleSettings(
            accuracy: LocationAccuracy.best,
            distanceFilter: 0,
            pauseLocationUpdatesAutomatically: false,
          );

    final started = DateTime.now();
    int? firstFixMs;
    final readings = <Map<String, dynamic>>[];
    final done = Completer<void>();
    _subscription =
        Geolocator.getPositionStream(locationSettings: settings).listen(
      (position) {
        firstFixMs ??= DateTime.now().difference(started).inMilliseconds;
        readings.add({
          'lat': position.latitude,
          'lng': position.longitude,
          'accuracy_m': position.accuracy,
          'is_mock': position.isMocked,
          'taken_at': position.timestamp.toUtc().toIso8601String(),
        });
        if (mounted) {
          setState(() => _status =
              '${t('surveyReading')} ${readings.length}/$_readingsWanted  ·  ±${position.accuracy.toStringAsFixed(0)} m');
        }
        if (readings.length >= _readingsWanted && !done.isCompleted)
          done.complete();
      },
      onError: (Object _) {
        if (!done.isCompleted) done.complete();
      },
    );
    await done.future.timeout(_timeout, onTimeout: () {});
    await _subscription?.cancel();
    _subscription = null;
    if (!mounted) return;

    // The Wi-Fi access point the phone is connected to right now (null on mobile data).
    String? ssid;
    String? bssid;
    try {
      final info = NetworkInfo();
      ssid = await info.getWifiName();
      bssid = await info.getWifiBSSID();
    } catch (_) {
      // Record metadata as unavailable.
    }

    String? model;
    try {
      final device = DeviceInfoPlugin();
      if (Platform.isAndroid) {
        final a = await device.androidInfo;
        model = '${a.manufacturer} ${a.model}';
      } else if (Platform.isIOS) {
        model = (await device.iosInfo).utsname.machine;
      }
    } catch (_) {
      model = null;
    }

    if (!mounted) return;
    await ref.read(sessionProvider).api.post('/survey/samples', {
      'hostel_id': _hostelId,
      'place_type': _place,
      'corner_no':
          _place == 'corner' ? int.tryParse(_corner.text.trim()) : null,
      'floor': int.tryParse(_floor.text.trim()),
      'note': _note.text.trim().isEmpty ? null : _note.text.trim(),
      'platform': Platform.isIOS ? 'ios' : 'android',
      'model': model,
      'wifi_unknown': bssid == null || bssid.isEmpty,
      'wifi_connected': bssid != null,
      'wifi_ssid': ssid,
      'wifi_bssid': bssid,
      'readings': readings,
      'first_fix_ms': firstFixMs,
    });
    if (!mounted) return;
    final accuracies = readings.map((r) => r['accuracy_m'] as double).toList()
      ..sort();
    setState(() {
      _saved += 1;
      _status = readings.isEmpty
          ? t('surveyNoFix')
          : '${t('surveySaved')}  ±${accuracies[accuracies.length ~/ 2].toStringAsFixed(0)} m  ·  '
              '${bssid != null ? 'Wi-Fi ${ssid ?? ''}' : t('surveyNoWifi')}';
      if (_place == 'corner') {
        _corner.text = '${(int.tryParse(_corner.text.trim()) ?? 0) + 1}';
      }
      _note.clear();
    });
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text('${t('survey')} ($_saved)')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          DropdownButtonFormField<String>(
            initialValue: _hostelId,
            decoration: InputDecoration(
                labelText: t('hostel'), border: const OutlineInputBorder()),
            items: [
              for (final h in _hostels)
                DropdownMenuItem(
                    value: '${h['id']}', child: Text('${h['name']}')),
            ],
            onChanged: _recording ? null : (v) => setState(() => _hostelId = v),
          ),
          const SizedBox(height: 12),
          DropdownButtonFormField<String>(
            initialValue: _place,
            decoration: InputDecoration(
                labelText: t('surveyPlace'),
                border: const OutlineInputBorder()),
            items: [
              for (final p in _places)
                DropdownMenuItem(value: p, child: Text(t('place_$p')))
            ],
            onChanged:
                _recording ? null : (v) => setState(() => _place = v ?? 'room'),
          ),
          const SizedBox(height: 12),
          Row(
            children: [
              if (_place == 'corner') ...[
                Expanded(
                  child: TextField(
                    controller: _corner,
                    keyboardType: TextInputType.number,
                    decoration: InputDecoration(
                        labelText: t('surveyCorner'),
                        border: const OutlineInputBorder()),
                  ),
                ),
                const SizedBox(width: 12),
              ],
              Expanded(
                child: TextField(
                  controller: _floor,
                  keyboardType: TextInputType.number,
                  decoration: InputDecoration(
                      labelText: t('surveyFloor'),
                      border: const OutlineInputBorder()),
                ),
              ),
            ],
          ),
          const SizedBox(height: 12),
          TextField(
            controller: _note,
            maxLength: 200,
            decoration: InputDecoration(
                labelText: t('surveyNote'), border: const OutlineInputBorder()),
          ),
          if (_place == 'corner')
            Padding(
              padding: const EdgeInsets.only(bottom: 12),
              child: Text(t('surveyCornerHelp'),
                  style: Theme.of(context).textTheme.bodySmall),
            ),
          FilledButton.icon(
            onPressed: _recording || _hostelId == null ? null : _record,
            icon: _recording
                ? const SizedBox(
                    width: 18,
                    height: 18,
                    child: CircularProgressIndicator(strokeWidth: 2))
                : const Icon(Icons.my_location),
            label: Padding(
              padding: const EdgeInsets.symmetric(vertical: 14),
              child: Text(t('surveyRecord')),
            ),
          ),
          const SizedBox(height: 16),
          if (_status.isNotEmpty)
            Text(_status, style: Theme.of(context).textTheme.titleMedium),
          if (_error != null)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text(_error!,
                  style: TextStyle(color: Theme.of(context).colorScheme.error)),
            ),
        ],
      ),
    );
  }
}
