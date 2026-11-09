package org.worldlens.assistant

import android.view.View
import androidx.annotation.MainThread
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import org.webrtc.EglBase
import org.webrtc.RendererCommon
import org.webrtc.SurfaceViewRenderer
import org.webrtc.VideoTrack

internal class LocalCameraPreview(private val track: VideoTrack, private val context: EglBase.Context) {
    private var renderer: SurfaceViewRenderer? = null
    private var closed = false

    @MainThread
    fun attach(view: SurfaceViewRenderer, events: RendererCommon.RendererEvents): Boolean {
        if (closed || renderer != null) return false
        return try {
            view.init(context, events)
            view.setMirror(false)
            view.setScalingType(RendererCommon.ScalingType.SCALE_ASPECT_FIT)
            track.addSink(view)
            renderer = view
            true
        } catch (_: RuntimeException) {
            runCatching { track.removeSink(view) }
            runCatching { view.release() }
            false
        }
    }

    @MainThread
    fun detach(view: SurfaceViewRenderer) {
        if (renderer !== view) return
        renderer = null
        runCatching { track.removeSink(view) }
        runCatching { view.release() }
    }

    @MainThread
    fun close() {
        closed = true
        renderer?.let(::detach)
    }
}

@Composable
internal fun CameraPreviewPanel(preview: LocalCameraPreview) {
    var shown by remember(preview) { mutableStateOf(true) }
    OutlinedButton(
        onClick = { shown = !shown },
        modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
    ) { Text(if (shown) "Hide camera preview" else "Show camera preview") }

    if (shown) {
        key(preview) {
            var aspect by remember { mutableFloatStateOf(4f / 3f) }
            var unavailable by remember { mutableStateOf(false) }
            var frameArrived by remember { mutableStateOf(false) }
            if (unavailable) {
                Text("The phone preview is unavailable. Check the video on the laptop dashboard.")
            } else {
                Box(
                    Modifier.fillMaxWidth().height(180.dp).background(Color.Black),
                    contentAlignment = Alignment.Center,
                ) {
                    AndroidView(
                        factory = { context ->
                            SurfaceViewRenderer(context).also { view ->
                                view.importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
                                view.clipToOutline = true
                                val events = object : RendererCommon.RendererEvents {
                                    override fun onFirstFrameRendered() {
                                        view.post { frameArrived = true }
                                    }

                                    override fun onFrameResolutionChanged(width: Int, height: Int, rotation: Int) {
                                        if (width <= 0 || height <= 0) return
                                        val ratio = if (rotation % 180 == 0) width.toFloat() / height else height.toFloat() / width
                                        view.post { aspect = ratio }
                                    }
                                }
                                if (!preview.attach(view, events)) view.post { unavailable = true }
                            }
                        },
                        modifier = Modifier.aspectRatio(aspect, matchHeightConstraintsFirst = true),
                        onReset = null,
                        onRelease = preview::detach,
                        update = {},
                    )
                }
                Text(if (frameArrived) "Live preview on this phone." else "Waiting for a preview frame…")
            }
        }
    }
}
