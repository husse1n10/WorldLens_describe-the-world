package org.worldlens.assistant

import java.io.IOException
import java.time.Instant
import java.time.OffsetDateTime
import java.util.Locale
import java.util.UUID
import java.util.concurrent.TimeUnit
import javax.net.ssl.SSLException
import kotlin.coroutines.resumeWithException
import kotlinx.coroutines.suspendCancellableCoroutine
import okhttp3.Call
import okhttp3.Callback
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import org.json.JSONArray
import org.json.JSONObject

internal enum class AnswerLanguage(val code: String, val locale: Locale, val label: String) {
    English("en", Locale.US, "English"),
    French("fr", Locale.FRANCE, "Français"),
}

internal data class Capabilities(
    val consentText: String,
    val consentVersion: String,
    val voiceInput: Boolean,
    val objectsReady: Boolean,
    val azureConsentVersion: String?,
)

internal data class Session(val id: String, val consentVersion: String)

internal enum class AnalysisStatus { Pending, Completed, Failed }

internal data class SnapshotAnalysis(val id: String, val status: AnalysisStatus, val evidence: FrameEvidence?)

internal data class EvidenceChoice(
    val id: String,
    val capturedAt: Instant,
    val expiresAt: Instant,
    val description: String,
)

internal data class SourcedAnswer(
    val id: String,
    val question: String,
    val text: String,
    val language: AnswerLanguage,
    val capturedAt: Instant?,
    val expiresAt: Instant,
    val choices: List<EvidenceChoice>,
    val readProvider: String? = null,
) {
    fun expired(now: Instant = Instant.now()) = !expiresAt.isAfter(now)
}

internal class ApiError(val status: Int, message: String) : IOException(message)

internal data class AccountConnection(val api: WorldLensApi, val expiresAt: Instant)

internal class WorldLensApi private constructor(private val origin: HttpUrl, private val token: String) {
    suspend fun logout() {
        post("auth/logout", JSONObject())
    }

    suspend fun status(): Capabilities {
        val data = request("GET", "status")
        check(data.optString("mode") == "local" && !data.optBoolean("cloud_processing", true)) {
            "This Android build requires the backend's local AI mode."
        }
        check(data.optBoolean("webrtc") && data.optBoolean("privacy_ready")) {
            "The backend needs live video and its face protection model before capture can start."
        }
        return Capabilities(
            consentText = data.getString("consent_text"),
            consentVersion = data.getString("consent_version"),
            voiceInput = data.optBoolean("voice_input"),
            objectsReady = data.optBoolean("object_detection_enabled") && data.optBoolean("object_model_available"),
            azureConsentVersion = data.optString("azure_read_consent_version")
                .takeIf { !data.isNull("azure_read_consent_version") && it.isNotBlank() },
        )
    }

    suspend fun createSession(): Session {
        val data = post("sessions", JSONObject())
        return Session(UUID.fromString(data.getString("id")).toString(), data.getString("consent_version"))
    }

    suspend fun allow(sessionId: String, version: String, azureAllowed: Boolean, adminAllowed: Boolean) {
        val result = post(
            "sessions/$sessionId/consent",
            JSONObject().put("decision", "allow").put("cloud_allowed", azureAllowed).put("version", version)
                .apply { if (adminAllowed) put("admin_view_allowed", true) },
        )
        check(result.getString("consent") == "allowed" && result.getBoolean("cloud_allowed") == azureAllowed) {
            "The server did not confirm the selected capture consent."
        }
    }

    suspend fun publish(sessionId: String, sdp: String, language: AnswerLanguage): String {
        val result = post(
            "sessions/$sessionId/webrtc",
            JSONObject()
                .put("type", "offer").put("role", "publisher").put("sdp", sdp)
                .put("options", JSONObject().put("mode", "read").put("language", language.code)),
        )
        check(result.getString("type") == "answer") { "The server returned an invalid video answer." }
        return result.getString("sdp")
    }

    suspend fun stop(sessionId: String) {
        post("sessions/$sessionId/stop", JSONObject())
    }

    suspend fun delete(sessionId: String): Int {
        val result = request("DELETE", "sessions/$sessionId")
        check(result.getString("consent") == "revoked") { "The server did not confirm revocation." }
        return result.getInt("files_pending_cleanup")
    }

    suspend fun submitSnapshot(
        sessionId: String,
        sequence: Int,
        photo: CameraPhoto,
        language: AnswerLanguage,
    ): SnapshotAnalysis {
        val body = MultipartBody.Builder().setType(MultipartBody.FORM)
            .addFormDataPart("session_id", sessionId)
            .addFormDataPart("request_id", UUID.randomUUID().toString())
            .addFormDataPart("sequence", sequence.toString())
            .addFormDataPart("captured_at", photo.stamp.capturedAt.toString())
            .addFormDataPart("language", language.code)
            .addFormDataPart("scan_mode", "read")
            .addFormDataPart("image", "snapshot.jpg", photo.jpeg.toRequestBody("image/jpeg".toMediaType()))
            .build()
        return parseSnapshot(request("POST", "analyses", body), sessionId, photo.stamp.capturedAt)
    }

    suspend fun snapshotAnalysis(sessionId: String, id: String, capturedAt: Instant): SnapshotAnalysis {
        val result = parseSnapshot(request("GET", "analyses/$id"), sessionId, capturedAt)
        check(result.id == id) { "The backend returned a different snapshot." }
        return result
    }

    suspend fun transcribe(sessionId: String, audio: ByteArray, language: AnswerLanguage): String {
        val body = MultipartBody.Builder().setType(MultipartBody.FORM)
            .addFormDataPart("session_id", sessionId)
            .addFormDataPart("language", language.code)
            .addFormDataPart("audio", "question.m4a", audio.toRequestBody("audio/mp4".toMediaType()))
            .build()
        return request("POST", "transcriptions", body).getString("text").trim()
    }

    suspend fun ask(
        sessionId: String,
        question: String,
        language: AnswerLanguage,
        choiceId: String? = null,
    ): SourcedAnswer {
        val input = JSONObject().put("question", question).put("language", language.code)
        if (choiceId == null) {
            input.put("session_id", sessionId).put("recent_seconds", 300)
        } else {
            input.put("analysis_id", choiceId)
        }
        return parseAnswer(post("questions", input), sessionId, language, choiceId)
    }

    suspend fun readWithAzure(sessionId: String, snapshotId: String, language: AnswerLanguage): SourcedAnswer {
        val input = JSONObject().put("session_id", sessionId).put("language", language.code)
        return parseAnswer(post("analyses/$snapshotId/azure-read", input), sessionId, language, snapshotId)
    }

    private fun parseAnswer(
        data: JSONObject, sessionId: String, language: AnswerLanguage, choiceId: String?,
    ): SourcedAnswer {
        check(data.getString("session_id") == sessionId && data.getString("language") == language.code) {
            "The server returned an answer for a different session or language."
        }
        check(choiceId == null || data.optString("analysis_id") == choiceId) {
            "The server returned an answer for a different snapshot."
        }
        val choices = data.optJSONArray("candidates")
        return SourcedAnswer(
            id = UUID.fromString(data.getString("id")).toString(),
            question = data.getString("question"),
            text = data.getString("answer"),
            language = language,
            capturedAt = if (data.isNull("captured_at")) null else timestamp(data.getString("captured_at")),
            expiresAt = timestamp(data.getString("expires_at")),
            readProvider = data.optString("read_provider").takeIf { it in setOf("azure", "local_fallback") },
            choices = if (choices == null) emptyList() else List(choices.length()) { index ->
                val item = choices.getJSONObject(index)
                EvidenceChoice(
                    id = UUID.fromString(item.getString("id")).toString(),
                    capturedAt = timestamp(item.getString("captured_at")),
                    expiresAt = timestamp(item.getString("expires_at")),
                    description = item.getString("description"),
                )
            },
        )
    }

    suspend fun confirmSpeech(answer: SourcedAnswer) {
        post("speech-text", JSONObject().put("question_id", answer.id).put("language", answer.language.code))
    }

    private suspend fun post(path: String, data: JSONObject): JSONObject =
        request("POST", path, data.toString().toRequestBody("application/json".toMediaType()))

    private suspend fun request(method: String, path: String, body: RequestBody? = null): JSONObject =
        suspendCancellableCoroutine { continuation ->
            val url = origin.newBuilder().addPathSegments(path).build()
            val request = Request.Builder()
                .url(url)
                .apply { if (token.isNotEmpty()) header("Authorization", "Bearer $token") }
                .header("Accept", "application/json")
                .method(method, body)
                .build()
            val call = http.newCall(request)
            continuation.invokeOnCancellation { call.cancel() }
            call.enqueue(object : Callback {
                override fun onFailure(call: Call, e: IOException) {
                    val error = if (e is SSLException) {
                        IOException("Check the HTTPS address and the installed WorldLens CA certificate.", e)
                    } else {
                        IOException("Could not reach the backend. Check Wi-Fi and the running server.", e)
                    }
                    continuation.resumeWithException(error)
                }

                override fun onResponse(call: Call, response: Response) {
                    val result = runCatching {
                        response.use {
                            val raw = it.body.string()
                            if (!it.isSuccessful) {
                                val detail = runCatching { JSONObject(raw).optString("detail") }.getOrNull()
                                throw ApiError(it.code, detail?.take(240)?.ifBlank { null } ?: "Server error (${it.code}).")
                            }
                            if (raw.isBlank()) JSONObject() else JSONObject(raw)
                        }
                    }
                    continuation.resumeWith(result)
                }
            })
        }

    companion object {
        private val http = OkHttpClient.Builder()
            .followRedirects(false)
            .followSslRedirects(false)
            .retryOnConnectionFailure(false)
            .connectTimeout(8, TimeUnit.SECONDS)
            .readTimeout(210, TimeUnit.SECONDS)
            .writeTimeout(20, TimeUnit.SECONDS)
            .callTimeout(230, TimeUnit.SECONDS)
            .build()

        private fun backendAddress(address: String): HttpUrl {
            val url = address.trim().toHttpUrlOrNull()
            require(
                url != null && url.isHttps && url.encodedPath == "/" &&
                    url.username.isEmpty() && url.password.isEmpty() && url.query == null && url.fragment == null
            ) { "Use the backend HTTPS address without /app or /dashboard." }
            return url
        }

        suspend fun login(address: String, username: String, password: String): AccountConnection {
            val origin = backendAddress(address)
            require(username.isNotBlank() && password.isNotEmpty()) { "Enter your username and password." }
            val data = WorldLensApi(origin, "").post(
                "auth/login", JSONObject().put("username", username.trim()).put("password", password),
            )
            return AccountConnection(
                WorldLensApi(origin, data.getString("access_token")), Instant.parse(data.getString("expires_at")),
            )
        }

        fun connect(address: String, token: String): WorldLensApi {
            val url = backendAddress(address)
            val credential = token.trim()
            require(credential.length >= 32 && credential.all { it in '!'..'~' }) { "Enter your app access token." }
            return WorldLensApi(url, credential)
        }
    }
}

private fun timestamp(value: String): Instant = OffsetDateTime.parse(value).toInstant()

internal fun parseSnapshot(data: JSONObject, sessionId: String, capturedAt: Instant): SnapshotAnalysis {
    check(
        data.getString("session_id") == sessionId && data.getString("privacy_state") == "redacted" &&
            data.getString("mode") == "local" && timestamp(data.getString("captured_at")) == capturedAt,
    ) { "The server returned an unverified camera snapshot." }
    val status = when (data.getString("status")) {
        "queued", "running" -> AnalysisStatus.Pending
        "completed" -> AnalysisStatus.Completed
        else -> AnalysisStatus.Failed
    }
    val evidence = if (status == AnalysisStatus.Completed) parseEvidence(data.getJSONObject("result")) else null
    return SnapshotAnalysis(UUID.fromString(data.getString("id")).toString(), status, evidence)
}

private fun parseEvidence(result: JSONObject): FrameEvidence {
    val issues = result.optJSONObject("image_quality")?.optJSONArray("issues") ?: JSONArray()
    val poorView = (0 until issues.length()).any { issues.optString(it) in setOf("dark", "blurred", "obstructed") }
    val observations = result.optJSONArray("objects") ?: JSONArray()
    val detections = (0 until observations.length()).mapNotNull { index ->
        val row = observations.optJSONObject(index) ?: return@mapNotNull null
        if (row.optString("source") != "yolox" || row.isNull("model_revision") ||
            row.optString("model_revision").isBlank()
        ) return@mapNotNull null
        val target = FindTarget.entries.firstOrNull { it.canonical == row.optString("source_label") }
            ?: return@mapNotNull null
        val bounds = row.optJSONArray("box") ?: return@mapNotNull null
        if (bounds.length() != 4) return@mapNotNull null
        val box = DetectionBox(bounds.optDouble(0), bounds.optDouble(1), bounds.optDouble(2), bounds.optDouble(3))
        DetectedObject(target, row.optDouble("score"), box)
    }
    return FrameEvidence(result.optString("object_detection_status") == "completed", poorView, detections)
}
