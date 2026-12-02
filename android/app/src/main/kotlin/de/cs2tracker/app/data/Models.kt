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

/** Erste Version des PC-Programms mit dieser Schnittstelle (für die Meldung „PC-Programm zu alt“). */
const val MIN_PC_VERSION = "1.1.0"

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
