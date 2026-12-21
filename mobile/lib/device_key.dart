import 'dart:convert';
import 'dart:io' show Platform;
import 'dart:math';

import 'package:cryptography/cryptography.dart';
import 'package:device_info_plus/device_info_plus.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// Preserve existing bindings. Fresh Android installations sign inside Keystore.
class DeviceKey {
  DeviceKey._(this._keyPair, this.deviceUid);
  static const _native = MethodChannel('ggu/device-key');

  static const _storage = FlutterSecureStorage(
    aOptions: AndroidOptions(encryptedSharedPreferences: true),
    iOptions:
        IOSOptions(accessibility: KeychainAccessibility.unlocked_this_device),
  );
  static const _seedKey = 'device_key_seed';
  static const _uidKey = 'device_uid';
  static final _algorithm = Ed25519();

  final SimpleKeyPair? _keyPair;
  final String deviceUid;

  static Future<DeviceKey> load() async {
    var seedB64 = await _storage.read(key: _seedKey);
    var uid = await _storage.read(key: _uidKey);
    if (uid == null) {
      final random = Random.secure();
      uid = List.generate(
              16, (_) => random.nextInt(256).toRadixString(16).padLeft(2, '0'))
          .join();
      await _storage.write(key: _uidKey, value: uid);
    }
    if (Platform.isAndroid && seedB64 == null) return DeviceKey._(null, uid);
    SimpleKeyPair keyPair;
    if (seedB64 == null) {
      keyPair = await _algorithm.newKeyPair();
      seedB64 = base64Encode(await keyPair.extractPrivateKeyBytes());
      await _storage.write(key: _seedKey, value: seedB64);
    } else {
      keyPair = await _algorithm.newKeyPairFromSeed(base64Decode(seedB64));
    }
    return DeviceKey._(keyPair, uid);
  }

  Future<String> publicKeyBase64() async {
    if (_keyPair == null) {
      return base64Encode(
          (await _native.invokeMethod<Uint8List>('publicKey'))!);
    }
    final publicKey = await _keyPair.extractPublicKey();
    return base64Encode(publicKey.bytes);
  }

  Future<String> signBase64(String message) async {
    if (_keyPair == null) {
      return base64Encode((await _native.invokeMethod<Uint8List>(
          'sign', Uint8List.fromList(utf8.encode(message))))!);
    }
    final signature =
        await _algorithm.sign(utf8.encode(message), keyPair: _keyPair);
    return base64Encode(signature.bytes);
  }

  /// The proof the server needs at login: who this phone is, and a signature showing it holds the key.
  Future<Map<String, dynamic>> loginProof(String identifier, String otp) async {
    String? model;
    final info = DeviceInfoPlugin();
    if (Platform.isAndroid) {
      final a = await info.androidInfo;
      model = '${a.manufacturer} ${a.model}';
    } else if (Platform.isIOS) {
      final i = await info.iosInfo;
      model = i.utsname.machine;
    }
    return {
      'device_uid': deviceUid,
      'platform': Platform.isIOS ? 'ios' : 'android',
      'model': model,
      'key_alg': _keyPair == null ? 'p256' : 'ed25519',
      'public_key': await publicKeyBase64(),
      'signature': await signBase64('$identifier:$otp'),
    };
  }
}
