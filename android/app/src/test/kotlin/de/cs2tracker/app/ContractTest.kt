package de.cs2tracker.app

import de.cs2tracker.app.data.ApiJson
import de.cs2tracker.app.data.GsiEnvelope
import de.cs2tracker.app.data.MatchDetail
import de.cs2tracker.app.data.Summary
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Echte Antworten des Live-Servers (aus simulierten Demos, siehe docs/android.md „Testdaten“) müssen sich lesen
 * lassen. Bricht ein Test, hat sich die Schnittstelle /api/v1 geändert.
 */
class ContractTest {
    private fun res(name: String) = javaClass.classLoader!!.getResource(name)!!.readText()

    @Test
    fun summaryLiest() {
        val s = ApiJson.decodeFromString<Summary>(res("summary.json"))
        assertEquals(1, s.api)
        assertEquals(s.total, s.matches.size)
        val last = s.last!!
        assertEquals(s.matches.first().file, last.file)              // Liste: neueste zuerst
        assertEquals(s.form.last().file, last.file)                  // Formkurve: älteste zuerst
        assertTrue(last.highlights.size in 1..3)
        assertTrue(last.highlights.zipWithNext().all { (a, b) -> a.score >= b.score })
        assertNotNull(last.prev_rating)
        val adr = s.metrics["adr"]!!
        assertEquals("int", adr.fmt)
        assertTrue(adr.quality in setOf("good", "meh", "bad"))
        assertEquals("hs", s.goals.single().metric)
        assertEquals("läuft", s.goals.single().status)
        assertNull(s.goals.single().value)                          // noch keine Matches nach dem Start
    }

    @Test
    fun matchLiest() {
        val m = ApiJson.decodeFromString<MatchDetail>(res("match.json"))
        assertEquals(m.rounds, m.rounds_detail.size)
        assertEquals(m.rounds_won, m.rounds_detail.count { it.w })
        assertEquals(m.kills, m.rounds_detail.sumOf { it.k })
        assertTrue(m.scoreboard.any { it.mate } && m.scoreboard.any { !it.mate })
        assertNotNull(m.replay)
    }

    /** GET /api/gsi im Rundenende (gsi_sim.py, Bombe explodiert), ohne die Map-Hinweise „here“. */
    @Test
    fun gsiLiest() {
        val e = ApiJson.decodeFromString<GsiEnvelope>(res("gsi.json"))
        assertEquals(30.0, e.stale_s)
        val s = e.state!!
        assertEquals("de_mirage", s.map!!.name)
        assertEquals(s.map.ct + s.map.t, s.map.wins.size)
        assertEquals("over", s.round!!.phase)
        assertEquals("T", s.me!!.team)
        assertEquals("eco", s.buy!!.k)                                // Kauf-Tipp für die nächste Runde
        assertTrue(s.buy.t.startsWith("Nächste Runde: "))
        assertNull(s.clock)                                          // im Rundenende keine Uhr
        assertNull(s.bomb_timer)                                     // Bombe explodiert
        assertTrue(s.enemy!!.level.isNotEmpty() && s.enemy.why.isNotEmpty())
        assertEquals(s.rounds.size, s.adr_n)
    }

    @Test
    fun fehlendeFelderSindErlaubt() {
        // Alte Matches ohne Demo: nur Kopfdaten, unbekannte Felder kommen später dazu
        val s = ApiJson.decodeFromString<Summary>("""{"api":1,"matches":[{"file":"a.dem","neu":42}],"last":null}""")
        assertEquals(1, s.matches.size)
        assertNull(s.matches[0].rating)
        val m = ApiJson.decodeFromString<MatchDetail>("""{"file":"a.dem","rounds_detail":[{"w":true}]}""")
        assertEquals(1, m.rounds_detail.size)
    }
}
