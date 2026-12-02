package de.cs2tracker.app

import de.cs2tracker.app.data.versionOlder
import de.cs2tracker.app.ui.fmt
import de.cs2tracker.app.ui.mapName
import de.cs2tracker.app.ui.metricText
import de.cs2tracker.app.ui.pct
import de.cs2tracker.app.ui.relDay
import de.cs2tracker.app.ui.stripMarkdown
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDate

/** Anzeige wie im Dashboard (fmt(), pct(), mapName(), relDay()). */
class FormatTest {
    @Test
    fun versionen() {
        assertTrue(versionOlder("1.1.0", "1.2.0"))
        assertTrue(versionOlder("1.1", "1.2.0"))
        assertFalse(versionOlder("1.2.0", "1.2.0"))
        assertFalse(versionOlder("1.10.0", "1.2.0"))
        assertFalse(versionOlder("2.0.0", "1.2.0"))
        assertFalse(versionOlder(null, "1.2.0"))
        assertFalse(versionOlder("dev", "1.2.0"))
    }

    @Test
    fun zahlen() {
        assertEquals("1.35", fmt(1.353))
        assertEquals("84", fmt(83.67, 0))
        assertEquals("–", fmt(null))
        assertEquals("–", fmt(Double.NaN))
        assertEquals("41%", pct(0.4117))
        assertEquals("1.5°", metricText("deg", 1.5))
        assertEquals("75", metricText("int", 75.0))
        assertEquals("40%", metricText("pct", 0.4))
    }

    @Test
    fun maps() {
        assertEquals("Dust2", mapName("de_dust2"))
        assertEquals("Office", mapName("cs_office"))
        assertEquals("?", mapName(null))
    }

    @Test
    fun tage() {
        val today = LocalDate.of(2026, 12, 2)
        assertEquals("heute 21:30", relDay("2026-12-02T21:30", today))
        assertEquals("gestern 08:45", relDay("2026-12-01T08:45", today))
        assertEquals("05.11.2026 19:00", relDay("2026-11-05T19:00", today))
        assertEquals("–", relDay(null, today))
    }

    @Test
    fun markdown() {
        assertEquals("Titel\n• **x** ist fett".replace("**", ""), stripMarkdown("## Titel\n- **x** ist fett"))
    }
}
