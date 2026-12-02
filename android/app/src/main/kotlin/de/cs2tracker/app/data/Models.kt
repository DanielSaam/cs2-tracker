package de.cs2tracker.app.data

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement

/**
 * Antworten des Live-Servers (Schnittstelle /api/v1, siehe docs/android.md).
 * Alle Felder optional: Matches ohne Demo behalten alte Daten, neue Felder kommen ohne neue API-Version dazu.
 * Die App rechnet nichts nach, sie zeigt die Werte des Servers an.
 */
val ApiJson = Json {
    ignoreUnknownKeys = true
    explicitNulls = false
    coerceInputValues = true
}

/** Höchste Schnittstellen-Version, die diese App versteht (API_VERSION in cs2tracker.py). */
const val API_VERSION = 1

/**
 * Version des PC-Programms, die alles liefert, was die App zeigt (für die Meldung „PC-Programm zu alt“).
 * 1.1.0: erste mit /api/v1; 1.2.0: Rundenuhr, Bombentimer und Kauf-Tipp in /api/gsi (Reiter Ingame).
 */
const val MIN_PC_VERSION = "1.2.0"

/** true, wenn Version [v] („1.1.0“) älter ist als [min]. Unlesbare Versionen gelten als nicht älter. */
fun versionOlder(v: String?, min: String): Boolean {
    fun parts(x: String): List<Int>? {
        val p = x.trim().removePrefix("v").split('.').map { it.takeWhile(Char::isDigit).toIntOrNull() }
        return if (p.any { it == null }) null else p.filterNotNull()
    }
    val a = v?.let { parts(it) } ?: return false
    val b = parts(min) ?: return false
    for (i in 0 until maxOf(a.size, b.size)) {
        val x = a.getOrElse(i) { 0 }
        val y = b.getOrElse(i) { 0 }
        if (x != y) return x < y
    }
    return false
}

@Serializable
data class Status(
    val app: String? = null,
    val app_version: String? = null,
    val api: Int? = null,
    val version: Int? = null,
    val busy: String? = null,
    val msg: String? = null,
)

@Serializable
data class PairResult(val ok: Boolean = false, val token: String? = null, val api: Int? = null, val msg: String? = null)

@Serializable
data class CsRating(val type: Int? = null, val old: Int? = null, val new: Int? = null, val change: Int? = null, val wins: Int? = null)

@Serializable
data class Highlight(
    val r: Int = 0,
    val score: Int = 0,
    val title: String = "",
    val kills: Int? = null,
    val hs: Int? = null,
    val t0: Long? = null,
)

@Serializable
data class MatchRow(
    val file: String = "",
    val date: String? = null,
    val map: String? = null,
    val mode: String? = null,
    val result: String? = null,
    val rounds_won: Int? = null,
    val rounds_lost: Int? = null,
    val kills: Int? = null,
    val deaths: Int? = null,
    val assists: Int? = null,
    val adr: Double? = null,
    val hs: Double? = null,
    val rating: Double? = null,
    val cs: CsRating? = null,
    val coach: Boolean = false,
    val replay: Boolean = false,
    val clips: Int = 0,
    // nur beim letzten Match
    val prev_rating: Double? = null,
    val prev_n: Int? = null,
    val highlights: List<Highlight> = emptyList(),
)

@Serializable
data class Metric(
    val label: String = "",
    val fmt: String = "num",
    val higher: Boolean = true,
    val ref: Double? = null,
    val min: Int? = null,
    val unit: String? = null,
    val value: Double? = null,
    val n: Int? = null,
    val conf: Double? = null,
    val score: Double? = null,
    val quality: String? = null,
    val trend: String? = null,
)

@Serializable
data class Goal(
    val id: Int = 0,
    val metric: String = "",
    val target: Double? = null,
    val matches: Int = 0,
    val start: String? = null,
    val source: String? = null,
    val done: Int = 0,
    val value: Double? = null,
    val n: Int? = null,
    val status: String? = null,
    val on_track: Boolean = false,
)

@Serializable
data class Overview(val text: String? = null, val created: String? = null, val model: String? = null, val matches: Int? = null)

@Serializable
data class Summary(
    val api: Int? = null,
    val app_version: String? = null,
    val generated: String? = null,
    val live_version: Int? = null,
    val player: String? = null,
    val steamid: String? = null,
    val total: Int = 0,
    val last: MatchRow? = null,
    val form: List<MatchRow> = emptyList(),
    val metrics: Map<String, Metric> = emptyMap(),
    val metrics_window: Int = 0,
    val goals: List<Goal> = emptyList(),
    val overview: Overview? = null,
    val matches: List<MatchRow> = emptyList(),
)

@Serializable
data class ScoreLine(
    val id: String? = null,
    val name: String = "",
    val mate: Boolean = false,
    val k: Int? = null,
    val d: Int? = null,
    val a: Int? = null,
    val hs: Int? = null,
    val adr: Double? = null,
    val rating: Double? = null,
)

/** Eine Runde aus rounds_detail (Kurznamen wie im Dashboard). */
@Serializable
data class RoundInfo(
    val w: Boolean = false,       // gewonnen
    val s: String? = null,        // Seite "T"/"CT"
    val k: Int = 0,               // Kills
    val d: Boolean = false,       // gestorben
    val dmg: Int = 0,
    val e: Int = 0,               // 1 Opening-Kill, -1 Opening-Tod
    val c: String = "",           // Clutch, z. B. "1v2"
    val o: String? = null,        // Ausgang: elim/explode/defuse/time
    val pl: Boolean = false,      // Bombe gelegt
    val b: String? = null,        // Kauf: pistol/eco/half/full
)

@Serializable
data class CoachReport(val text: String? = null, val model: String? = null, val created: String? = null)

/** Ein Match vollständig (/api/v1/match). Nur die Felder, die die App nativ zeigt; der Rest läuft über die WebView. */
@Serializable
data class MatchDetail(
    val file: String = "",
    val date: String? = null,
    val date_src: String? = null,
    val map: String? = null,
    val mode: String? = null,
    val server: String? = null,
    val result: String? = null,
    val rounds: Int? = null,
    val rounds_won: Int? = null,
    val rounds_lost: Int? = null,
    val kills: Int? = null,
    val deaths: Int? = null,
    val assists: Int? = null,
    val hs: Int? = null,
    val damage: Int? = null,
    val kast_rounds: Int? = null,
    val entry_kills: Int? = null,
    val entry_deaths: Int? = null,
    val rating: Double? = null,
    val cs: CsRating? = null,
    val scoreboard: List<ScoreLine> = emptyList(),
    val rounds_detail: List<RoundInfo> = emptyList(),
    val highlights: List<Highlight> = emptyList(),
    val coach: CoachReport? = null,
    val replay: String? = null,
    val clips: Map<String, JsonElement>? = null,
)

// ---- Ingame (GSI): GET /api/gsi und SSE-Ereignis „gsi“, Aufbau wie GameState._snapshot() (docs/gsi.md)

@Serializable
data class GsiWeapon(
    val name: String = "",
    val type: String = "",
    val clip: Int? = null,
    val clip_max: Int? = null,
    val reserve: Int? = null,
    val active: Boolean = false,
)

@Serializable
data class GsiStats(val k: Int = 0, val a: Int = 0, val d: Int = 0, val mvps: Int = 0, val score: Int = 0)

@Serializable
data class GsiMe(
    val name: String = "",
    val team: String = "",
    val health: Int = 0,
    val armor: Int = 0,
    val helmet: Boolean = false,
    val kit: Boolean = false,
    val money: Int = 0,
    val equip: Int = 0,
    val rk: Int = 0,
    val rhs: Int = 0,
    val rdmg: Int = 0,
    val weapons: List<GsiWeapon> = emptyList(),
    val stats: GsiStats? = null,
)

@Serializable
data class GsiMap(
    val name: String = "",
    val mode: String = "",
    val phase: String = "",      // warmup/live/intermission/gameover
    val round: Int = 0,
    val ct: Int = 0,
    val t: Int = 0,
    val wins: List<String> = emptyList(),
)

@Serializable
data class GsiRound(
    val n: Int = 0,
    val phase: String = "",      // freezetime/live/over
    val bomb: String = "",       // planted/defused/exploded
    val win: String = "",
)

/** Restzeit beim Paket; die App zählt mit eigener Uhr weiter (wie das Dashboard). */
@Serializable
data class GsiClock(val left: Double? = null, val phase: String = "")

@Serializable
data class GsiBomb(val left: Double? = null, val timer: Double = 40.0, val kit: Double = 5.0, val nokit: Double = 10.0)

@Serializable
data class BuyTip(val k: String = "", val h: String = "", val t: String = "")

@Serializable
data class EnemyEcon(
    val round: Int? = null,
    val level: String = "",     // pistol/eco/eco_force/force/full/unknown
    val money: Int? = null,
    val why: List<String> = emptyList(),
    val loss: Int? = null,
    val loss_gsi: Int? = null,
)

@Serializable
data class GsiNades(val rounds: Int = 0, val left: Int = 0, val with: Int = 0, val now: Map<String, Int>? = null)

@Serializable
data class HereStats(val n: Int = 0, val won: Int? = null, val rating: Double? = null, val adr: Double? = null)

@Serializable
data class HereTip(val label: String = "", val value: String? = null, val ref: String? = null, val map: Boolean = false, val text: String = "")

@Serializable
data class HereGoal(
    val metric: String = "",
    val label: String = "",
    val target: Double? = null,
    val target_fmt: String? = null,
    val higher: Boolean = true,
    val done: Int = 0,
    val matches: Int = 0,
    val value_fmt: String? = null,
)

/** Hinweise für die Map aus der Datenbank (gsi_tips()). */
@Serializable
data class GsiHere(
    val map: HereStats? = null,
    val all: HereStats? = null,
    val anti_eco: List<Int>? = null,
    val anti_eco_weak: Boolean = false,
    val goals: List<HereGoal> = emptyList(),
    val tips: List<HereTip> = emptyList(),
    val error: String? = null,
)

@Serializable
data class GsiState(
    val match: Int = 0,
    val map: GsiMap? = null,
    val round: GsiRound? = null,
    val me: GsiMe? = null,
    val spec: String = "",
    val rounds: List<List<Int>> = emptyList(),   // [Runde, Schaden, Kills, HS]
    val adr: Double? = null,
    val adr_n: Int = 0,
    val hs: Double? = null,
    val rating: Double? = null,
    val rating_n: Int = 0,
    val rating_full: Boolean = false,
    val nades: GsiNades? = null,
    val enemy: EnemyEcon? = null,
    val clock: GsiClock? = null,
    val bomb_timer: GsiBomb? = null,
    val buy: BuyTip? = null,
    val here: GsiHere? = null,
)

/** GET /api/gsi bzw. SSE „gsi“: Stand und Alter in Sekunden (null = noch nie ein Paket). */
@Serializable
data class GsiEnvelope(val state: GsiState? = null, val age: Double? = null, val stale_s: Double? = null)

/** SSE „data“: neue Auswertung am PC. */
@Serializable
data class DataEvent(val version: Int? = null)
