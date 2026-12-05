package de.cs2tracker.app.widget

import android.content.Context
import android.content.Intent
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.DpSize
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.glance.GlanceId
import androidx.glance.GlanceModifier
import androidx.glance.LocalSize
import androidx.glance.action.clickable
import androidx.glance.appwidget.GlanceAppWidget
import androidx.glance.appwidget.GlanceAppWidgetReceiver
import androidx.glance.appwidget.SizeMode
import androidx.glance.appwidget.action.actionStartActivity
import androidx.glance.appwidget.cornerRadius
import androidx.glance.appwidget.provideContent
import androidx.glance.background
import androidx.glance.color.ColorProvider
import androidx.glance.layout.Alignment
import androidx.glance.layout.Box
import androidx.glance.layout.Column
import androidx.glance.layout.Row
import androidx.glance.layout.Spacer
import androidx.glance.layout.fillMaxSize
import androidx.glance.layout.fillMaxWidth
import androidx.glance.layout.height
import androidx.glance.layout.padding
import androidx.glance.layout.size
import androidx.glance.layout.width
import androidx.glance.text.FontWeight
import androidx.glance.text.Text
import androidx.glance.text.TextStyle
import de.cs2tracker.app.Notify
import de.cs2tracker.app.MainActivity
import de.cs2tracker.app.data.MatchRow
import de.cs2tracker.app.data.Store
import de.cs2tracker.app.data.Summary
import de.cs2tracker.app.ui.C
import de.cs2tracker.app.ui.fmt
import de.cs2tracker.app.ui.mapName
import de.cs2tracker.app.ui.pct
import de.cs2tracker.app.ui.relDay
import de.cs2tracker.app.ui.resultColor
import de.cs2tracker.app.ui.resultText

class TrackerWidgetReceiver : GlanceAppWidgetReceiver() {
    override val glanceAppWidget: GlanceAppWidget = TrackerWidget()
}

/**
 * Widget „Letztes Match“: Map, Stand, K/D/A, ADR, Rating und die Form der letzten 10 (Farbe = Ergebnis).
 * Daten aus der gespeicherten Zusammenfassung (Store), kein eigener Netzabruf. Tippen öffnet das Match.
 * Je nach Größe weniger Inhalt (2×1: nur Map und Stand).
 */
class TrackerWidget : GlanceAppWidget() {
    companion object {
        private val SMALL = DpSize(110.dp, 40.dp)
        private val MEDIUM = DpSize(180.dp, 80.dp)
        private val LARGE = DpSize(250.dp, 110.dp)
    }

    override val sizeMode = SizeMode.Responsive(setOf(SMALL, MEDIUM, LARGE))

    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val store = Store(context)
        val s = if (store.paired) store.loadSummary() else null
        val paired = store.paired
        provideContent { Content(context, s, paired) }
    }

    @Composable
    private fun Content(ctx: Context, s: Summary?, paired: Boolean) {
        val m = s?.last
        val intent = Intent(ctx, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP
            putExtra(Notify.EXTRA_OPEN, if (m != null) "match:" + m.file else "home")
        }
        val size = LocalSize.current
        Column(
            GlanceModifier.fillMaxSize().background(C.panel).cornerRadius(14.dp).padding(horizontal = 12.dp, vertical = 8.dp)
                .clickable(actionStartActivity(intent)),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            if (s == null || m == null) {
                Label("CS2-TRACKER", C.accent, 11.sp, bold = true)
                Label(if (paired) "Noch keine Matches ausgewertet." else "In der App mit dem PC koppeln.", C.muted, 12.sp)
                return@Column
            }
            Head(m)
            if (size.height >= MEDIUM.height) {
                Label(resultText(m.result) + " · " + relDay(m.date), resultColor(m.result), 11.sp)
                Spacer(GlanceModifier.height(4.dp))
                Label("${m.kills ?: "–"}/${m.deaths ?: "–"}/${m.assists ?: "–"} · ADR ${fmt(m.adr, 0)} · " +
                    "HS ${pct(m.hs)} · Rating ${fmt(m.rating)}", C.text, 12.sp)
            }
            if (size.height >= LARGE.height && s.form.size >= 2) {
                Spacer(GlanceModifier.height(8.dp))
                FormStrip(s.form, size.width.value)
                Spacer(GlanceModifier.height(4.dp))
                Label("Form · Stand ${relDay(s.generated)}", C.muted, 10.sp)
            }
        }
    }

    @Composable
    private fun Head(m: MatchRow) {
        Row(GlanceModifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text(
                mapName(m.map), maxLines = 1, modifier = GlanceModifier.defaultWeight(),
                style = TextStyle(color = cp(C.text), fontSize = 18.sp, fontWeight = FontWeight.Bold),
            )
            Label("${m.rounds_won ?: "–"}", resultColor(m.result), 20.sp, bold = true)
            Label(" : ", C.muted, 16.sp)
            Label("${m.rounds_lost ?: "–"}", C.text, 20.sp, bold = true)
        }
    }

    /** Kästchen pro Match (älteste links), Farbe = Ergebnis wie die Formleiste im Dashboard. */
    @Composable
    private fun FormStrip(form: List<MatchRow>, widthDp: Float) {
        val n = form.size
        val w = ((widthDp - 24 - (n - 1) * 3) / n).coerceIn(6f, 18f)
        Row {
            form.forEachIndexed { i, f ->
                if (i > 0) Spacer(GlanceModifier.width(3.dp))
                Box(GlanceModifier.size(w.dp, 12.dp).background(resultColor(f.result)).cornerRadius(2.dp)) {}
            }
        }
    }

    @Composable
    private fun Label(text: String, color: Color, size: TextUnit, bold: Boolean = false) {
        Text(text, maxLines = 1, style = TextStyle(color = cp(color), fontSize = size,
            fontWeight = if (bold) FontWeight.Bold else FontWeight.Normal))
    }

    private fun cp(c: Color) = ColorProvider(day = c, night = c)
}
