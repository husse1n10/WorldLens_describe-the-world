package org.worldlens.assistant

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.os.Handler
import android.os.Looper
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import android.speech.tts.Voice
import java.util.UUID

internal class PhoneSpeech(context: Context, private val onPlaybackError: () -> Unit) {
    private val handler = Handler(Looper.getMainLooper())
    private val audio = requireNotNull(context.getSystemService(AudioManager::class.java))
    private val attributes = AudioAttributes.Builder()
        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
        .setUsage(AudioAttributes.USAGE_ASSISTANCE_ACCESSIBILITY)
        .build()
    private val focus = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT)
        .setAudioAttributes(attributes)
        .setOnAudioFocusChangeListener({ change -> if (change < 0) stop() }, handler)
        .build()
    private var utterance: String? = null
    private var focusHeld = false
    private var ready = false
    private var engine: TextToSpeech? = TextToSpeech(context) { status ->
        handler.post { ready = status == TextToSpeech.SUCCESS }
    }

    init {
        engine?.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
            override fun onStart(utteranceId: String) = Unit
            override fun onDone(utteranceId: String) = complete(utteranceId, false)
            override fun onStop(utteranceId: String, interrupted: Boolean) = complete(utteranceId, false)

            @Suppress("OVERRIDE_DEPRECATION") // Engines can still call the legacy overload.
            override fun onError(utteranceId: String) = complete(utteranceId, true)
            override fun onError(utteranceId: String, errorCode: Int) = complete(utteranceId, true)
        })
    }

    fun speak(text: String, language: AnswerLanguage, rate: Float): String? {
        stop()
        val speaker = engine?.takeIf { ready } ?: return "Android speech is not ready. Try Repeat answer."
        val voice = speaker.voices.orEmpty()
            .filter {
                it.locale.language == language.code && !it.isNetworkConnectionRequired &&
                    TextToSpeech.Engine.KEY_FEATURE_NOT_INSTALLED !in it.features.orEmpty()
            }
            .maxWithOrNull(compareBy<Voice> { it.locale == language.locale }.thenBy { it.quality })
        if (voice == null || speaker.setVoice(voice) != TextToSpeech.SUCCESS) {
            return "Install an offline ${language.label} voice in Android text-to-speech settings."
        }
        speaker.setAudioAttributes(attributes)
        if (audio.requestAudioFocus(focus) != AudioManager.AUDIOFOCUS_REQUEST_GRANTED) {
            return "Audio is busy. Try Repeat answer."
        }
        focusHeld = true
        val id = UUID.randomUUID().toString()
        utterance = id
        speaker.setSpeechRate(rate)
        if (speaker.speak(text, TextToSpeech.QUEUE_FLUSH, null, id) != TextToSpeech.SUCCESS) {
            stop()
            return "Speech could not start. Try Repeat answer."
        }
        return null
    }

    fun stop() {
        utterance = null
        engine?.stop()
        releaseFocus()
    }

    fun close() {
        stop()
        engine?.shutdown()
        engine = null
    }

    private fun complete(id: String, failed: Boolean) {
        handler.post {
            if (id == utterance) {
                utterance = null
                releaseFocus()
                if (failed) onPlaybackError()
            }
        }
    }

    private fun releaseFocus() {
        if (focusHeld) {
            focusHeld = false
            audio.abandonAudioFocusRequest(focus)
        }
    }
}
