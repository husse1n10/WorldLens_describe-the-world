package org.aidescribesworld.ai_describes_world

import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Intent
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import java.io.ByteArrayOutputStream
import kotlin.concurrent.thread

class MainActivity : FlutterActivity() {
    private val photoRequest = 5021
    private val imageTypes = arrayOf("image/jpeg", "image/png", "image/webp")
    private var pending: MethodChannel.Result? = null

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "worldlens/photos")
            .setMethodCallHandler { call, result ->
                if (call.method != "choosePhoto") {
                    result.notImplemented()
                } else if (pending != null) {
                    result.error("busy", "Finish choosing the current photo.", null)
                } else {
                    val intent = Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
                        addCategory(Intent.CATEGORY_OPENABLE)
                        type = "image/*"
                        putExtra(Intent.EXTRA_MIME_TYPES, imageTypes)
                    }
                    pending = result
                    try {
                        startActivityForResult(intent, photoRequest)
                    } catch (_: ActivityNotFoundException) {
                        pending = null
                        result.error("picker", "Android could not open the photo picker.", null)
                    }
                }
            }
    }

    @Deprecated("Uses the FlutterActivity result callback")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode != photoRequest) return
        val result = pending ?: return
        val uri = data?.data
        if (resultCode != Activity.RESULT_OK || uri == null) {
            pending = null
            result.success(null)
            return
        }
        thread(name = "WorldLensPhoto") {
            try {
                require(uri.scheme == "content" && contentResolver.getType(uri) in imageTypes) {
                    "Choose a JPEG, PNG or WebP photo."
                }
                val bytes = contentResolver.openInputStream(uri)?.use { input ->
                    val output = ByteArrayOutputStream()
                    val buffer = ByteArray(16 * 1024)
                    while (true) {
                        val count = input.read(buffer)
                        if (count < 0) break
                        require(output.size() + count <= 6 * 1024 * 1024) { "Choose a photo smaller than 6 MB." }
                        output.write(buffer, 0, count)
                    }
                    require(output.size() > 0) { "This photo is empty. Choose another." }
                    output.toByteArray()
                } ?: throw IllegalArgumentException("Could not open the selected photo.")
                runOnUiThread { if (pending === result) { pending = null; result.success(bytes) } }
            } catch (e: Exception) {
                val message = if (e is IllegalArgumentException) e.message else "Could not read the photo. Choose it again."
                runOnUiThread { if (pending === result) { pending = null; result.error("photo", message, null) } }
            }
        }
    }

    override fun onDestroy() {
        pending?.error("closed", "Choose the photo again.", null)
        pending = null
        super.onDestroy()
    }
}
