package org.worldlens.assistant

import android.os.SystemClock
import kotlinx.coroutines.delay
import kotlinx.coroutines.withTimeoutOrNull

internal data class AnalyzedSnapshot(val id: String, val stamp: CameraStamp, val evidence: FrameEvidence)

internal class SnapshotAnalyzer(
    private val remote: WorldLensApi,
    private val sessionId: String,
    private val snapshots: CameraSnapshots,
) {
    private var sequence = 0

    suspend fun analyze(language: AnswerLanguage, maxAgeMillis: Long): AnalyzedSnapshot? {
        val (stamp, submitted) = withTimeoutOrNull(6_000) { submit(language) } ?: return null
        val remaining = maxAgeMillis - (SystemClock.elapsedRealtime() - stamp.tick)
        val result = withTimeoutOrNull(remaining) { waitForAnalysis(stamp, submitted) } ?: return null
        return AnalyzedSnapshot(result.id, stamp, checkNotNull(result.evidence))
    }

    suspend fun viewAgrees(snapshot: AnalyzedSnapshot, match: LocatedObject): Boolean {
        if (!snapshot.stamp.freshAt(SystemClock.elapsedRealtime())) return false
        val current = snapshots.currentView()
        return snapshot.stamp.freshAt(SystemClock.elapsedRealtime()) &&
            snapshot.stamp.view.agreesWith(current, match.boxes)
    }

    private suspend fun submit(language: AnswerLanguage): Pair<CameraStamp, SnapshotAnalysis> {
        while (true) {
            val photo = snapshots.photo()
            try {
                val submitted = remote.submitSnapshot(sessionId, ++sequence, photo, language)
                return photo.stamp to submitted
            } catch (error: ApiError) {
                val busy = error.status == 429 ||
                    (error.status == 409 && error.message == "An analysis is already running for this session.")
                if (!busy) throw error
            } finally {
                photo.jpeg.fill(0)
            }
            delay(650)
        }
    }

    private suspend fun waitForAnalysis(stamp: CameraStamp, submitted: SnapshotAnalysis): SnapshotAnalysis {
        var result = submitted
        while (result.status == AnalysisStatus.Pending) {
            delay(450)
            result = remote.snapshotAnalysis(sessionId, submitted.id, stamp.capturedAt)
        }
        check(result.status == AnalysisStatus.Completed && result.evidence != null) {
            "The laptop could not analyze the snapshot. Try a clearer view."
        }
        return result
    }
}
