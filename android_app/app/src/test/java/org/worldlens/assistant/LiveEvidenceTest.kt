package org.worldlens.assistant

import java.time.Instant
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class LiveEvidenceTest {
    private val capturedAt = Instant.parse("2026-11-09T12:00:00.127Z")
    private val left = DetectionBox(0.07, 0.25, 0.23, 0.78)
    private val middle = DetectionBox(0.45, 0.25, 0.55, 0.78)
    private val right = DetectionBox(0.74, 0.25, 0.92, 0.78)

    @Test
    fun reportsOnlyHighScoringSupportedMatches() {
        val evidence = FrameEvidence(true, false, listOf(
            DetectedObject(FindTarget.Chair, 0.84, left),
            DetectedObject(FindTarget.Chair, 0.63, right),
            DetectedObject(FindTarget.Chair, 0.59, middle),
            DetectedObject(FindTarget.Bottle, 0.96, middle),
        ))
        assertEquals(listOf(Side.Left, Side.Right), evidence.locate(FindTarget.Chair)?.sides)
        assertEquals(listOf(Side.Center), evidence.locate(FindTarget.Bottle)?.sides)
        assertNull(evidence.locate(FindTarget.Cup))
    }

    @Test
    fun withholdsDirectionForPoorOrAmbiguousEvidence() {
        val nearBoundary = DetectionBox(0.35, 0.20, 0.45, 0.7)
        val clear = FrameEvidence(true, false, listOf(DetectedObject(FindTarget.Chair, 0.83, left)))
        assertNull(clear.copy(detectorReady = false).locate(FindTarget.Chair))
        assertNull(clear.copy(poorView = true).locate(FindTarget.Chair))
        assertNull(clear.copy(detections = listOf(DetectedObject(FindTarget.Chair, 0.95, nearBoundary))).locate(FindTarget.Chair))
        assertNull(DetectionBox(Double.NaN, 0.1, 0.5, 0.7).stableSide())
        assertNull(DetectionBox(0.7, 0.1, 0.5, 0.7).stableSide())
    }

    @Test
    fun rejectsRotationAndSceneChanges() {
        val raw = grid()
        val initial = ViewSignature.fromRaw(raw, 0)
        assertTrue(initial.agreesWith(ViewSignature.fromRaw(raw.copyOf(), 0), listOf(left)))
        assertFalse(initial.agreesWith(ViewSignature.fromRaw(raw, 90), listOf(left)))
        assertFalse(initial.agreesWith(ViewSignature.fromRaw(IntArray(raw.size) { 19 }, 0), listOf(left)))
        assertFalse(initial.agreesWith(ViewSignature.fromRaw(IntArray(raw.size) { 240 - raw[it] }, 0), listOf(left)))
    }

    @Test
    fun comparesTheDetectedRegionInUprightCoordinates() {
        val raw = grid()
        val changed = raw.copyOf()
        for (row in LUMA_GRID - 4 until LUMA_GRID) {
            for (col in 0 until 4) changed[row * LUMA_GRID + col] = 220
        }
        val topLeft = DetectionBox(0.01, 0.01, 0.15, 0.15)
        val bottomRight = DetectionBox(0.85, 0.85, 0.99, 0.99)
        val before90 = ViewSignature.fromRaw(raw, 90)
        val after90 = ViewSignature.fromRaw(changed, 90)
        assertFalse(before90.agreesWith(after90, listOf(topLeft)))
        assertTrue(before90.agreesWith(after90, listOf(bottomRight)))
        val before270 = ViewSignature.fromRaw(raw, 270)
        val after270 = ViewSignature.fromRaw(changed, 270)
        assertTrue(before270.agreesWith(after270, listOf(topLeft)))
        assertFalse(before270.agreesWith(after270, listOf(bottomRight)))
    }

    @Test
    fun usesElapsedTimeForFreshness() {
        val stamp = CameraStamp(capturedAt, 5_000, ViewSignature.fromRaw(grid(), 0))
        assertTrue(stamp.freshAt(5_000))
        assertTrue(stamp.freshAt(5_000 + FIND_AGE_LIMIT_MILLIS))
        assertFalse(stamp.freshAt(5_001 + FIND_AGE_LIMIT_MILLIS))
        assertFalse(stamp.freshAt(4_999))
    }

    @Test
    fun supportsSimpleNamesWithoutDroppingQualifiers() {
        assertEquals(FindTarget.Chair, FindTarget.fromSpeech("Where is the chair?", AnswerLanguage.English))
        assertEquals(FindTarget.Backpack, FindTarget.fromSpeech("Où est le sac à dos ?", AnswerLanguage.French))
        assertEquals(FindTarget.Cup, FindTarget.fromSpeech("Une tasse.", AnswerLanguage.French))
        assertNull(FindTarget.fromSpeech("Find a red cup.", AnswerLanguage.English))
        assertNull(FindTarget.fromSpeech("Where is the door?", AnswerLanguage.English))
        assertNull(FindTarget.fromSpeech("Is it safe to walk past the chair?", AnswerLanguage.English))
    }

    @Test
    fun parsesOnlyDetectorEvidenceFromTheAuthorizedSnapshot() {
        val analysis = snapshot()
        val result = analysis.getJSONObject("result")
        result.put("objects", JSONArray()
            .put(objectRow("unverified_caption", 1.0, left))
            .put(objectRow("yolox", 0.86, right)))
        val evidence = parseSnapshot(analysis, "session-a", capturedAt).evidence
        assertEquals(listOf(Side.Right), evidence?.locate(FindTarget.Chair)?.sides)
        assertThrows(IllegalStateException::class.java) { parseSnapshot(analysis, "session-b", capturedAt) }
        assertThrows(IllegalStateException::class.java) { parseSnapshot(analysis, "session-a", capturedAt.minusSeconds(1)) }
        analysis.put("privacy_state", "raw")
        assertThrows(IllegalStateException::class.java) { parseSnapshot(analysis, "session-a", capturedAt) }
    }

    @Test
    fun pendingSnapshotDoesNotOfferADirection() {
        val pending = snapshot().put("status", "running").put("result", JSONObject.NULL)
        val analysis = parseSnapshot(pending, "session-a", capturedAt)
        assertEquals(AnalysisStatus.Pending, analysis.status)
        assertNull(analysis.evidence)
    }

    private fun grid() = IntArray(LUMA_GRID * LUMA_GRID) { 55 + (it % LUMA_GRID) * 3 }

    private fun snapshot() = JSONObject()
        .put("id", "fd6a03f7-9c1d-49e6-8674-9df164011cf9")
        .put("session_id", "session-a")
        .put("status", "completed")
        .put("captured_at", "2026-11-09T12:00:00.127000+00:00")
        .put("mode", "local")
        .put("privacy_state", "redacted")
        .put("result", JSONObject().put("object_detection_status", "completed"))

    private fun objectRow(source: String, score: Double, box: DetectionBox) = JSONObject()
        .put("source", source)
        .put("source_label", "chair")
        .put("score", score)
        .put("model_revision", "yolox-s-test")
        .put("box", JSONArray(listOf(box.left, box.top, box.right, box.bottom)))
}
