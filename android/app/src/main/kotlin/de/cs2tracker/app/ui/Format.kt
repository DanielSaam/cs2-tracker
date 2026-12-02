package de.cs2tracker.app.ui

import java.time.LocalDate
import java.util.Locale

// Anzeige wie im Dashboard (fmt(), pct(), mapName(), relDay(), MODES). Nur Darstellung, keine Statistik.

fun mapName(m: String?): String =
    (m ?: "?").replace(Regex("^(de|cs|ar)_"), "").replaceFirstChar { it.uppercaseChar() }

fun fmt(v: Double?, d: Int = 2): String =
    if (v == null || v.isNaN()) "–" else String.format(Locale.ROOT, "%.${d}f", v)

fun pct(v: Double?): String = if (v == null || v.isNaN()) "–" else String.format(Locale.ROOT, "%.0f%%", v * 100)

/** Wert einer Kennzahl nach ihrem Format aus METRICS (pct/int/deg/num). */
fun metricText(fmtKind: String, v: Double?): String = when (fmtKind) {
    "pct" -> pct(v)
    "int" -> fmt(v, 0)
    "deg" -> if (v == null) "–" else fmt(v, 1) + "°"
    else -> fmt(v, 2)
}

fun resultText(r: String?): String = when (r) {
    "W" -> "Sieg"
    "L" -> "Niederlage"
    else -> "Unentschieden"
}

/** Spielmodus: Anzeigename und Farbe (MODES im Dashboard). */
val MODES: Map<String, Pair<String, Long>> = mapOf(
    "premier" to ("Premier" to 0xFFD4A72C),
    "competitive" to ("Competitive" to 0xFF4CAF50),
    "wingman" to ("Wingman" to 0xFF26A6D1),
    "faceit" to ("FACEIT" to 0xFFFF5500),
    "valve" to ("Valve-Matchmaking" to 0xFF8D93A1),
    "community" to ("Community-Server" to 0xFF9B7BD4),
)

/** „heute 21:30“, „gestern 21:30“, sonst „01.12.2026 21:30“. */
fun relDay(date: String?, today: LocalDate = LocalDate.now()): String {
    if (date.isNullOrEmpty() || date.length < 10) return "–"
    val d = runCatching { LocalDate.parse(date.substring(0, 10)) }.getOrNull() ?: return date
    val time = if (date.length >= 16) " " + date.substring(11, 16) else ""
    val day = when (d) {
        today -> "heute"
        today.minusDays(1) -> "gestern"
        else -> String.format(Locale.ROOT, "%02d.%02d.%d", d.dayOfMonth, d.monthValue, d.year)
    }
    return day + time
}

fun outcomeText(o: String?, won: Boolean): String = when (o) {
    "elim" -> if (won) "Gegner ausgeschaltet" else "dein Team ausgeschaltet"
    "explode" -> "Bombe explodiert"
    "defuse" -> "Bombe entschärft"
    "time" -> "Zeit abgelaufen"
    else -> ""
}

fun buyText(b: String?): String = when (b) {
    "pistol" -> "Pistolenrunde"
    "eco" -> "Eco"
    "half" -> "Halb-/Force-Buy"
    "full" -> "Voller Kauf"
    else -> ""
}

fun goalStatusText(s: String?): String = when (s) {
    "erreicht" -> "erreicht"
    "verfehlt" -> "verfehlt"
    else -> "läuft"
}
