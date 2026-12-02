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

// ---- Ingame

/** Geldbetrag wie igMoney() im Dashboard: $4.100 */
fun money(v: Int?): String {
    val n = v ?: 0
    val s = kotlin.math.abs(n).toString().reversed().chunked(3).joinToString(".").reversed()
    return (if (n < 0) "-$" else "$") + s
}

/** Rundenuhr m:ss, aufgerundet wie igClockTick(). */
fun clockText(left: Double): String {
    val l = kotlin.math.ceil(left.coerceAtLeast(0.0)).toInt()
    return String.format(Locale.ROOT, "%d:%02d", l / 60, l % 60)
}

/** Bombentimer: 0 = ohne Kit entschärfbar, 1 = nur mit Kit, 2 = zu spät (Grenzen vom Server). */
fun bombStage(left: Double, b: de.cs2tracker.app.data.GsiBomb): Int = when {
    left > b.nokit -> 0
    left > b.kit -> 1
    else -> 2
}

/** „3 min“, „2 h“ wie igIdle() im Dashboard. */
fun agoText(seconds: Double): String =
    if (seconds < 3600) "${maxOf(1, Math.round(seconds / 60).toInt())} min" else "${Math.round(seconds / 3600)} h"

private val ITEMS = mapOf(
    "flashbang" to "Flash", "smokegrenade" to "Smoke", "molotov" to "Molotov", "incgrenade" to "Brandgranate",
    "decoy" to "Decoy", "hegrenade" to "HE", "c4" to "C4", "taser" to "Zeus",
    "ak47" to "AK-47", "m4a1" to "M4A4", "m4a1_silencer" to "M4A1-S", "awp" to "AWP", "deagle" to "Desert Eagle",
    "glock" to "Glock-18", "hkp2000" to "P2000", "usp_silencer" to "USP-S", "p250" to "P250", "fiveseven" to "Five-SeveN",
    "tec9" to "Tec-9", "cz75a" to "CZ75-Auto", "elite" to "Dual Berettas", "revolver" to "R8", "galilar" to "Galil AR",
    "famas" to "FAMAS", "sg556" to "SG 553", "aug" to "AUG", "ssg08" to "SSG 08", "mac10" to "MAC-10", "mp9" to "MP9",
    "mp7" to "MP7", "mp5sd" to "MP5-SD", "ump45" to "UMP-45", "p90" to "P90", "bizon" to "PP-Bizon", "nova" to "Nova",
    "xm1014" to "XM1014", "mag7" to "MAG-7", "sawedoff" to "Sawed-Off", "m249" to "M249", "negev" to "Negev",
    "g3sg1" to "G3SG1", "scar20" to "SCAR-20",
)

/** Waffe oder Granate ohne „weapon_“ lesbar. */
fun itemName(w: String): String {
    val k = w.removePrefix("weapon_")
    return ITEMS[k] ?: k.replaceFirstChar { it.uppercaseChar() }
}

fun goalStatusText(s: String?): String = when (s) {
    "erreicht" -> "erreicht"
    "verfehlt" -> "verfehlt"
    else -> "läuft"
}
