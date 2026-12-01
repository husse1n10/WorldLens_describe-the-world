package org.aidescribesworld.ai_describes_world

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class DoorViewportTest {
    private val view = DoorViewport(left = 80, top = 0, width = 480, height = 640)
    private val closed = floatArrayOf(205f, 100f, 395f, 550f, .78f, 1f)

    @Test fun requiresClosedDoorClassAndUsableGeometry() {
        assertTrue(view.hasClosedDoor(listOf(closed)))
        assertFalse(view.hasClosedDoor(listOf(floatArrayOf(255f, 160f, 315f, 631f, .84f, 1f))))
        assertFalse(view.hasClosedDoor(listOf(floatArrayOf(257f, 149f, 407f, 583f, .50f, 1f))))
        assertFalse(view.hasClosedDoor(listOf(floatArrayOf(15f, 90f, 62f, 640f, .93f, 1f))))
        assertFalse(view.hasClosedDoor(emptyList()))
    }

    @Test fun disagreeingEvidenceForTheSameDoorSuppressesTheAlert() {
        for (kind in listOf(0f, 3f, 4f)) {
            val alternative = floatArrayOf(180f, 130f, 389f, 560f, .55f, kind)
            assertFalse(view.hasClosedDoor(listOf(alternative)))
            assertFalse(view.hasClosedDoor(listOf(closed, alternative)))
        }
        val separateOpening = floatArrayOf(440f, 80f, 550f, 512f, .90f, 0f)
        assertTrue(view.hasClosedDoor(listOf(closed, separateOpening)))
    }

    @Test fun independentModelVetoesAnOpenDoorInTheSameLocation() {
        fun verify(centerX: Float, closedScore: Float, openScore: Float) =
            listOf(centerX, 330f, 180f, 390f, closedScore, openScore).map { floatArrayOf(it) }

        assertFalse(view.hasClosedDoor(listOf(closed), verify(300f, .30f, .91f)))
        assertTrue(view.hasClosedDoor(listOf(closed), verify(300f, .85f, .91f)))
        assertTrue(view.hasClosedDoor(listOf(closed), verify(300f, .30f, .59f)))
        assertTrue(view.hasClosedDoor(listOf(closed), verify(500f, .30f, .91f)))
    }
}
