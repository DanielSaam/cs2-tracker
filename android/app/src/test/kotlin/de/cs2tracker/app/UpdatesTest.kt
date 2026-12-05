package de.cs2tracker.app

import de.cs2tracker.app.data.ApiJson
import de.cs2tracker.app.data.MatchDetail
import de.cs2tracker.app.data.Summary
import de.cs2tracker.app.data.clipLabel
import de.cs2tracker.app.data.clipList
import de.cs2tracker.app.data.clipUrl
import de.cs2tracker.app.data.headStats
import de.cs2tracker.app.data.shareText
import de.cs2tracker.app.data.sideScore
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** Logik hinter Clips und Teilen (Phase 3), gegen echte Server-Antworten. Benachrichtigungen: ChangesTest. */
class UpdatesTest {
    private fun res(name: String) = javaClass.classLoader!!.getResource(name)!!.readText()
    private val summary = ApiJson.decodeFromString<Summary>(res("summary.json"))
    private val match = ApiJson.decodeFromString<MatchDetail>(res("match.json"))

    @Test
    fun clips() {
        assertTrue(clipList(match).isEmpty())
        val m = ApiJson.decodeFromString<MatchDetail>(
            """{"file":"a.dem","clips":{"r4":"clips/0123456789abcdef_r05.mp4","h11":"clips/0123456789abcdef_h12.mp4",
               |"reel":"file:///D:/CS2-Tracker/clips/0123456789abcdef_reel.mp4","h2":"clips/0123456789abcdef_h03.mp4",
               |"x":"clips/kaputt.txt"}}""".trimMargin(),
        )
        val c = clipList(m)
        assertEquals(listOf("reel", "h2", "r4", "h11"), c.map { it.key })   // Zusammenschnitt zuerst, dann nach Runde
        assertEquals(listOf("Alle Highlights", "Highlight Runde 3", "Runde 5", "Highlight Runde 12"), c.map { it.label })
        assertEquals("http://192.168.1.5:8730/clips/0123456789abcdef_reel.mp4", clipUrl("http://192.168.1.5:8730/", c[0]))
        assertEquals("0123456789abcdef_r05.mp4", c[2].file)
        assertEquals("Runde 1", clipLabel("r0"))
    }

    @Test
    fun kopfUndTeilen() {
        val st = headStats(match).toMap()
        assertEquals("${match.kills}/${match.deaths}/${match.assists}", st["K / D / A"])
        assertEquals("${match.rounds}", st["Runden"])
        assertEquals(7, headStats(match).size)
        // Seiten zusammen = Endstand
        val t = sideScore(match, "T")!!.split(":").map { it.toInt() }
        val ct = sideScore(match, "CT")!!.split(":").map { it.toInt() }
        assertEquals(match.rounds_won, t[0] + ct[0])
        assertEquals(match.rounds_lost, t[1] + ct[1])
        val txt = shareText(match)
        assertTrue(txt, txt.contains("${match.rounds_won}:${match.rounds_lost}") && txt.contains(st["Rating"]!!))
        assertTrue(headStats(MatchDetail()).all { it.second.isNotEmpty() })   // leeres Match stürzt nicht ab
    }
}
