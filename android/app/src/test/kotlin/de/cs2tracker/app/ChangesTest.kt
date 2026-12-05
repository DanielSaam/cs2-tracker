package de.cs2tracker.app

import de.cs2tracker.app.data.ApiJson
import de.cs2tracker.app.data.Overview
import de.cs2tracker.app.data.Summary
import de.cs2tracker.app.data.changes
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Was die Hintergrundabfrage meldet: Vergleich zweier Zusammenfassungen. Grundlage ist die echte Server-Antwort
 * (summary.json, docs/android.md „Testdaten“); der „alte“ Stand entsteht daraus durch Weglassen/Ändern.
 */
class ChangesTest {
    private val s = ApiJson.decodeFromString<Summary>(javaClass.classLoader!!.getResource("summary.json")!!.readText())

    @Test
    fun ohneAltenStandNichts() {
        assertTrue(changes(null, s).empty)
        assertTrue(changes(s, s).empty)
        assertTrue(noteTexts(changes(s, s), s).isEmpty())
    }

    @Test
    fun neuesMatch() {
        val old = s.copy(matches = s.matches.drop(1))
        val c = changes(old, s)
        assertEquals(listOf(s.matches.first().file), c.newMatches.map { it.file })
        val n = noteTexts(c, s).single()
        val m = s.last!!
        assertEquals(Notify.CH_MATCH, n.channel)
        assertEquals("match:" + m.file, n.open)
        assertTrue(n.title, n.title.startsWith("Neues Match: ") && n.title.contains("${m.rounds_won}:${m.rounds_lost}"))
        assertTrue(n.text, n.text.startsWith("${m.kills}/${m.deaths}/${m.assists} · ADR "))
        // Highlights stehen nur in summary.last: bestes als zweite Zeile (aufgeklappt sichtbar)
        val best = m.highlights.maxBy { it.score }
        assertTrue(n.text, n.text.endsWith("\nBestes Highlight: ${best.title} (Runde ${best.r + 1})"))
        assertEquals(null, bestHighlight(s.matches[1], s))
    }

    @Test
    fun vieleNeueMatchesZusammengefasst() {
        val old = s.copy(matches = s.matches.takeLast(2))
        val notes = noteTexts(changes(old, s), s)
        assertEquals(1, notes.size)
        assertEquals("${s.matches.size - 2} neue Matches ausgewertet", notes[0].title)
        assertEquals(s.matches.size - 2, notes[0].lines.size)
        assertEquals("matches", notes[0].open)              // Tippen öffnet die Liste
    }

    @Test
    fun anderesKontoMeldetNichts() {
        assertTrue(changes(s.copy(steamid = "123", matches = emptyList()), s).empty)
    }

    @Test
    fun coachUndGesamtbild() {
        val file = s.matches[2].file
        val new = s.copy(matches = s.matches.map { if (it.file == file) it.copy(coach = true) else it },
            overview = Overview(text = "## Gesamtbild\n**Stärken:** Trades", created = "2026-12-03T20:00"))
        val c = changes(s, new)
        assertEquals(listOf(file), c.coachReady.map { it.file })
        assertEquals("2026-12-03T20:00", c.overview?.created)
        val notes = noteTexts(c, new)
        assertEquals(listOf(Notify.CH_COACH, Notify.CH_COACH), notes.map { it.channel })
        assertEquals("Gesamtbild Stärken: Trades", notes[1].text)
        assertTrue(changes(new, new).empty)              // gleiches Gesamtbild nicht noch einmal
    }

    @Test
    fun zielErreicht() {
        val g = s.goals.single()
        val new = s.copy(goals = listOf(g.copy(status = "erreicht", done = g.matches, value = 0.5, on_track = true)))
        val c = changes(s, new)
        assertEquals(listOf(g.id), c.goalsDone.map { it.id })
        val n = noteTexts(c, new).single()
        assertEquals("Ziel erreicht: " + s.metrics["hs"]!!.label, n.title)
        assertEquals("Ziel mind. 45% · geschafft 50% in 5 Matches", n.text)
        assertTrue(changes(new, new).empty)              // nur beim Wechsel
    }
}
