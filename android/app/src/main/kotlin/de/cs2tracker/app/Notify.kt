package de.cs2tracker.app

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import de.cs2tracker.app.data.Changes
import de.cs2tracker.app.data.Goal
import de.cs2tracker.app.data.MatchRow
import de.cs2tracker.app.data.Summary
import de.cs2tracker.app.ui.fmt
import de.cs2tracker.app.ui.mapName
import de.cs2tracker.app.ui.metricText
import de.cs2tracker.app.ui.pct
import de.cs2tracker.app.ui.resultText

/** Texte einer Benachrichtigung (ohne Android-Klassen, damit sie sich auf der JVM testen lassen). */
data class NoteText(val channel: String, val id: Int, val title: String, val text: String, val open: String?, val lines: List<String> = emptyList())

/** Ab so vielen neuen Matches auf einmal eine Sammel-Benachrichtigung statt einer pro Match. */
const val NOTIFY_MAX_SINGLE = 3

fun matchTitle(m: MatchRow): String =
    "${mapName(m.map)} · ${resultText(m.result)} ${m.rounds_won ?: "?"}:${m.rounds_lost ?: "?"}"

fun matchLine(m: MatchRow): String =
    "${m.kills ?: 0}/${m.deaths ?: 0}/${m.assists ?: 0} · ADR ${fmt(m.adr, 0)} · HS ${pct(m.hs)} · Rating ${fmt(m.rating)}"

/**
 * Bestes Highlight eines Matches als Zeile („Bestes Highlight: 4K (Runde 12)“). Highlights trägt nur summary.last,
 * die Zeilen in summary.matches nicht; für andere Matches also null.
 */
fun bestHighlight(m: MatchRow, s: Summary): String? =
    s.last?.takeIf { it.file == m.file }?.highlights?.maxByOrNull { it.score }
        ?.let { "Bestes Highlight: ${it.title} (Runde ${it.r + 1})" }

/** Alle Benachrichtigungen zu [c]; Werte so, wie der Server sie liefert. */
fun noteTexts(c: Changes, s: Summary): List<NoteText> {
    val out = mutableListOf<NoteText>()
    if (c.newMatches.size > NOTIFY_MAX_SINGLE) {
        out += NoteText(Notify.CH_MATCH, Notify.ID_MATCHES, "${c.newMatches.size} neue Matches ausgewertet",
            c.newMatches.take(NOTIFY_MAX_SINGLE).joinToString(" · ") { mapName(it.map) } + " …", "matches",
            c.newMatches.map { "${matchTitle(it)} · Rating ${fmt(it.rating)}" })
    } else {
        c.newMatches.forEach { m ->
            out += NoteText(Notify.CH_MATCH, ("m" + m.file).hashCode(), "Neues Match: " + matchTitle(m),
                matchLine(m) + (if (m.coach) " · Coach-Bericht da" else "") +
                    (bestHighlight(m, s)?.let { "\n" + it } ?: ""), "match:" + m.file)
        }
    }
    c.coachReady.forEach { m ->
        out += NoteText(Notify.CH_COACH, ("c" + m.file).hashCode(), "Coach-Bericht fertig", matchTitle(m), "match:" + m.file)
    }
    c.overview?.let { o ->
        out += NoteText(Notify.CH_COACH, Notify.ID_OVERVIEW, "Neues Gesamtbild vom Coach",
            (o.text ?: "").replace(Regex("[#*_`>]"), "").replace(Regex("\\s+"), " ").trim().take(300), "home")
    }
    c.goalsDone.forEach { g -> out += goalNote(g, s) }
    return out
}

private fun goalNote(g: Goal, s: Summary): NoteText {
    val m = s.metrics[g.metric]
    val f = m?.fmt ?: "num"
    val ok = g.status == "erreicht"
    return NoteText(Notify.CH_GOAL, Notify.ID_GOAL + g.id, (if (ok) "Ziel erreicht: " else "Ziel verfehlt: ") + (m?.label ?: g.metric),
        "Ziel ${if (m?.higher != false) "mind." else "höchstens"} ${metricText(f, g.target)} · " +
            "geschafft ${metricText(f, g.value)} in ${g.done} Matches", "home")
}

object Notify {
    const val CH_MATCH = "match"
    const val CH_COACH = "coach"
    const val CH_GOAL = "goal"
    const val CH_PAIR = "pair"
    const val ID_MATCHES = 1
    const val ID_OVERVIEW = 2
    const val ID_UNPAIRED = 3
    const val ID_TEST = 4
    const val ID_GOAL = 1000
    /** Extra im Intent an MainActivity (Benachrichtigung, Widget): „match:<Datei>“, „matches“ oder „home“. */
    const val EXTRA_OPEN = "open"

    /** Kanäle anlegen (einzeln abschaltbar in den Android-Einstellungen der App). */
    fun channels(ctx: Context) {
        if (Build.VERSION.SDK_INT < 26) return
        val nm = ctx.getSystemService(NotificationManager::class.java)
        listOf(
            Triple(CH_MATCH, "Neue Matches", "Ein Match ist am PC fertig ausgewertet"),
            Triple(CH_COACH, "Coach-Berichte", "KI-Coach hat einen Bericht oder ein neues Gesamtbild geschrieben"),
            Triple(CH_GOAL, "Ziele", "Ein Ziel ist erreicht oder verfehlt"),
            Triple(CH_PAIR, "Kopplung", "Der PC kennt dieses Handy nicht mehr"),
        ).forEach { (id, name, desc) ->
            nm.createNotificationChannel(NotificationChannel(id, name, NotificationManager.IMPORTANCE_DEFAULT).apply { description = desc })
        }
    }

    fun allowed(ctx: Context): Boolean =
        (Build.VERSION.SDK_INT < 33 ||
            ContextCompat.checkSelfPermission(ctx, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED) &&
            NotificationManagerCompat.from(ctx).areNotificationsEnabled()

    fun post(ctx: Context, notes: List<NoteText>) {
        if (notes.isEmpty() || !allowed(ctx)) return
        channels(ctx)
        val nm = NotificationManagerCompat.from(ctx)
        notes.forEach { n ->
            val b = NotificationCompat.Builder(ctx, n.channel)
                .setSmallIcon(R.drawable.ic_notify)
                .setColor(0xFFD4A72C.toInt())
                .setContentTitle(n.title)
                .setContentText(n.text.substringBefore('\n'))
                .setAutoCancel(true)
            if (n.lines.isNotEmpty()) {
                b.setStyle(NotificationCompat.InboxStyle().also { st -> n.lines.forEach { st.addLine(it) } })
            } else {
                b.setStyle(NotificationCompat.BigTextStyle().bigText(n.text))
            }
            n.open?.let { b.setContentIntent(openIntent(ctx, it, n.id)) }
            try {
                nm.notify(n.id, b.build())
            } catch (_: SecurityException) {
                // Berechtigung zwischen Prüfung und Senden entzogen
            }
        }
    }

    fun unpaired(ctx: Context) = post(ctx, listOf(NoteText(CH_PAIR, ID_UNPAIRED, "Neu koppeln",
        "Der PC kennt dieses Handy nicht mehr. Öffne die App und kopple neu.", "home")))

    fun test(ctx: Context) = post(ctx, listOf(NoteText(CH_MATCH, ID_TEST, "Test",
        "So sehen Benachrichtigungen des CS2-Trackers aus.", "home")))

    private fun openIntent(ctx: Context, open: String, id: Int): PendingIntent {
        val i = Intent(ctx, MainActivity::class.java)
            .putExtra(EXTRA_OPEN, open)
            .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP)
        return PendingIntent.getActivity(ctx, id, i, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
    }
}
