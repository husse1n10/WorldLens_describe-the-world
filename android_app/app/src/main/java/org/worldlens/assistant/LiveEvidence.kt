package org.worldlens.assistant

import java.text.Normalizer
import java.time.Instant
import java.util.Locale
import kotlin.math.abs
import kotlin.math.ceil

internal enum class AssistantTask { Read, Find, Recall }

internal enum class FindTarget(val canonical: String, private val french: String) {
    Chair("chair", "chaise"),
    Bottle("bottle", "bouteille"),
    Cup("cup", "tasse"),
    Book("book", "livre"),
    Backpack("backpack", "sac à dos");

    fun label(language: AnswerLanguage): String = if (language == AnswerLanguage.French) french else canonical

    companion object {
        private val marks = Regex("\\p{M}+")
        private val spaces = Regex("\\s+")
        private val request = Regex("^(?:(?:where (?:is|are)|find|locate|ou (?:est|sont)|trouve[rz]?|localise[rz]?) )")
        private val article = Regex("^(?:a|an|the|un|une|le|la|les) ")

        fun fromSpeech(text: String, language: AnswerLanguage): FindTarget? {
            val name = fold(text).replaceFirst(request, "").replaceFirst(article, "")
            return entries.firstOrNull { name == fold(it.label(language)) }
        }

        private fun fold(value: String): String =
            Normalizer.normalize(value, Normalizer.Form.NFD)
                .replace(marks, "").lowercase(Locale.ROOT).trim().trimEnd('.', '?', '!', ' ')
                .replace(spaces, " ")
    }
}

internal enum class Side(val english: String, val french: String) {
    Left("left", "à gauche"),
    Center("near the center", "près du centre"),
    Right("right", "à droite"),
}

internal data class DetectionBox(val left: Double, val top: Double, val right: Double, val bottom: Double) {
    fun valid(): Boolean =
        left in 0.0..1.0 && top in 0.0..1.0 && right in 0.0..1.0 && bottom in 0.0..1.0 &&
            left < right && top < bottom

    fun stableSide(): Side? {
        if (!valid()) return null
        val centerX = (left + right) / 2
        return when {
            centerX < 0.36 -> Side.Left
            centerX in 0.44..0.56 -> Side.Center
            centerX > 0.64 -> Side.Right
            else -> null
        }
    }
}

internal data class DetectedObject(val target: FindTarget, val score: Double, val box: DetectionBox)

internal data class FrameEvidence(
    val detectorReady: Boolean,
    val poorView: Boolean,
    val detections: List<DetectedObject>,
) {
    fun locate(target: FindTarget): LocatedObject? {
        if (!detectorReady || poorView) return null
        val boxes = detections.filter { it.target == target && it.score in 0.60..1.0 }.map { it.box }
        if (boxes.isEmpty()) return null
        val sides = boxes.map { it.stableSide() ?: return null }.distinct().sortedBy { it.ordinal }
        return LocatedObject(sides, boxes)
    }
}

internal data class LocatedObject(val sides: List<Side>, val boxes: List<DetectionBox>)

internal const val LUMA_GRID = 24
internal const val FIND_AGE_LIMIT_MILLIS = 12_000L

internal class ViewSignature private constructor(private val rotation: Int, private val luma: IntArray) {
    fun agreesWith(current: ViewSignature, boxes: List<DetectionBox>): Boolean {
        if (rotation != current.rotation || current.luma.average() < 28 || current.luma.max() - current.luma.min() < 16) {
            return false
        }
        val differences = IntArray(luma.size) { abs(luma[it] - current.luma[it]) }
        if (differences.average() > 9) return false
        return boxes.all { box ->
            if (!box.valid()) return@all false
            val left = (box.left * LUMA_GRID).toInt()
            val top = (box.top * LUMA_GRID).toInt()
            val right = ceil(box.right * LUMA_GRID).toInt()
            val bottom = ceil(box.bottom * LUMA_GRID).toInt()
            var total = 0
            for (row in top until bottom) {
                for (col in left until right) total += differences[row * LUMA_GRID + col]
            }
            total.toDouble() / ((right - left) * (bottom - top)) <= 13
        }
    }

    companion object {
        fun fromRaw(raw: IntArray, rotation: Int): ViewSignature {
            require(raw.size == LUMA_GRID * LUMA_GRID && rotation in listOf(0, 90, 180, 270))
            val end = LUMA_GRID - 1
            val oriented = IntArray(raw.size) { index ->
                val row = index / LUMA_GRID
                val col = index % LUMA_GRID
                val source = when (rotation) {
                    90 -> (end - col) * LUMA_GRID + row
                    180 -> (end - row) * LUMA_GRID + (end - col)
                    270 -> col * LUMA_GRID + (end - row)
                    else -> index
                }
                raw[source]
            }
            return ViewSignature(rotation, oriented)
        }
    }
}

internal data class CameraStamp(val capturedAt: Instant, val tick: Long, val view: ViewSignature) {
    fun freshAt(now: Long): Boolean = now - tick in 0..FIND_AGE_LIMIT_MILLIS
}
