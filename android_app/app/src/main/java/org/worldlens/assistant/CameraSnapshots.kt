package org.worldlens.assistant

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.ImageFormat
import android.graphics.Matrix
import android.graphics.Rect
import android.graphics.YuvImage
import android.os.SystemClock
import java.io.ByteArrayOutputStream
import java.time.Instant
import java.time.temporal.ChronoUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicReference
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import org.webrtc.VideoFrame

internal data class CameraPhoto(val stamp: CameraStamp, val jpeg: ByteArray)

/** A single requested sample from the same rear camera that supplies WebRTC. */
internal class CameraSnapshots {
    private data class FrameRequest(val includeImage: Boolean, val frame: CompletableDeferred<Sample>)
    private data class Sample(val stamp: CameraStamp, val pixels: ByteArray?, val width: Int, val height: Int, val rotation: Int)

    private val request = AtomicReference<FrameRequest?>(null)
    private val closed = AtomicBoolean(false)

    suspend fun photo(): CameraPhoto {
        val sample = next(includeImage = true)
        val pixels = checkNotNull(sample.pixels)
        try {
            return withContext(Dispatchers.Default) {
                CameraPhoto(sample.stamp, encode(pixels, sample.width, sample.height, sample.rotation))
            }
        } finally {
            pixels.fill(0)
        }
    }

    suspend fun currentView(): ViewSignature = next(includeImage = false).stamp.view

    private suspend fun next(includeImage: Boolean): Sample {
        val pending = FrameRequest(includeImage, CompletableDeferred())
        check(!closed.get() && request.compareAndSet(null, pending)) { "The camera is unavailable for a new snapshot." }
        try {
            check(!closed.get()) { "The camera stopped before taking a snapshot." }
            return withTimeoutOrNull(2_000) { pending.frame.await() }
                ?: error("No fresh camera image arrived. Check the stream and try again.")
        } finally {
            request.compareAndSet(pending, null)
            pending.frame.cancel()
        }
    }

    fun offer(frame: VideoFrame) {
        val pending = request.getAndSet(null) ?: return
        if (!pending.frame.isActive || closed.get()) return
        val sample = runCatching { copy(frame, pending.includeImage) }.getOrElse {
            pending.frame.completeExceptionally(it)
            return
        }
        if (!pending.frame.complete(sample)) sample.pixels?.fill(0)
    }

    fun close() {
        closed.set(true)
        request.getAndSet(null)?.frame?.cancel()
    }

    private fun copy(frame: VideoFrame, includeImage: Boolean): Sample {
        // Match the precision supported by both SQLite and MySQL capture timestamps.
        val capturedAt = Instant.now().truncatedTo(ChronoUnit.SECONDS)
        val tick = SystemClock.elapsedRealtime()
        val buffer = frame.buffer.toI420() ?: error("The camera image could not be read.")
        try {
            val width = buffer.width and -2
            val height = buffer.height and -2
            check(width >= LUMA_GRID && height >= LUMA_GRID) { "The camera image is too small." }
            val y = buffer.dataY.duplicate()
            val grid = IntArray(LUMA_GRID * LUMA_GRID) { index ->
                val row = (2 * (index / LUMA_GRID) + 1) * height / (2 * LUMA_GRID)
                val col = (2 * (index % LUMA_GRID) + 1) * width / (2 * LUMA_GRID)
                y.get(row * buffer.strideY + col).toInt() and 0xff
            }
            val stamp = CameraStamp(capturedAt, tick, ViewSignature.fromRaw(grid, frame.rotation))
            val pixels = if (includeImage) nv21(buffer, width, height) else null
            return Sample(stamp, pixels, width, height, frame.rotation)
        } finally {
            buffer.release()
        }
    }

    private fun nv21(buffer: VideoFrame.I420Buffer, width: Int, height: Int): ByteArray {
        val lumaSize = width * height
        val output = ByteArray(lumaSize + lumaSize / 2)
        val y = buffer.dataY.duplicate()
        val u = buffer.dataU
        val v = buffer.dataV
        for (row in 0 until height) {
            y.position(row * buffer.strideY)
            y.get(output, row * width, width)
        }
        for (row in 0 until height / 2) {
            for (col in 0 until width / 2) {
                val index = lumaSize + row * width + 2 * col
                output[index] = v.get(row * buffer.strideV + col)
                output[index + 1] = u.get(row * buffer.strideU + col)
            }
        }
        return output
    }

    private fun encode(pixels: ByteArray, width: Int, height: Int, rotation: Int): ByteArray {
        val raw = ByteArrayOutputStream()
        check(YuvImage(pixels, ImageFormat.NV21, width, height, null)
            .compressToJpeg(Rect(0, 0, width, height), 91, raw)) { "The camera snapshot could not be encoded." }
        val jpeg = raw.toByteArray()
        if (rotation == 0) return jpeg
        val source = BitmapFactory.decodeByteArray(jpeg, 0, jpeg.size) ?: error("The camera snapshot could not be rotated.")
        try {
            val transform = Matrix().apply { postRotate(rotation.toFloat()) }
            val upright = Bitmap.createBitmap(source, 0, 0, source.width, source.height, transform, true)
            try {
                return ByteArrayOutputStream().also {
                    check(upright.compress(Bitmap.CompressFormat.JPEG, 88, it)) { "The camera snapshot could not be encoded." }
                }.toByteArray()
            } finally {
                if (upright !== source) upright.recycle()
            }
        } finally {
            source.recycle()
        }
    }
}
