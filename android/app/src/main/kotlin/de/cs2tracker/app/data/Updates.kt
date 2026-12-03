package de.cs2tracker.app.data

import de.cs2tracker.app.ui.fmt
import de.cs2tracker.app.ui.mapName
import de.cs2tracker.app.ui.pct
import de.cs2tracker.app.ui.resultText
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull

// Reine Logik hinter Benachrichtigungen, Clips und Teilen (ohne Android, darum per Unit-Test prüfbar).

/**
 * Matches, die in [new] dazugekommen sind, neueste zuerst. Ohne alten Stand (erste Abfrage nach dem Koppeln)
 * keine: sonst käme für jedes vorhandene Match eine Meldung.
 */
fun newMatches(old: Summary?, new: Summary): List<MatchRow> {
    if (old == null) return emptyList()
    val known = old.matches.mapTo(HashSet()) { it.file }
    return new.matches.filter { it.file !in known }
}

/** „Mirage 13:9 · Sieg“ */
fun matchTitle(m: MatchRow): String =
    "${mapName(m.map)} ${m.rounds_won ?: "–"}:${m.rounds_lost ?: "–"} · ${resultText(m.result)}"

/** „22/15/4 · ADR 95 · HS 48% · Rating 1.24“ (Werte vom Server, wie die Übersicht). */
fun matchLine(m: MatchRow): String = listOf(
    "${m.kills ?: "–"}/${m.deaths ?: "–"}/${m.assists ?: "–"}",
    "ADR ${fmt(m.adr, 0)}",
    "HS ${pct(m.hs)}",
    "Rating ${fmt(m.rating)}",
).joinToString(" · ")

/** Titel, Kurztext und (bei mehreren) eine Zeile pro Match für die Benachrichtigung. */
data class NotifyText(val title: String, val text: String, val lines: List<String>, val file: String?)

fun notifyText(fresh: List<MatchRow>): NotifyText? {
    if (fresh.isEmpty()) return null
    if (fresh.size == 1) {
        val m = fresh.single()
        val hl = m.highlights.maxByOrNull { it.score }
        val text = matchLine(m) + (hl?.let { "\nBestes Highlight: ${it.title} (Runde ${it.r + 1})" } ?: "")
        return NotifyText(matchTitle(m), text, emptyList(), m.file)
    }
    val lines = fresh.map { "${matchTitle(it)} · Rating ${fmt(it.rating)}" }
    return NotifyText("${fresh.size} neue Matches ausgewertet", lines.first(), lines, null)
}

// ---- Clips (Ordner clips/ am PC, siehe docs/clips.md)

/** Ein aufgenommener Clip: [key] wie in m.clips („reel“, „h4“, „r4“, 0-basiert), [file] = Dateiname am Server. */
data class Clip(val key: String, val label: String, val file: String)

/** Beschriftung wie clip_label() am PC. */
fun clipLabel(key: String): String {
    if (key == "reel") return "Alle Highlights"
    val n = key.drop(1).toIntOrNull() ?: return key
    return if (key.startsWith("h")) "Highlight Runde ${n + 1}" else "Runde ${n + 1}"
}

/**
 * Clips eines Matches: erst der Zusammenschnitt, dann Highlights und Runden nach Runde. Der Pfad im Match ist
 * relativ zum Dashboard („clips/…mp4“) oder bei anderem Laufwerk eine file://-Adresse; der Server liefert jede
 * Datei unter /clips/<Dateiname>.
 */
fun clipList(m: MatchDetail): List<Clip> {
    val c = m.clips ?: return emptyList()
    return c.mapNotNull { (k, v) ->
        val path = (v as? JsonPrimitive)?.contentOrNull ?: return@mapNotNull null
        val file = path.substringAfterLast('/').substringAfterLast('\\')
        if (!file.endsWith(".mp4")) null else Clip(k, clipLabel(k), file)
    }.sortedWith(compareBy({ if (it.key == "reel") 0 else 1 }, { it.key.drop(1).toIntOrNull() ?: 0 }, { it.key }))
}

fun clipUrl(base: String, c: Clip): String = base.trimEnd('/') + "/clips/" + c.file

// ---- Kopf eines Matches (App und Bild zum Teilen zeigen dieselben Zahlen)

/** Rohwerte pro Match wie die Kopfzeile im Dashboard: (Beschriftung, Wert). */
fun headStats(m: MatchDetail): List<Pair<String, String>> {
    val r = m.rounds ?: 0
    val k = m.kills ?: 0
    return listOf(
        "K / D / A" to "${m.kills ?: "–"}/${m.deaths ?: "–"}/${m.assists ?: "–"}",
        "ADR" to fmt(if (r > 0 && m.damage != null) m.damage.toDouble() / r else null, 0),
        "HS %" to pct(if (k > 0 && m.hs != null) m.hs.toDouble() / k else null),
        "Rating" to fmt(m.rating),
        "KAST" to pct(if (r > 0 && m.kast_rounds != null) m.kast_rounds.toDouble() / r else null),
        "Opening" to "${m.entry_kills ?: "–"}:${m.entry_deaths ?: "–"}",
        "Runden" to "$r",
    )
}

/** Stand pro Seite, z. B. „7:5“, oder null ohne Runden dieser Seite. */
fun sideScore(m: MatchDetail, side: String): String? {
    val x = m.rounds_detail.filter { it.s == side }
    return if (x.isEmpty()) null else "${x.count { it.w }}:${x.count { !it.w }}"
}

/** Text zum Bild beim Teilen (für Apps, die nur Text nehmen). */
fun shareText(m: MatchDetail): String {
    val s = headStats(m).toMap()
    return "CS2: ${mapName(m.map)} ${m.rounds_won ?: "–"}:${m.rounds_lost ?: "–"} (${resultText(m.result)}) · " +
        "${s["K / D / A"]} · ADR ${s["ADR"]} · Rating ${s["Rating"]}"
}
