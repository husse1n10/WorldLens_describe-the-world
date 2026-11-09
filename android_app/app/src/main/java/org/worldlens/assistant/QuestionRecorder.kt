package org.worldlens.assistant

import android.content.Context
import android.media.MediaRecorder
import android.os.Build
import android.os.ParcelFileDescriptor
import android.system.Os
import android.system.OsConstants
import java.io.File

internal class QuestionRecorder(private val context: Context) {
    private data class Recording(val recorder: MediaRecorder, val audio: ParcelFileDescriptor)
    private var active: Recording? = null

    @Suppress("DEPRECATION")
    fun start() {
        check(active == null)
        val audio = openTemporaryAudio()
        var recorder: MediaRecorder? = null
        try {
            val media = if (Build.VERSION.SDK_INT >= 31) MediaRecorder(context) else MediaRecorder()
            recorder = media
            media.setAudioSource(MediaRecorder.AudioSource.MIC)
            media.setOutputFormat(MediaRecorder.OutputFormat.MPEG_4)
            media.setAudioEncoder(MediaRecorder.AudioEncoder.AAC)
            media.setAudioChannels(1)
            media.setAudioEncodingBitRate(64_000)
            media.setMaxDuration(16_000)
            media.setOutputFile(audio.fileDescriptor)
            media.prepare()
            media.start()
            active = Recording(media, audio)
        } catch (error: Exception) {
            runCatching { recorder?.release() }
            runCatching { audio.close() }
            throw error
        }
    }

    fun finish(): ByteArray {
        val recording = checkNotNull(active)
        active = null
        return ParcelFileDescriptor.AutoCloseInputStream(recording.audio).use { audio ->
            try {
                recording.recorder.stop()
            } finally {
                recording.recorder.release()
            }
            check(recording.audio.statSize in 1..4_000_000L)
            Os.lseek(recording.audio.fileDescriptor, 0, OsConstants.SEEK_SET)
            audio.readBytes()
        }
    }

    fun discard() {
        val recording = active ?: return
        active = null
        runCatching { recording.recorder.release() }
        runCatching { recording.audio.close() }
    }

    private fun openTemporaryAudio(): ParcelFileDescriptor {
        val file = File.createTempFile("worldlens-question-", ".m4a", context.cacheDir)
        try {
            val handle = ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_WRITE)
            // The recorder writes through the open descriptor. Unlink the file before capture.
            if (file.delete()) return handle
            handle.close()
            error("Could not prepare private audio storage.")
        } finally {
            file.delete()
        }
    }
}
