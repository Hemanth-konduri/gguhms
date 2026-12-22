package `in`.edu.ggu.hostel_attendance

import android.os.Build
import android.os.Bundle
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyInfo
import android.security.keystore.KeyProperties
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import java.security.KeyFactory
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.Signature
import java.security.spec.ECGenParameterSpec

class MainActivity : FlutterActivity() {
    private val alias = "ggu.attendance.p256.v1"

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (Build.VERSION.SDK_INT >= 33) setRecentsScreenshotEnabled(false)
    }

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        val messenger = flutterEngine.dartExecutor.binaryMessenger
        val queue = messenger.makeBackgroundTaskQueue()
        MethodChannel(messenger, "ggu/device-key", io.flutter.plugin.common.StandardMethodCodec.INSTANCE, queue)
            .setMethodCallHandler { call, result ->
                try {
                    val entry = signingKey()
                    when (call.method) {
                        "publicKey" -> result.success(entry.certificate.publicKey.encoded)
                        "sign" -> {
                            val signer = Signature.getInstance("SHA256withECDSA")
                            signer.initSign(entry.privateKey)
                            signer.update(call.arguments as ByteArray)
                            result.success(signer.sign())
                        }
                        else -> result.notImplemented()
                    }
                } catch (_: Exception) {
                    result.error("DEVICE_KEY", "Secure signing unavailable", null)
                }
            }
    }

    @Suppress("DEPRECATION")
    private fun signingKey(): KeyStore.PrivateKeyEntry {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        if (!store.containsAlias(alias)) {
            val spec = KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_SIGN)
                .setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1"))
                .setDigests(KeyProperties.DIGEST_SHA256)
                .build()
            KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, "AndroidKeyStore").apply {
                initialize(spec)
                generateKeyPair()
            }
        }
        val entry = store.getEntry(alias, null) as KeyStore.PrivateKeyEntry
        val factory = KeyFactory.getInstance(KeyProperties.KEY_ALGORITHM_EC, "AndroidKeyStore")
        val info = factory.getKeySpec(entry.privateKey, KeyInfo::class.java)
        check(info.isInsideSecureHardware)
        return entry
    }
}
