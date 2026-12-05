package de.cs2tracker.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import de.cs2tracker.app.data.Clip
import de.cs2tracker.app.data.Highlight
import de.cs2tracker.app.data.MatchDetail
import de.cs2tracker.app.data.ScoreLine
import de.cs2tracker.app.data.clipList
import de.cs2tracker.app.data.headStats
import de.cs2tracker.app.data.sideScore

@Composable
fun MatchScreen(
    m: MatchDetail?,
    error: String?,
    me: String?,        // eigene SteamID (Zeile im Scoreboard hervorheben)
    padding: PaddingValues,
    onRetry: () -> Unit,
    onWeb: (String) -> Unit,   // Hash für das Dashboard (m=…&r=…&t=…)
    onShare: (MatchDetail) -> Unit,
    onClip: (Clip) -> Unit,
) {
    if (m == null) {
        Box(Modifier.fillMaxSize().padding(padding), contentAlignment = Alignment.Center) {
            if (error != null) {
                Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text(error, color = C.bad, textAlign = TextAlign.Center, modifier = Modifier.padding(24.dp))
                    OutlinedButton(onClick = onRetry) { Text("Erneut versuchen") }
                }
            } else {
                CircularProgressIndicator()
            }
        }
        return
    }
    val enc = { s: String -> java.net.URLEncoder.encode(s, "UTF-8") }
    val hash = { r: Int?, t: Long? ->
        "m=" + enc(m.file) + (r?.let { "&r=$it" } ?: "") + (t?.let { "&t=$it" } ?: "")
    }
    LazyColumn(
        contentPadding = PaddingValues(start = 12.dp, end = 12.dp, top = padding.calculateTopPadding() + 8.dp,
            bottom = padding.calculateBottomPadding() + 16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        val clips = clipList(m)
        item {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                MatchHead(m)
                OutlinedButton(onClick = { onShare(m) }, modifier = Modifier.fillMaxWidth()) { Text("Als Bild teilen") }
            }
        }
        if (m.rounds_detail.isNotEmpty()) item { RoundsCard(m, onReplay = { r -> onWeb(hash(r, null)) }) }
        if (m.highlights.isNotEmpty()) item {
            val hlClips = clips.associateBy { it.key }
            HighlightsCard(m.highlights.sortedByDescending { it.score }, canReplay = m.replay != null,
                clipOf = { h -> hlClips["h${h.r}"] }, onClip = onClip) { h -> onWeb(hash(h.r, h.t0)) }
        }
        if (clips.isNotEmpty()) item { ClipsCard(clips, onClip) }
        if (m.scoreboard.isNotEmpty()) item { ScoreboardCard(m.scoreboard, me) }
        m.coach?.text?.let { item { CoachCard(it, m.coach.model) } }
        item {
            Button(onClick = { onWeb(hash(null, null)) }, modifier = Modifier.fillMaxWidth()) {
                Text("Im Dashboard öffnen (Replay, Spray, Granaten …)")
            }
        }
    }
}

@Composable
fun MatchHead(m: MatchDetail) {
    val res = resultColor(m.result)
    Card(edge = res) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Muted(relDay(m.date))
            ModePill(m.mode)
        }
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
            Text(mapName(m.map), fontSize = 26.sp, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
            Text("${m.rounds_won ?: "–"}", color = res, fontSize = 30.sp, fontWeight = FontWeight.Bold)
            Text(" : ", color = C.muted, fontSize = 24.sp)
            Text("${m.rounds_lost ?: "–"}", fontSize = 30.sp, fontWeight = FontWeight.Bold)
        }
        Row {
            sideScore(m, "T")?.let { Text("T $it", color = C.t, fontSize = 13.sp, modifier = Modifier.padding(end = 12.dp)) }
            sideScore(m, "CT")?.let { Text("CT $it", color = C.ct, fontSize = 13.sp) }
            Spacer(Modifier.weight(1f))
            Text(resultText(m.result), color = res, fontSize = 13.sp)
        }
        // Reine Anzeige der Rohwerte pro Match (gleiche Brüche wie die Kopfzeile im Dashboard, headStats())
        val st = headStats(m)
        Row(Modifier.fillMaxWidth()) {
            st.take(4).forEachIndexed { i, (l, v) -> Stat(l, v, Modifier.weight(if (i == 0) 1.3f else 1f)) }
        }
        Row(Modifier.fillMaxWidth()) {
            st.drop(4).forEachIndexed { i, (l, v) -> Stat(l, v, Modifier.weight(if (i == 0) 1.3f else if (i == 2) 2f else 1f)) }
        }
        m.cs?.let { cs -> if (cs.new != null) CsLine(cs.old, cs.new, cs.change) }
    }
}

/** Runden-Zeitstrahl: Kästchen pro Runde (grün/rot, Kante in Seitenfarbe), Tippen zeigt die Fakten. */
@Composable
fun RoundsCard(m: MatchDetail, onReplay: (Int) -> Unit) {
    var sel by rememberSaveable(m.file) { mutableIntStateOf(0) }
    val hlBy = m.highlights.groupBy { it.r }.mapValues { (_, v) -> v.maxBy { it.score } }
    Card(title = "Runden") {
        LazyRow(horizontalArrangement = Arrangement.spacedBy(3.dp)) {
            itemsIndexed(m.rounds_detail) { i, r ->
                val col = if (r.w) C.good else C.bad
                val sideCol = if (r.s == "T") C.t else C.ct
                Column(horizontalAlignment = Alignment.CenterHorizontally, modifier = Modifier.clickable { sel = i }) {
                    Box(
                        Modifier.size(width = 22.dp, height = 30.dp)
                            .background(col.copy(alpha = if (i == sel) 0.95f else 0.55f), RoundedCornerShape(2.dp))
                            .border(if (i == sel) 2.dp else 1.dp, if (i == sel) C.text else sideCol, RoundedCornerShape(2.dp)),
                        contentAlignment = Alignment.Center,
                    ) {
                        Text(if (r.k > 0) "${r.k}" else "", fontSize = 11.sp, fontWeight = FontWeight.Bold, color = C.bg)
                    }
                    Text("${i + 1}", fontSize = 9.sp, color = if (hlBy[i] != null) C.accent else C.muted)
                }
            }
        }
        val r = m.rounds_detail.getOrNull(sel) ?: return@Card
        val h = hlBy[sel]
        val facts = listOf(
            outcomeText(r.o, r.w),
            if (r.pl && r.o != "explode" && r.o != "defuse") "Bombe gelegt" else "",
            "${r.k} Kills", "${r.dmg} Schaden", if (r.d) "gestorben" else "überlebt",
            when (r.e) { 1 -> "Opening-Kill"; -1 -> "Opening-Tod"; else -> "" },
            if (r.c.isNotEmpty()) "Clutch ${r.c}" else "",
            h?.let { "Highlight: ${it.title} (${it.score} Pkt.)" } ?: "",
            buyText(r.b),
        ).filter { it.isNotEmpty() }
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Runde ${sel + 1}", fontWeight = FontWeight.Bold, color = if (r.w) C.good else C.bad)
            Text("  ${if (r.s == "T") "T" else "CT"}", color = if (r.s == "T") C.t else C.ct, fontSize = 13.sp)
        }
        Text(facts.joinToString(" · "), fontSize = 13.sp)
        if (m.replay != null) {
            OutlinedButton(onClick = { onReplay(sel) }) { Text("▶ Replay ab Runde ${sel + 1}") }
        }
    }
}

@Composable
fun HighlightsCard(hls: List<Highlight>, canReplay: Boolean, clipOf: (Highlight) -> Clip?, onClip: (Clip) -> Unit,
                   onPlay: (Highlight) -> Unit) {
    Card(title = "Highlights", edge = Color(0xFFFF5FA2)) {
        hls.forEach { h ->
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("${h.score}", color = C.accent, fontWeight = FontWeight.Bold, modifier = Modifier.width(36.dp))
                Column(Modifier.weight(1f)) {
                    Text(h.title, fontSize = 14.sp, maxLines = 2, overflow = TextOverflow.Ellipsis)
                    Muted("Runde ${h.r + 1}")
                }
                clipOf(h)?.let { c -> TextButton(onClick = { onClip(c) }) { Text("Clip") } }
                if (canReplay) OutlinedButton(onClick = { onPlay(h) }) { Text("▶") }
            }
        }
    }
}

/** Aufgenommene Clips (CS2 + OBS am PC), abgespielt in der App. */
@Composable
fun ClipsCard(clips: List<Clip>, onClip: (Clip) -> Unit) {
    Card(title = "Clips", edge = Color(0xFFFF5FA2)) {
        clips.forEach { c ->
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth().clickable { onClip(c) }) {
                Text("▶", color = C.accent, fontWeight = FontWeight.Bold, modifier = Modifier.width(28.dp))
                Text(c.label, fontSize = 14.sp, modifier = Modifier.weight(1f))
                Muted("abspielen")
            }
        }
    }
}

@Composable
fun ScoreboardCard(sb: List<ScoreLine>, me: String?) {
    Card(title = "Scoreboard") {
        listOf(true to "Dein Team", false to "Gegner").forEach { (mate, label) ->
            val rows = sb.filter { it.mate == mate }
            if (rows.isEmpty()) return@forEach
            Row {
                Text(label, color = if (mate) C.good else C.bad, fontSize = 12.sp, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
                listOf("K", "D", "A", "ADR", "Rat.").forEach {
                    Text(it, color = C.muted, fontSize = 11.sp, modifier = Modifier.width(if (it.length > 1) 42.dp else 26.dp), textAlign = TextAlign.End)
                }
            }
            rows.forEach { p ->
                Row {
                    Text(p.name, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f),
                        fontWeight = if (p.id != null && p.id == me) FontWeight.Bold else FontWeight.Normal)
                    listOf(p.k?.toString(), p.d?.toString(), p.a?.toString(), fmt(p.adr, 0), fmt(p.rating)).forEachIndexed { i, v ->
                        Text(v ?: "–", fontSize = 13.sp, modifier = Modifier.width(if (i >= 3) 42.dp else 26.dp), textAlign = TextAlign.End)
                    }
                }
            }
            Spacer(Modifier.height(4.dp))
        }
    }
}

@Composable
fun CoachCard(text: String, model: String?) {
    Card(title = "Coach", edge = C.ct) {
        Text(stripMarkdown(text), fontSize = 14.sp)
        model?.let { Muted("Modell: $it") }
    }
}
