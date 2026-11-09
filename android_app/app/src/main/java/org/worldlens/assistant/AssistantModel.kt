package org.worldlens.assistant

import android.Manifest
import android.app.Application
import android.content.pm.PackageManager
import android.os.SystemClock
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
    var useAccount by mutableStateOf(false)
    var username by mutableStateOf("")
    var password by mutableStateOf("")
    private var loginExpiry by mutableStateOf<Instant?>(null)
    private var loginTimer: Job? = null
    val signedInWithAccount: Boolean get() = loginExpiry != null
    var question by mutableStateOf("")
    var language by mutableStateOf(AnswerLanguage.English)
    var speechRate by mutableFloatStateOf(1f)

    var task by mutableStateOf(AssistantTask.Read)
        private set
    var findTarget by mutableStateOf(FindTarget.Chair)
        private set
    var findReply by mutableStateOf<FindReply?>(null)
        private set
    var capabilities by mutableStateOf<Capabilities?>(null)
        private set
    var cameraState by mutableStateOf(CameraState.Off)
        private set
    var cameraPreview by mutableStateOf<LocalCameraPreview?>(null)
        private set
    var azureReadAllowed by mutableStateOf(false)
        private set
    var status by mutableStateOf("Enter your laptop’s HTTPS address and choose how to sign in.")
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
    private var analyzer: SnapshotAnalyzer? = null
    private var visible = false
    private var playNextAnswer = false
    private var cameraJob: Job? = null
    private var workJob: Job? = null
    private var recordingTimer: Job? = null
    private var expiryJob: Job? = null
    private var cueExpiryJob: Job? = null
    private val recorder = QuestionRecorder(app)
    private val speech = PhoneSpeech(app) {
        if (visible && answer != null) status = "Speech playback failed. Try Repeat answer."
        else if (visible && findReply != null) status = "Speech playback failed. Try Find again."
    }

    val hasSession: Boolean get() = sessionId != null
    val canStart: Boolean get() =
        capabilities != null && !hasSession && cameraState == CameraState.Off && !working && !deleting
    val canAsk: Boolean get() =
        usableSession && !revokeRequired && !working && !recording && !deleting &&
            (cameraState == CameraState.Live || cameraState == CameraState.Off)
    val canRead: Boolean get() = canAsk && cameraState == CameraState.Live
    val canFind: Boolean get() = canRead && capabilities?.objectsReady == true
    val canRecord: Boolean get() = capabilities?.voiceInput == true && when (task) {
        AssistantTask.Read -> false
        AssistantTask.Find -> canFind
        AssistantTask.Recall -> canAsk
    }

    fun selectTask(value: AssistantTask) {
        if (working || recording || deleting || value == task) return
        task = value
        clearAnswer()
        status = when (value) {
            AssistantTask.Read -> "Aim at text and choose Read sign."
            AssistantTask.Find -> "Choose an object, then hold the camera steady."
            AssistantTask.Recall -> "Ask about something the camera saw recently."
        }
    }

    fun selectFindTarget(value: FindTarget) {
        if (working || recording || deleting || value == findTarget) return
        findTarget = value
        clearFindReply()
        stopSpeaking()
    }

    fun foreground(visible: Boolean) {
        this.visible = visible
        if (!visible) {
            stopCamera()
        } else if (loginExpiry?.isAfter(Instant.now()) == false) {
            endAccount(expired = true)
        } else if (answer?.expired() == true) {
            clearAnswer()
            status = "The previous answer expired."
        }
    }

    fun connect() {
        if (!visible || working || capabilities != null) return
        runWork("Checking the backend…") {
            val login = try {
                if (useAccount) {
                    withTimeoutOrNull(12_000) { WorldLensApi.login(address, username, password) }
                        ?: error("Sign-in timed out. Check the laptop and Wi-Fi.")
                } else null
            } finally {
                password = ""
            }
            val client = login?.api ?: WorldLensApi.connect(address, token)
            val info = try {
                withTimeoutOrNull(12_000) { client.status() }
                    ?: error("The backend did not respond. Check its address and Wi-Fi.")
            } catch (error: Exception) {
                if (login != null) withContext(NonCancellable) {
                    runCatching { withTimeoutOrNull(4_000) { client.logout() } }
                }
                throw error
            }
            api = client
            capabilities = info
            loginExpiry = login?.expiresAt
            if (login != null) loginTimer = viewModelScope.launch {
                delay(Duration.between(Instant.now(), login.expiresAt).toMillis().coerceAtLeast(0))
                endAccount(expired = true)
            }
            token = ""
            status = "Connected. Start a consented camera session."
        }
    }

    fun changeConnection() {
        if (!canStart) return
        if (signedInWithAccount) {
            signOut()
            return
        }
        api = null
        capabilities = null
        status = "Enter your laptop’s HTTPS address and choose how to sign in."
    }

    fun signOut() = endAccount(expired = false)

    private fun endAccount(expired: Boolean) {
        val remote = api ?: return
        if (!signedInWithAccount || deleting) return
        deleting = true
        stopCamera()
        clearAnswer()
        question = ""
        status = "Closing the connection…"
        viewModelScope.launch {
            loginTimer?.cancel()
            loginTimer = null
            cameraJob?.join()
            val confirmed = expired || runCatching {
                withTimeoutOrNull(6_000) { remote.logout(); true } == true
            }.getOrDefault(false)
            api = null
            capabilities = null
            loginExpiry = null
            sessionId = null
            revokeRequired = false
            usableSession = false
            deleting = false
            status = when {
                expired -> "Sign-in expired. Sign in again."
                confirmed -> "Signed out."
                else -> "Signed out here. The laptop could not confirm sign-out."
            }
        }
    }

    fun cameraPermissionDenied() {
        status = "Camera permission is required. Allow it in Android Settings or try again."
    }

    fun microphonePermissionDenied() {
        status = if (task == AssistantTask.Find) "Microphone permission is required to record. Use the object picker."
            else "Microphone permission is required to record. You can type a question here."
    }

    fun startCamera(allowAzure: Boolean, allowAdminView: Boolean) {
        if (!visible || !canStart) return
        if (!hasPermission(Manifest.permission.CAMERA)) {
            cameraPermissionDenied()
            return
        }
        val remote = api ?: return
        val consent = capabilities ?: return
        val azureVersion = consent.azureConsentVersion?.takeIf { allowAzure }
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
                    remote.allow(
                        session.id, azureVersion ?: consent.consentVersion, azureVersion != null,
                        signedInWithAccount && allowAdminView,
                    )
                    true
                }
                check(allowed == true) { "The backend did not confirm consent in time." }
                status = "Connecting the rear camera to the laptop…"
                val publisher = CameraPublisher(app)
                publisher.run(
                    exchange = { sdp -> remote.publish(session.id, sdp, scanLanguage) },
                    onLive = {
                        wentLive = true
                        usableSession = true
                        analyzer = SnapshotAnalyzer(remote, session.id, publisher.snapshots)
                        cameraPreview = publisher.preview
                        azureReadAllowed = azureVersion != null
                        cameraState = CameraState.Live
                        status = "Camera live. Choose Read, Find, or Recall."
                    },
                )
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: Exception) {
                failure = message(error, "The camera session failed.")
            } finally {
                cameraState = CameraState.Stopping
                cameraPreview = null
                azureReadAllowed = false
                analyzer = null
                stopQuestionWork()
                if (wentLive && failure != null && visible && !deleting) {
                    speech.speak(
                        if (language == AnswerLanguage.French) "La caméra en direct est déconnectée."
                        else "The live camera disconnected.",
                        language, speechRate,
                    )
                }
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
                    if (loginExpiry?.isAfter(Instant.now()) == false) endAccount(expired = true)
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
            status = if (task == AssistantTask.Find) "Recording. Say the object name, then stop to find."
                else "Recording. Speak now, then stop to ask."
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
        val voiceTask = task
        clearAnswer()
        playNextAnswer = true
        runWork("Transcribing your question…") {
            val transcript = remote.transcribe(id, audio, spokenLanguage).take(1000)
            if (voiceTask == AssistantTask.Find) {
                val target = FindTarget.fromSpeech(transcript, spokenLanguage)
                if (target == null) {
                    showFindReply(
                        "Choose an object in the list or say just its name.",
                        "Choisissez un objet dans la liste ou dites seulement son nom.",
                        spokenLanguage,
                    )
                } else {
                    findTarget = target
                    find(checkNotNull(analyzer), target, spokenLanguage)
                }
            } else {
                check(transcript.isNotBlank()) { "No speech was recognized. Try again or type your question." }
                question = transcript
                ask(remote, id, transcript, spokenLanguage)
            }
        }
    }

    fun readSign(useAzure: Boolean = false) {
        val remote = api ?: return
        val id = sessionId ?: return
        val source = analyzer ?: return
        if (!visible || task != AssistantTask.Read || !canRead || (useAzure && !azureReadAllowed)) return
        val requestedLanguage = language
        clearAnswer()
        playNextAnswer = true
        runWork("Reading a fresh camera frame…") {
            val snapshot = source.analyze(requestedLanguage, 45_000)
            if (snapshot == null) {
                status = "The laptop needs another moment. Hold the sign steady and try Read again."
                if (visible && playNextAnswer) speech.speak(
                    if (requestedLanguage == AnswerLanguage.French) "Gardez le panneau bien en vue et réessayez."
                    else "Hold the sign steady and try Read again.",
                    requestedLanguage, speechRate,
                )
                return@runWork
            }
            if (useAzure) {
                status = "Azure is reading the selected snapshot…"
                showAnswer(remote.readWithAzure(id, snapshot.id, requestedLanguage))
            } else {
                val prompt = if (requestedLanguage == AnswerLanguage.French) "Lisez le texte visible dans cette image."
                    else "Read the visible text in this frame."
                ask(remote, id, prompt, requestedLanguage, snapshot.id)
            }
        }
    }

    fun findObject() {
        val source = analyzer ?: return
        if (!visible || task != AssistantTask.Find || !canFind) return
        val target = findTarget
        val requestedLanguage = language
        clearAnswer()
        playNextAnswer = true
        runWork("Checking a fresh camera frame. Hold the phone steady.") { find(source, target, requestedLanguage) }
    }

    private suspend fun find(source: SnapshotAnalyzer, target: FindTarget, requestedLanguage: AnswerLanguage) {
        status = "Checking a fresh camera frame. Hold the phone steady."
        val snapshot = source.analyze(requestedLanguage, FIND_AGE_LIMIT_MILLIS)
        if (snapshot == null) {
            showFindReply("No fresh object result yet. Hold the phone steady and try again.",
                "Aucun résultat récent. Gardez le téléphone stable et réessayez.", requestedLanguage)
            return
        }
        if (!snapshot.evidence.detectorReady) {
            showFindReply("Object detection was unavailable for this frame.",
                "La détection d’objets était indisponible pour cette image.", requestedLanguage)
            return
        }
        val match = snapshot.evidence.locate(target)
        if (match == null) {
            showFindReply("I can’t confirm the ${target.canonical} or its side in this view.",
                "Je ne peux pas confirmer la position de cet objet dans l’image.", requestedLanguage)
            return
        }
        if (!source.viewAgrees(snapshot, match)) {
            showFindReply("The view changed or the frame is too old. Hold steady and try again.",
                "La vue a changé ou l’image est trop ancienne. Gardez le téléphone stable et réessayez.",
                requestedLanguage)
            return
        }
        val en = match.sides.joinToString(", ") { it.english }
        val fr = match.sides.joinToString(", ") { it.french }
        showFindReply(
            "Possible ${target.canonical}. In the camera view, $en.",
            "Objet possible, ${target.label(AnswerLanguage.French)}. Dans l’image, $fr.",
            requestedLanguage,
            snapshot.stamp,
        )
    }

    private fun showFindReply(
        english: String,
        french: String,
        requestedLanguage: AnswerLanguage,
        stamp: CameraStamp? = null,
    ) {
        val freshStamp = stamp?.takeIf { SystemClock.elapsedRealtime() - it.tick in 0..(FIND_AGE_LIMIT_MILLIS - 2_000) }
        val inFrench = requestedLanguage == AnswerLanguage.French
        val text = if (stamp != null && freshStamp == null) {
            if (inFrench) "L’image est trop ancienne pour indiquer une direction. Réessayez."
            else "The frame is too old for a direction. Try again."
        } else if (inFrench) french else english
        clearFindReply()
        val reply = FindReply(text, freshStamp?.capturedAt)
        findReply = reply
        status = "Find result ready."
        if (visible && playNextAnswer) speech.speak(reply.text, requestedLanguage, speechRate)?.let { status = it }
        if (freshStamp != null) cueExpiryJob = viewModelScope.launch {
            val remaining = FIND_AGE_LIMIT_MILLIS - (SystemClock.elapsedRealtime() - freshStamp.tick)
            delay(remaining.coerceAtLeast(0))
            if (findReply === reply) {
                clearFindReply()
                stopSpeaking()
                status = "That view has expired. Choose Find again for a new direction."
            }
        }
    }

    fun askQuestion(choice: EvidenceChoice? = null) {
        val remote = api ?: return
        val id = sessionId ?: return
        if (!visible || task != AssistantTask.Recall || !canAsk || question.isBlank()) return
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
        status = if (choiceId == null) "Looking at recent frames…" else "Checking the selected frame…"
        showAnswer(remote.ask(id, text, selectedLanguage, choiceId))
    }

    private fun showAnswer(reply: SourcedAnswer) {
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
        clearFindReply()
        stopSpeaking()
    }

    private fun clearFindReply() {
        cueExpiryJob?.cancel()
        cueExpiryJob = null
        findReply = null
    }

    private fun stopQuestionWork() {
        recordingTimer?.cancel()
        recordingTimer = null
        recorder.discard()
        recording = false
        workJob?.cancel()
        clearFindReply()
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
                if (error is ApiError && error.status == 401 && signedInWithAccount) endAccount(expired = true)
                else status = message(error, "WorldLens could not complete that request.")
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

internal data class FindReply(val text: String, val capturedAt: Instant?)
