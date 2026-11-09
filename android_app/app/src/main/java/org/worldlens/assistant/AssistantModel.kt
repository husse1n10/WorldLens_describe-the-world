package org.worldlens.assistant

import android.Manifest
import android.app.Application
import android.content.pm.PackageManager
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.core.content.ContextCompat
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import java.time.Duration
import java.time.Instant
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull

internal enum class CameraState(val label: String) {
    Off("Camera off"),
    Starting("Connecting camera"),
    Live("Camera live"),
    Stopping("Stopping camera"),
}

internal class AssistantModel(private val app: Application) : AndroidViewModel(app) {
    var address by mutableStateOf("")
    var token by mutableStateOf("")
    var question by mutableStateOf("")
    var language by mutableStateOf(AnswerLanguage.English)
    var speechRate by mutableFloatStateOf(1f)

    var capabilities by mutableStateOf<Capabilities?>(null)
        private set
    var cameraState by mutableStateOf(CameraState.Off)
        private set
    var status by mutableStateOf("Enter your laptop’s HTTPS address and app token.")
        private set
    var answer by mutableStateOf<SourcedAnswer?>(null)
        private set
    var recording by mutableStateOf(false)
        private set
    var working by mutableStateOf(false)
        private set
    var deleting by mutableStateOf(false)
        private set

    private var sessionId by mutableStateOf<String?>(null)
    private var revokeRequired by mutableStateOf(false)
    private var usableSession by mutableStateOf(false)
    private var api: WorldLensApi? = null
    private var visible = false
    private var playNextAnswer = false
    private var cameraJob: Job? = null
    private var workJob: Job? = null
    private var recordingTimer: Job? = null
    private var expiryJob: Job? = null
    private val recorder = QuestionRecorder(app)
    private val speech = PhoneSpeech(app) {
        if (visible && answer != null) status = "Speech playback failed. Try Repeat answer."
    }

    val hasSession: Boolean get() = sessionId != null
    val canStart: Boolean get() =
        capabilities != null && !hasSession && cameraState == CameraState.Off && !working && !deleting
    val canAsk: Boolean get() =
        usableSession && !revokeRequired && !working && !recording && !deleting &&
            (cameraState == CameraState.Live || cameraState == CameraState.Off)
    val canRecord: Boolean get() = canAsk && capabilities?.voiceInput == true

    fun foreground(visible: Boolean) {
        this.visible = visible
        if (!visible) {
            stopCamera()
        } else if (answer?.expired() == true) {
            clearAnswer()
            status = "The previous answer expired."
        }
    }

    fun connect() {
        if (!visible || working || capabilities != null) return
        runWork("Checking the backend…") {
            val client = WorldLensApi.connect(address, token)
            val info = withTimeoutOrNull(12_000) { client.status() }
                ?: error("The backend did not respond. Check its address and Wi-Fi.")
            api = client
            capabilities = info
            token = ""
            status = "Connected. Start a consented camera session."
        }
    }

    fun changeConnection() {
        if (!canStart) return
        api = null
        capabilities = null
        status = "Enter your laptop’s HTTPS address and app token."
    }

    fun cameraPermissionDenied() {
        status = "Camera permission is required. Allow it in Android Settings or try again."
    }

    fun microphonePermissionDenied() {
        status = "Microphone permission is required to record. You can type a question here."
    }

    fun startCamera() {
        if (!visible || !canStart) return
        if (!hasPermission(Manifest.permission.CAMERA)) {
            cameraPermissionDenied()
            return
        }
        val remote = api ?: return
        val consent = capabilities ?: return
        val scanLanguage = language
        cameraState = CameraState.Starting
        status = "Requesting a consented camera session…"
        cameraJob = viewModelScope.launch {
            var id: String? = null
            var wentLive = false
            var failure: String? = null
            try {
                val session = withTimeoutOrNull(12_000) { remote.createSession() }
                    ?: error("Creating the camera session timed out.")
                id = session.id
                sessionId = id
                check(session.consentVersion == consent.consentVersion) {
                    "The consent terms changed. Reconnect to review the current terms."
                }
                val allowed = withTimeoutOrNull(12_000) {
                    remote.allow(session.id, consent.consentVersion)
                    true
                }
                check(allowed == true) { "The backend did not confirm consent in time." }
                status = "Connecting the rear camera to the laptop…"
                CameraPublisher(app).run(
                    exchange = { sdp -> remote.publish(session.id, sdp, scanLanguage) },
                    onLive = {
                        wentLive = true
                        usableSession = true
                        cameraState = CameraState.Live
                        status = "Camera live. Wait for the laptop to remember a frame, then ask a question."
                    },
                )
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: Exception) {
                failure = message(error, "The camera session failed.")
            } finally {
                cameraState = CameraState.Stopping
                stopQuestionWork()
                if (id != null && !deleting) {
                    val stoppedSession = id
                    withContext(NonCancellable) {
                        val result = runCatching {
                            withTimeoutOrNull(6_000) {
                                if (wentLive) stopServerCamera(remote, stoppedSession) else revoke(remote, stoppedSession)
                                true
                            } == true
                        }.getOrDefault(false)
                        if (!result && !deleting) {
                            if (!wentLive) revokeRequired = true
                            failure = listOfNotNull(failure, "Server cleanup could not be confirmed. Retry Stop & delete session.")
                                .joinToString(" ")
                        }
                    }
                }
                cameraState = CameraState.Off
                if (!deleting && !revokeRequired) {
                    status = listOfNotNull(
                        failure,
                        if (hasSession) "Camera off. You can ask about recent frames or delete this session."
                        else "Camera off.",
                    ).joinToString(" ")
                } else if (!deleting) {
                    status = listOfNotNull(failure, "Use Stop & delete session to confirm server cleanup.")
                        .joinToString(" ")
                }
            }
        }
    }

    fun stopCamera() {
        stopQuestionWork()
        if (cameraState == CameraState.Starting || cameraState == CameraState.Live) {
            cameraState = CameraState.Stopping
            status = "Stopping camera…"
            cameraJob?.cancel()
        }
    }

    private suspend fun stopServerCamera(remote: WorldLensApi, id: String) {
        try {
            remote.stop(id)
        } catch (error: ApiError) {
            if (error.status != 403 && error.status != 404) throw error
            usableSession = false
            revokeRequired = error.status == 403
            if (!revokeRequired) sessionId = null
            question = ""
            clearAnswer()
        }
    }

    fun deleteSession() {
        val id = sessionId ?: return
        val remote = api ?: return
        if (deleting) return
        deleting = true
        revokeRequired = true
        stopCamera()
        question = ""
        clearAnswer()
        status = "Stopping and deleting the session…"
        viewModelScope.launch {
            withContext(NonCancellable) {
                try {
                    cameraJob?.join()
                    val deleted = withTimeoutOrNull(12_000) {
                        revoke(remote, id)
                        true
                    }
                    check(deleted == true) { "Deletion was not confirmed. Reconnect and retry." }
                } catch (error: Exception) {
                    status = message(error, "Deletion was not confirmed. Reconnect and retry.")
                } finally {
                    deleting = false
                }
            }
        }
    }

    private suspend fun revoke(remote: WorldLensApi, id: String) {
        val pending = try {
            remote.delete(id)
        } catch (error: ApiError) {
            if (error.status != 404) throw error
            0
        }
        usableSession = false
        revokeRequired = pending > 0
        if (revokeRequired) {
            status = "Permission revoked. Some files are pending cleanup. Retry Stop & delete session."
        } else {
            sessionId = null
            status = "Camera off. Session deleted."
        }
    }

    fun startRecording() {
        if (!visible || !canRecord) return
        if (!hasPermission(Manifest.permission.RECORD_AUDIO)) {
            microphonePermissionDenied()
            return
        }
        stopSpeaking()
        try {
            recorder.start()
            recording = true
            status = "Recording. Speak now, then stop to ask."
            recordingTimer = viewModelScope.launch {
                delay(15_000)
                finishRecording()
            }
        } catch (_: Exception) {
            status = "Could not start recording. Check microphone access or type your question."
        }
    }

    fun finishRecording() {
        if (!recording) return
        val remote = api ?: return
        val id = sessionId ?: return
        recordingTimer?.cancel()
        recordingTimer = null
        recording = false
        val audio = try {
            recorder.finish()
        } catch (_: Exception) {
            status = "Could not use that recording. Try a short spoken question again."
            return
        }
        val spokenLanguage = language
        clearAnswer()
        playNextAnswer = true
        runWork("Transcribing your question…") {
            val transcript = remote.transcribe(id, audio, spokenLanguage).take(1000)
            check(transcript.isNotBlank()) { "No speech was recognized. Try again or type your question." }
            question = transcript
            ask(remote, id, transcript, spokenLanguage)
        }
    }

    fun askQuestion(choice: EvidenceChoice? = null) {
        val remote = api ?: return
        val id = sessionId ?: return
        if (!visible || !canAsk || question.isBlank()) return
        val prior = answer
        if (choice != null && (prior == null || choice !in prior.choices || !choice.expiresAt.isAfter(Instant.now()))) {
            status = "That frame expired. Ask about a newer view."
            return
        }
        val text = if (choice != null) checkNotNull(prior).question else question.trim()
        val selectedLanguage = if (choice != null) checkNotNull(prior).language else language
        clearAnswer()
        playNextAnswer = true
        runWork("Looking at recent frames…") { ask(remote, id, text, selectedLanguage, choice?.id) }
    }

    private suspend fun ask(
        remote: WorldLensApi,
        id: String,
        text: String,
        selectedLanguage: AnswerLanguage,
        choiceId: String? = null,
    ) {
        status = "Looking at recent frames…"
        val reply = remote.ask(id, text, selectedLanguage, choiceId)
        check(!reply.expired()) { "The answer expired before it arrived. Ask about a newer view." }
        answer = reply
        status = if (reply.choices.isNotEmpty()) "Choose a matching frame." else "Answer ready."
        expiryJob = viewModelScope.launch {
            delay(Duration.between(Instant.now(), reply.expiresAt).toMillis().coerceAtLeast(0))
            if (answer === reply) {
                clearAnswer()
                status = "The previous answer expired."
            }
        }
        if (visible && playNextAnswer) speak(reply)
    }

    fun repeatAnswer() {
        val remote = api ?: return
        val previous = answer ?: return
        if (!visible || !canAsk) return
        playNextAnswer = true
        runWork("Checking the saved answer…") {
            try {
                remote.confirmSpeech(previous)
                check(!previous.expired()) { "The answer expired. Ask again." }
            } catch (error: Exception) {
                if (previous.expired() || (error is ApiError && error.status in listOf(403, 404))) clearAnswer()
                throw error
            }
            status = "Answer ready."
            if (visible && playNextAnswer && answer === previous) speak(previous)
        }
    }

    fun stopSpeaking() {
        playNextAnswer = false
        speech.stop()
    }

    private fun speak(reply: SourcedAnswer) {
        if (reply.expired()) return
        val prefix = reply.capturedAt?.let { capturedAt ->
            val seconds = Duration.between(capturedAt, Instant.now()).seconds.coerceAtLeast(0)
            if (reply.language == AnswerLanguage.French) "Image prise il y a ${seconds} secondes. "
            else "Camera frame from ${seconds} seconds ago. "
        }.orEmpty()
        speech.speak(prefix + reply.text, reply.language, speechRate)?.let { status = it }
    }

    private fun clearAnswer() {
        expiryJob?.cancel()
        expiryJob = null
        answer = null
        stopSpeaking()
    }

    private fun stopQuestionWork() {
        recordingTimer?.cancel()
        recordingTimer = null
        recorder.discard()
        recording = false
        workJob?.cancel()
        stopSpeaking()
    }

    private fun runWork(startStatus: String, block: suspend () -> Unit) {
        working = true
        status = startStatus
        workJob = viewModelScope.launch {
            try {
                block()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: Exception) {
                status = message(error, "WorldLens could not complete that request.")
            } finally {
                working = false
            }
        }
    }

    private fun hasPermission(permission: String) =
        ContextCompat.checkSelfPermission(app, permission) == PackageManager.PERMISSION_GRANTED

    private fun message(error: Exception, fallback: String): String =
        when (error) {
            is java.io.IOException, is IllegalArgumentException, is IllegalStateException -> error.message ?: fallback
            else -> fallback
        }

    override fun onCleared() {
        stopQuestionWork()
        speech.close()
    }
}
