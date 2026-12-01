package org.aidescribesworld.ai_describes_world

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import android.content.Context
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.util.Log
import java.nio.FloatBuffer
import java.util.concurrent.Executors
import java.util.concurrent.RejectedExecutionException
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.math.min
import kotlin.math.roundToInt
import org.webrtc.VideoFrame
import org.webrtc.VideoSink
import org.webrtc.VideoTrack

/** Samples the consented camera track in memory on a bounded worker. */
internal class DoorCameraMonitor(
    private val context: Context,
    private val emit: (String, Map<String, Any>) -> Unit,
) {
    private val main = Handler(Looper.getMainLooper())
    private val worker = Executors.newSingleThreadExecutor()
    private val busy = AtomicBoolean(false)
    private var detector: DoorDetector? = null // Worker thread only.
    @Volatile private var current: Capture? = null

    private inner class Capture(val track: VideoTrack, val ticket: Long) : VideoSink {
        var attached = false
        private var nextSample = 0L

        override fun onFrame(frame: VideoFrame) {
            val now = SystemClock.elapsedRealtime()
            if (current !== this || now < nextSample || !busy.compareAndSet(false, true)) return
            nextSample = now + 550
            frame.retain()
            try {
                worker.execute {
                    try {
                        if (current === this) {
                            val closed = detector?.closedIn(frame) == true
                            main.post {
                                if (current === this && SystemClock.elapsedRealtime() - now <= 1250) {
                                    emit("frame", mapOf("ticket" to ticket, "capturedMs" to now, "closed" to closed))
                                }
                            }
                        }
                    } catch (error: Exception) {
                        failed(this, error)
                    } finally {
                        frame.release()
                        busy.set(false)
                    }
                }
            } catch (_: RejectedExecutionException) {
                frame.release()
                busy.set(false)
            }
        }
    }

    fun start(track: VideoTrack, ticket: Long) {
        stop()
        val capture = Capture(track, ticket)
        current = capture
        emit("status", mapOf("ticket" to ticket, "state" to "loading"))
        worker.execute {
            try {
                if (current !== capture) return@execute
                if (detector == null) detector = DoorDetector(context)
                main.post {
                    if (current === capture) {
                        try {
                            track.addSink(capture)
                            capture.attached = true
                            emit("status", mapOf("ticket" to ticket, "state" to "ready"))
                        } catch (error: IllegalStateException) {
                            failed(capture, error)
                        }
                    }
                }
            } catch (error: Exception) {
                failed(capture, error)
            } catch (error: LinkageError) {
                failed(capture, error)
            }
        }
    }

    private fun failed(capture: Capture, error: Throwable) {
        Log.w("WorldLensDoors", "Door inference unavailable (${error.javaClass.simpleName}).")
        main.post {
            if (current === capture) {
                stop()
                emit("status", mapOf("ticket" to capture.ticket, "state" to "unavailable"))
            }
        }
    }

    fun stop() {
        val capture = current
        current = null
        if (capture?.attached == true) {
            // Flutter also stops the track during camera shutdown and consent revocation.
            try {
                capture.track.removeSink(capture)
            } catch (_: IllegalStateException) {
            }
        }
    }

    fun close() {
        stop()
        worker.execute { detector?.close() }
        worker.shutdown()
    }
}

private class DoorDetector(context: Context) : AutoCloseable {
    private companion object {
        const val SIDE = 640
        const val PLANE = SIDE * SIDE
        const val IMAGE_SIDE = 540
    }

    private val environment = OrtEnvironment.getEnvironment()
    private val sessions = OrtSession.SessionOptions().use { options ->
        options.setIntraOpNumThreads(2)
        options.setInterOpNumThreads(1)
        val proposal = context.assets.open("doorway_seg_yolo26n.onnx").use {
            environment.createSession(it.readBytes(), options)
        }
        try {
            val opening = context.assets.open("door_open_closed_yolov8.onnx").use {
                environment.createSession(it.readBytes(), options)
            }
            proposal to opening
        } catch (error: Throwable) {
            proposal.close()
            throw error
        }
    }
    private val features = FloatArray(3 * PLANE)
    private val shape = longArrayOf(1, 3, SIDE.toLong(), SIDE.toLong())

    fun closedIn(frame: VideoFrame): Boolean {
        val source = frame.buffer
        val swap = frame.rotation == 90 || frame.rotation == 270
        val width = if (swap) source.height else source.width
        val height = if (swap) source.width else source.height
        val scale = min(IMAGE_SIDE.toFloat() / width, IMAGE_SIDE.toFloat() / height)
        val scaledWidth = (width * scale).roundToInt().coerceIn(1, IMAGE_SIDE)
        val scaledHeight = (height * scale).roundToInt().coerceIn(1, IMAGE_SIDE)
        val viewport = DoorViewport((SIDE - scaledWidth) / 2, (SIDE - scaledHeight) / 2, scaledWidth, scaledHeight)
        val scaled = source.cropAndScale(
            0, 0, source.width, source.height,
            if (swap) scaledHeight else scaledWidth, if (swap) scaledWidth else scaledHeight,
        )
        try {
            val yuv = scaled.toI420() ?: return false
            try {
                fillFeatures(yuv, viewport, frame.rotation)
            } finally {
                yuv.release()
            }
        } finally {
            scaled.release()
        }
        OnnxTensor.createTensor(environment, FloatBuffer.wrap(features), shape).use { input ->
            val feed = mapOf("images" to input)
            val rows = output(sessions.first, feed)
            if (!viewport.hasClosedDoor(rows)) return false
            return viewport.hasClosedDoor(rows, output(sessions.second, feed))
        }
    }

    private fun output(session: OrtSession, feed: Map<String, OnnxTensor>): List<FloatArray> =
        session.run(feed, setOf("output0")).use { result ->
            val channels = (result[0].value as Array<*>).single() as Array<*>
            channels.filterIsInstance<FloatArray>()
        }

    override fun close() {
        try {
            sessions.first.close()
        } finally {
            sessions.second.close()
        }
    }

    private fun fillFeatures(yuv: VideoFrame.I420Buffer, view: DoorViewport, rotation: Int) {
        features.fill(114f / 255f)
        val luma = yuv.dataY
        val blueChroma = yuv.dataU
        val redChroma = yuv.dataV
        for (y in 0 until view.height) {
            var target = (view.top + y) * SIDE + view.left
            for (x in 0 until view.width) {
                val sourceX = when (rotation) {
                    90 -> y
                    180 -> yuv.width - 1 - x
                    270 -> yuv.width - 1 - y
                    else -> x
                }
                val sourceY = when (rotation) {
                    90 -> yuv.height - 1 - x
                    180 -> yuv.height - 1 - y
                    270 -> x
                    else -> y
                }
                val yy = (luma.get(sourceY * yuv.strideY + sourceX).toInt() and 255) - 16
                val uu = (blueChroma.get(sourceY / 2 * yuv.strideU + sourceX / 2).toInt() and 255) - 128
                val vv = (redChroma.get(sourceY / 2 * yuv.strideV + sourceX / 2).toInt() and 255) - 128
                features[target] = channel(298 * yy + 409 * vv)
                features[PLANE + target] = channel(298 * yy - 100 * uu - 208 * vv)
                features[2 * PLANE + target] = channel(298 * yy + 516 * uu)
                target++
            }
        }
    }

    private fun channel(value: Int): Float = ((value + 128) shr 8).coerceIn(0, 255) / 255f

}

internal data class DoorViewport(val left: Int, val top: Int, val width: Int, val height: Int) {
    fun hasClosedDoor(rows: List<FloatArray>, openingChannels: List<FloatArray> = emptyList()): Boolean {
        // The bundled export returns x1, y1, x2, y2, score, class, then mask coefficients.
        val detections = rows.mapNotNull { row ->
            if (row.size < 6 || (0..5).any { !row[it].isFinite() } || row[4] < 0.25f) {
                null
            } else {
                clip(row[5].toInt(), row[4], row[0], row[1], row[2], row[3])
            }
        }
        val visibleOpenings = openDoors(openingChannels)
        return detections.any { door ->
            door.kind == 1 && door.score >= 0.52f &&
                door.width >= width * 0.16f && door.height >= height * 0.42f &&
                door.width >= door.height * 0.26f &&
                detections.none { other ->
                    (other.kind == 0 || other.kind == 3 || other.kind == 4) &&
                        other.score >= door.score * 0.55f && door.overlap(other) >= 0.40f
                } && visibleOpenings.none { door.overlap(it) >= 0.40f }
        }
    }

    private fun openDoors(channels: List<FloatArray>): List<Box> {
        if (channels.size != 6 || channels.any { it.size != channels[0].size }) return emptyList()
        // This model has separate open and closed scores. Only use its strong open results
        // to veto a conflicting closed result in the same part of the image.
        return channels[0].indices.mapNotNull { i ->
            val open = channels[5][i]
            if (open < 0.80f || open - channels[4][i] < 0.14f || channels.any { !it[i].isFinite() }) {
                null
            } else {
                val cx = channels[0][i]
                val cy = channels[1][i]
                val halfWidth = channels[2][i] / 2
                val halfHeight = channels[3][i] / 2
                clip(0, open, cx - halfWidth, cy - halfHeight, cx + halfWidth, cy + halfHeight)
            }
        }
    }

    private fun clip(kind: Int, score: Float, l: Float, t: Float, r: Float, b: Float): Box? {
        val x1 = (l - left).coerceIn(0f, width.toFloat())
        val y1 = (t - top).coerceIn(0f, height.toFloat())
        val x2 = (r - left).coerceIn(0f, width.toFloat())
        val y2 = (b - top).coerceIn(0f, height.toFloat())
        return if (x2 <= x1 || y2 <= y1) null else Box(kind, score, x1, y1, x2, y2)
    }

    private data class Box(val kind: Int, val score: Float, val x1: Float, val y1: Float, val x2: Float, val y2: Float) {
        val width get() = x2 - x1
        val height get() = y2 - y1
        fun overlap(other: Box): Float {
            val w = (minOf(x2, other.x2) - maxOf(x1, other.x1)).coerceAtLeast(0f)
            val h = (minOf(y2, other.y2) - maxOf(y1, other.y1)).coerceAtLeast(0f)
            return w * h / minOf(width * height, other.width * other.height)
        }
    }
}
