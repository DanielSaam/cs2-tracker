package de.cs2tracker.app

import de.cs2tracker.app.data.ApiJson
import de.cs2tracker.app.data.MatchDetail
import de.cs2tracker.app.data.Summary
import de.cs2tracker.app.data.clipLabel
import de.cs2tracker.app.data.clipList
import de.cs2tracker.app.data.clipUrl
import de.cs2tracker.app.data.headStats
import de.cs2tracker.app.data.newMatches
import de.cs2tracker.app.data.notifyText
import de.cs2tracker.app.data.shareText
import de.cs2tracker.app.data.sideScore
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Logik hinter Benachrichtigung, Clips und Teilen (Phase 3), gegen echte Server-Antworten. */
class UpdatesTest {
    private fun res(name: String) = javaClass.classLoader!!.getResource(name)!!.readText()
    private val summary = ApiJson.decodeFromString<Summary>(res("summary.json"))
    private val match = ApiJson.decodeFromString<MatchDetail>(res("match.json"))

    /** Stand vor den neuesten [n] Matches (so sah die gespeicherte Zusammenfassung vorher aus). */
    private fun before(n: Int) = summary.copy(matches = summary.matches.drop(n), live_version = 1)

    @Test
    fun neueMatchesErkennen() {
        assertTrue(newMatches(null, summary).isEmpty())             // erste Abfrage: keine Flut an Meldungen
        assertTrue(newMatches(summary, summary).isEmpty())
        assertEquals(listOf(summary.matches[0].file), newMatches(before(1), summary).map { it.file })
        assertEquals(summary.matches.take(3).map { it.file }, newMatches(before(3), summary).map { it.file })
    }

    @Test
    fun benachrichtigungEinMatch() {
        assertNull(notifyText(emptyList()))
        // Die Zeile „last“ trägt die Highlights; in matches stehen sie nicht
        val t = notifyText(listOf(summary.last!!))!!
        val m = summary.last!!
        assertEquals(m.file, t.file)
        assertTrue(t.title, t.title.contains("${m.rounds_won}:${m.rounds_lost}"))
        assertTrue(t.title.endsWith(if (m.result == "W") "Sieg" else if (m.result == "L") "Niederlage" else "Unentschieden"))
        assertTrue(t.text, t.text.startsWith("${m.kills}/${m.deaths}/${m.assists} · ADR "))
        val best = m.highlights.maxBy { it.score }
        assertTrue(t.text, t.text.endsWith("Bestes Highlight: ${best.title} (Runde ${best.r + 1})"))
        assertTrue(t.lines.isEmpty())
    }

    @Test
    fun benachrichtigungMehrere() {
        val t = notifyText(newMatches(before(3), summary))!!
        assertEquals("3 neue Matches ausgewertet", t.title)
        assertNull(t.file)                                          // Tippen öffnet die Liste
        assertEquals(3, t.lines.size)
        assertEquals(t.lines.first(), t.text)
    }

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
