package org.aidescribesworld.ai_describes_world

import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Intent
import android.media.AudioManager
import android.os.Handler
import android.os.Looper
import android.view.KeyEvent
import android.view.ViewConfiguration
import com.cloudwebrtc.webrtc.FlutterWebRTCPlugin
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import java.io.ByteArrayOutputStream
import kotlin.concurrent.thread
import org.webrtc.VideoTrack

class MainActivity : FlutterActivity() {
    private val depth by lazy { DepthCapture(this) }
    private var depthPermission: MethodChannel.Result? = null

    private val keys = Handler(Looper.getMainLooper())
    private var liveControls: MethodChannel? = null
    private var doorControls: MethodChannel? = null
    private var doorMonitor: DoorCameraMonitor? = null
    private var volumeShortcutEnabled = false
    private var volumePressed = false
    private var finderStarted = false
    private val startFinder = Runnable {
        if (volumeShortcutEnabled && volumePressed && hasWindowFocus()) {
            finderStarted = true
            liveControls?.invokeMethod("finderHoldStarted", null)
        }
    }

    private fun cancelFinderHold() {
        keys.removeCallbacks(startFinder)
        if (finderStarted) {
            finderStarted = false
            liveControls?.invokeMethod("finderHoldCancelled", null)
        }
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (!hasFocus) {
            cancelFinderHold()
            volumePressed = false
        }
    }

    override fun dispatchKeyEvent(event: KeyEvent): Boolean {
        if (event.keyCode != KeyEvent.KEYCODE_VOLUME_UP ||
            (!volumePressed && (!volumeShortcutEnabled || !hasWindowFocus()))) {
            return super.dispatchKeyEvent(event)
        }
        when (event.action) {
            KeyEvent.ACTION_DOWN -> {
                if (event.repeatCount == 0) {
                    volumePressed = true
                    keys.postDelayed(startFinder, ViewConfiguration.getLongPressTimeout().toLong())
                }
                return true
            }
            KeyEvent.ACTION_UP -> {
                if (!volumePressed) return super.dispatchKeyEvent(event)
                volumePressed = false
                keys.removeCallbacks(startFinder)
                if (finderStarted) {
                    finderStarted = false
                    liveControls?.invokeMethod(
                        if (event.isCanceled) "finderHoldCancelled" else "finderHoldEnded",
                        null,
                    )
                } else if (!event.isCanceled && volumeShortcutEnabled && hasWindowFocus()) {
                    getSystemService(AudioManager::class.java)?.adjustSuggestedStreamVolume(
                        AudioManager.ADJUST_RAISE,
                        volumeControlStream,
                        AudioManager.FLAG_SHOW_UI,
                    )
                }
                return true
            }
            else -> return super.dispatchKeyEvent(event)
        }
    }

    override fun onStop() {
        cancelFinderHold()
        doorMonitor?.stop()
        volumePressed = false
        volumeShortcutEnabled = false
        depth.cancel()
        super.onStop()
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode != 5022) return
        val request = depthPermission ?: return
        depthPermission = null
        if (grantResults.firstOrNull() == android.content.pm.PackageManager.PERMISSION_GRANTED) depth.start(request)
        else request.error("permission", "Allow camera access to measure distance.", null)
    }

    private val photoRequest = 5021
    private val imageTypes = arrayOf("image/jpeg", "image/png", "image/webp")
    private var pending: MethodChannel.Result? = null

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        doorControls = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "worldlens/door-monitor")
            .also { channel ->
                channel.setMethodCallHandler { call, result ->
                    when (call.method) {
                        "start" -> {
                            val id = call.argument<String>("track")
                            val ticket = call.argument<Number>("ticket")?.toLong()
                            val track = id?.let { FlutterWebRTCPlugin.sharedSingleton?.getLocalTrack(it)?.track }
                            if (track is VideoTrack && ticket != null) {
                                val monitor = doorMonitor ?: DoorCameraMonitor(applicationContext, channel::invokeMethod)
                                    .also { doorMonitor = it }
                                monitor.start(track, ticket)
                                result.success(null)
                            } else {
                                result.error("camera", "The local camera track is unavailable.", null)
                            }
                        }
                        "stop" -> {
                            doorMonitor?.stop()
                            result.success(null)
                        }
                        else -> result.notImplemented()
                    }
                }
            }
        liveControls = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "worldlens/live-controls").also { channel ->
            channel.setMethodCallHandler { call, result ->
                if (call.method == "setVolumeTalkEnabled" && call.arguments is Boolean) {
                    volumeShortcutEnabled = call.arguments == true
                    if (!volumeShortcutEnabled) cancelFinderHold()
                    result.success(null)
                } else {
                    result.notImplemented()
                }
            }
        }
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "worldlens/depth")
            .setMethodCallHandler { call, result ->
                when (call.method) {
                    "cancel" -> {
                        depthPermission?.error("cancelled", "Measurement stopped.", null)
                        depthPermission = null
                        depth.cancel()
                        result.success(null)
                    }
                    "capture" -> {
                        if (depthPermission != null) result.error("busy", "A measurement is already open.", null)
                        else if (checkSelfPermission(android.Manifest.permission.CAMERA) == android.content.pm.PackageManager.PERMISSION_GRANTED)
                            depth.start(result)
                        else {
                            depthPermission = result
                            requestPermissions(arrayOf(android.Manifest.permission.CAMERA), 5022)
                        }
                    }
                    else -> result.notImplemented()
                }
            }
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
        cancelFinderHold()
        doorMonitor?.close()
        doorMonitor = null
        doorControls?.setMethodCallHandler(null)
        doorControls = null
        liveControls?.setMethodCallHandler(null)
        liveControls = null
        pending?.error("closed", "Choose the photo again.", null)
        pending = null
        super.onDestroy()
    }
}
