package de.cs2tracker.app.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import de.cs2tracker.app.data.Goal
import de.cs2tracker.app.data.MatchRow
import de.cs2tracker.app.data.Metric
import de.cs2tracker.app.data.Summary
import kotlin.math.abs

@Composable
fun HomeScreen(s: Summary, padding: PaddingValues, onMatch: (String) -> Unit) {
    LazyColumn(
        contentPadding = PaddingValues(start = 12.dp, end = 12.dp, top = padding.calculateTopPadding() + 8.dp,
            bottom = padding.calculateBottomPadding() + 16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        if (s.last == null) {
            item { Card { Muted("Noch keine Matches ausgewertet. Der PC zeigt neue Demos automatisch an.") } }
            return@LazyColumn
        }
        item { LastMatchCard(s.last, onMatch) }
        if (s.form.size >= 2) item { FormCard(s.form, s.last.file, onMatch) }
        s.overview?.text?.let { item { OverviewCard(it, s.overview.created) } }
        if (s.goals.isNotEmpty()) item { GoalsCard(s.goals, s.metrics) }
        if (s.metrics.isNotEmpty()) item { MetricsCard(s.metrics, s.metrics_window) }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun LastMatchCard(m: MatchRow, onMatch: (String) -> Unit) {
    val res = resultColor(m.result)
    Card(Modifier.clickable { onMatch(m.file) }, edge = res) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Muted("Letztes Match · ${relDay(m.date)}")
            ModePill(m.mode)
        }
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
            Text(mapName(m.map), fontSize = 26.sp, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
            Text("${m.rounds_won ?: "–"}", color = res, fontSize = 30.sp, fontWeight = FontWeight.Bold)
            Text(" : ", color = C.muted, fontSize = 24.sp)
            Text("${m.rounds_lost ?: "–"}", fontSize = 30.sp, fontWeight = FontWeight.Bold)
        }
        Text(resultText(m.result), color = res, fontSize = 13.sp, modifier = Modifier.align(Alignment.End))
        val dR = if (m.rating != null && m.prev_rating != null) m.rating - m.prev_rating else null
        Row(Modifier.fillMaxWidth()) {
            Stat("K / D / A", "${m.kills ?: "–"}/${m.deaths ?: "–"}/${m.assists ?: "–"}", Modifier.weight(1.3f))
            Stat("ADR", fmt(m.adr, 0), Modifier.weight(1f))
            Stat("HS %", pct(m.hs), Modifier.weight(1f))
            Stat(
                "Rating", fmt(m.rating), Modifier.weight(1.2f),
                extra = dR?.takeIf { abs(it) >= 0.005 }?.let { (if (it > 0) "▲ " else "▼ ") + fmt(abs(it)) },
                extraColor = if ((dR ?: 0.0) > 0) C.good else C.bad,
            )
        }
        if (dR != null && abs(dR) >= 0.005) Muted("Rating gegenüber deinem Schnitt der ${m.prev_n} Matches davor")
        if (m.highlights.isNotEmpty()) {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                m.highlights.forEach { h -> Pill("${h.score} · ${h.title} · R${h.r + 1}", C.accent) }
            }
        }
        m.cs?.let { cs -> if (cs.new != null) CsLine(cs.old, cs.new, cs.change) }
        Text("Match öffnen ›", color = C.accent, fontSize = 13.sp, modifier = Modifier.align(Alignment.End))
    }
}

@Composable
fun CsLine(old: Int?, new: Int?, change: Int?) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Muted("CS Rating ")
        Text("${old ?: "–"} → ${new ?: "–"}", fontWeight = FontWeight.Bold, fontSize = 14.sp)
        if (change != null && change != 0) {
            Text(if (change > 0) "  +$change" else "  $change", color = if (change > 0) C.good else C.bad, fontSize = 14.sp)
        }
    }
}

/** Formkurve: Rating der letzten Matches, Punkte in der Farbe des Ergebnisses, Tippen öffnet das Match. */
@Composable
fun FormCard(form: List<MatchRow>, current: String, onMatch: (String) -> Unit) {
    Card(title = "Form · Rating der letzten ${form.size}", edge = C.ct) {
        val rs = form.mapNotNull { it.rating }
        val lo = minOf(1.0, rs.minOrNull() ?: 1.0) - 0.1
        val hi = maxOf(1.0, rs.maxOrNull() ?: 1.0) + 0.1
        Canvas(
            Modifier.fillMaxWidth().height(110.dp).pointerInput(form) {
                detectTapGestures { pos ->
                    val i = (pos.x / size.width * form.size).toInt().coerceIn(0, form.size - 1)
                    onMatch(form[i].file)
                }
            },
        ) {
            val xOf = { i: Int -> (i + 0.5f) / form.size * size.width }
            val yOf = { v: Double -> ((hi - v) / (hi - lo) * size.height).toFloat() }
            drawLine(C.muted.copy(alpha = 0.5f), Offset(0f, yOf(1.0)), Offset(size.width, yOf(1.0)), 2f,
                pathEffect = PathEffect.dashPathEffect(floatArrayOf(8f, 8f)))
            val path = Path()
            var started = false
            form.forEachIndexed { i, m ->
                val r = m.rating ?: return@forEachIndexed
                if (!started) path.moveTo(xOf(i), yOf(r)) else path.lineTo(xOf(i), yOf(r))
                started = true
            }
            drawPath(path, C.accent, style = Stroke(width = 4f))
            form.forEachIndexed { i, m ->
                val r = m.rating ?: return@forEachIndexed
                val big = m.file == current
                drawCircle(resultColor(m.result), radius = if (big) 11f else 8f, center = Offset(xOf(i), yOf(r)))
            }
        }
        Row(Modifier.fillMaxWidth()) {
            form.forEach { m ->
                Text(fmt(m.rating), color = resultColor(m.result), fontSize = 10.sp, modifier = Modifier.weight(1f),
                    maxLines = 1, overflow = TextOverflow.Clip)
            }
        }
        Muted("1.00 = Schnitt · Tippen öffnet das Match")
    }
}

@Composable
fun OverviewCard(text: String, created: String?) {
    var open by rememberSaveable { mutableStateOf(false) }
    Card(title = "Gesamtbild des Coaches", edge = C.ct) {
        Text(stripMarkdown(text), fontSize = 14.sp, maxLines = if (open) Int.MAX_VALUE else 6, overflow = TextOverflow.Ellipsis)
        Row(verticalAlignment = Alignment.CenterVertically) {
            created?.let { Muted("Stand ${relDay(it)}", Modifier.weight(1f)) } ?: Spacer(Modifier.weight(1f))
            TextButton(onClick = { open = !open }) { Text(if (open) "Weniger" else "Weiterlesen") }
        }
    }
}

@Composable
fun GoalsCard(goals: List<Goal>, metrics: Map<String, Metric>) {
    Card(title = "Ziele", edge = C.good) {
        goals.forEach { g ->
            val m = metrics[g.metric]
            val f = m?.fmt ?: "num"
            val col = when (g.status) { "erreicht" -> C.good; "verfehlt" -> C.bad; else -> if (g.on_track) C.good else C.meh }
            Column {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(m?.label ?: g.metric, fontWeight = FontWeight.Bold, fontSize = 14.sp, modifier = Modifier.weight(1f))
                    Pill(goalStatusText(g.status), col)
                }
                Muted("Ziel ${if (m?.higher != false) "mind." else "höchstens"} ${metricText(f, g.target)} · bisher " +
                    "${metricText(f, g.value)} · ${g.done}/${g.matches} Matches")
                ProgressBar(g.done.toFloat() / g.matches.coerceAtLeast(1), col)
            }
        }
    }
}

@Composable
fun ProgressBar(frac: Float, color: androidx.compose.ui.graphics.Color) {
    Canvas(Modifier.fillMaxWidth().height(6.dp).padding(top = 2.dp)) {
        drawRect(C.line)
        drawRect(color, size = size.copy(width = size.width * frac.coerceIn(0f, 1f)))
    }
}

@Composable
fun MetricsCard(metrics: Map<String, Metric>, window: Int) {
    Card(title = "Kennzahlen · letzte $window Matches") {
        metrics.values.chunked(2).forEach { row ->
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                row.forEach { m -> MetricTile(m, Modifier.weight(1f)) }
                if (row.size == 1) Spacer(Modifier.weight(1f))
            }
        }
        Muted("Farbe: grün = Richtwert erreicht, gelb = knapp darunter, rot = deutlich darunter. ▲▼ = Trend.")
    }
}

@Composable
fun MetricTile(m: Metric, modifier: Modifier) {
    val trend = when (m.trend) { "besser" -> " ▲"; "schlechter" -> " ▼"; "gleich" -> " ="; else -> "" }
    Box(modifier.padding(vertical = 4.dp)) {
        Column {
            Text(m.label, color = C.muted, fontSize = 11.sp, maxLines = 2, overflow = TextOverflow.Ellipsis)
            Row(verticalAlignment = Alignment.Bottom) {
                Text(metricText(m.fmt, m.value), color = qualityColor(m.quality), fontSize = 19.sp, fontWeight = FontWeight.Bold)
                Text(trend, color = when (m.trend) { "besser" -> C.good; "schlechter" -> C.bad; else -> C.muted }, fontSize = 13.sp)
                Spacer(Modifier.width(6.dp))
                Text("Ziel ${if (m.higher) "≥" else "≤"} ${metricText(m.fmt, m.ref)}", color = C.muted, fontSize = 10.sp)
            }
        }
    }
}

/** Einfaches Markdown des Coaches (**fett**, # Überschrift, - Liste) für reinen Text entschärfen. */
fun stripMarkdown(t: String): String =
    t.replace(Regex("\\*\\*(.+?)\\*\\*"), "$1")
        .replace(Regex("(?m)^#{1,6}\\s*"), "")
        .replace(Regex("(?m)^\\s*[-*]\\s+"), "• ")
