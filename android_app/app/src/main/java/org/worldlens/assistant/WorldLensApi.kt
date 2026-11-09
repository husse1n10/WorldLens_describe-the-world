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
import org.json.JSONObject

internal enum class AnswerLanguage(val code: String, val locale: Locale, val label: String) {
    English("en", Locale.US, "English"),
    French("fr", Locale.FRANCE, "Français"),
}

internal data class Capabilities(
    val consentText: String,
    val consentVersion: String,
    val voiceInput: Boolean,
)

internal data class Session(val id: String, val consentVersion: String)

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
) {
    fun expired(now: Instant = Instant.now()) = !expiresAt.isAfter(now)
}

internal class ApiError(val status: Int, message: String) : IOException(message)

internal class WorldLensApi private constructor(private val origin: HttpUrl, private val token: String) {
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
        )
    }

    suspend fun createSession(): Session {
        val data = post("sessions", JSONObject())
        return Session(UUID.fromString(data.getString("id")).toString(), data.getString("consent_version"))
    }

    suspend fun allow(sessionId: String, version: String) {
        val result = post(
            "sessions/$sessionId/consent",
            JSONObject().put("decision", "allow").put("cloud_allowed", false).put("version", version),
        )
        check(result.getString("consent") == "allowed" && !result.getBoolean("cloud_allowed")) {
            "The server did not confirm local capture consent."
        }
    }

    suspend fun publish(sessionId: String, sdp: String, language: AnswerLanguage): String {
        val result = post(
            "sessions/$sessionId/webrtc",
            JSONObject()
                .put("type", "offer").put("role", "publisher").put("sdp", sdp)
                .put("options", JSONObject().put("mode", "describe").put("language", language.code)),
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
        val data = post("questions", input)
        check(data.getString("session_id") == sessionId && data.getString("language") == language.code) {
            "The server returned an answer for a different session or language."
        }
        val choices = data.optJSONArray("candidates")
        return SourcedAnswer(
            id = UUID.fromString(data.getString("id")).toString(),
            question = data.getString("question"),
            text = data.getString("answer"),
            language = language,
            capturedAt = if (data.isNull("captured_at")) null else timestamp(data.getString("captured_at")),
            expiresAt = timestamp(data.getString("expires_at")),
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
                .header("Authorization", "Bearer $token")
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
                            JSONObject(raw)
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

        fun connect(address: String, token: String): WorldLensApi {
            val url = address.trim().toHttpUrlOrNull()
            require(
                url != null && url.isHttps && url.encodedPath == "/" &&
                    url.username.isEmpty() && url.password.isEmpty() && url.query == null && url.fragment == null
            ) { "Use the backend HTTPS address without /app or /dashboard." }
            val credential = token.trim()
            require(credential.length >= 32 && credential.all { it in '!'..'~' }) { "Enter your app access token." }
            return WorldLensApi(url, credential)
        }
    }
}

private fun timestamp(value: String): Instant = OffsetDateTime.parse(value).toInstant()
