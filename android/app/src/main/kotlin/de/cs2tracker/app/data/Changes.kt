package de.cs2tracker.app.data

/**
 * Was sich zwischen zwei Zusammenfassungen geändert hat (für Benachrichtigungen aus der Hintergrundabfrage).
 * Nur Vergleich von Server-Werten (Dateien, coach, overview.created, goals[].status), keine eigene Statistik.
 */
data class Changes(
    /** Neue Matches, neueste zuerst (wie summary.matches). */
    val newMatches: List<MatchRow> = emptyList(),
    /** Schon bekannte Matches, deren Coach-Bericht jetzt fertig ist. */
    val coachReady: List<MatchRow> = emptyList(),
    /** Neues Gesamtbild des Coaches. */
    val overview: Overview? = null,
    /** Ziele, die von „läuft“ auf „erreicht“ oder „verfehlt“ gewechselt sind. */
    val goalsDone: List<Goal> = emptyList(),
) {
    val empty: Boolean get() = newMatches.isEmpty() && coachReady.isEmpty() && overview == null && goalsDone.isEmpty()
}

/**
 * Unterschiede von [old] zu [new]. Ohne alten Stand (erste Abfrage nach dem Koppeln) gibt es nichts zu melden,
 * sonst käme beim ersten Mal jedes Match als „neu“. Ebenso bei einem anderen Spieler (anderer PC/Steam-Konto).
 */
fun changes(old: Summary?, new: Summary): Changes {
    if (old == null || (old.steamid != null && new.steamid != null && old.steamid != new.steamid)) return Changes()
    val before = old.matches.associateBy { it.file }
    val newMatches = new.matches.filter { it.file !in before }
    val coachReady = new.matches.filter { m -> m.coach && before[m.file]?.coach == false }
    val ov = new.overview?.takeIf { it.created != null && it.created != old.overview?.created }
    val oldGoals = old.goals.associateBy { it.id }
    val goalsDone = new.goals.filter { g ->
        g.status in setOf("erreicht", "verfehlt") && oldGoals[g.id]?.let { (it.status ?: "läuft") == "läuft" } == true
    }
    return Changes(newMatches, coachReady, ov, goalsDone)
}
