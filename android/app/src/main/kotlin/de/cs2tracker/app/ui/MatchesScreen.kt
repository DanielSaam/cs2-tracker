package de.cs2tracker.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import de.cs2tracker.app.data.MatchRow
import de.cs2tracker.app.data.Summary

@Composable
fun MatchesScreen(s: Summary, padding: PaddingValues, onMatch: (String) -> Unit) {
    var mapFilter by rememberSaveable { mutableStateOf<String?>(null) }
    val maps = s.matches.mapNotNull { it.map }.groupingBy { it }.eachCount().entries.sortedByDescending { it.value }.map { it.key }
    val list = s.matches.filter { mapFilter == null || it.map == mapFilter }
    LazyColumn(
        contentPadding = PaddingValues(start = 12.dp, end = 12.dp, top = padding.calculateTopPadding() + 4.dp,
            bottom = padding.calculateBottomPadding() + 16.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        if (maps.size > 1) item {
            LazyRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                item { FilterChip(mapFilter == null, { mapFilter = null }, { Text("Alle (${s.matches.size})") }) }
                items(maps) { m -> FilterChip(mapFilter == m, { mapFilter = if (mapFilter == m) null else m }, { Text(mapName(m)) }) }
            }
        }
        if (list.isEmpty()) item { Muted("Keine Matches.") }
        items(list, key = { it.file }) { m -> MatchRowItem(m) { onMatch(m.file) } }
    }
}

@Composable
fun MatchRowItem(m: MatchRow, onClick: () -> Unit) {
    val res = resultColor(m.result)
    Row(
        Modifier.fillMaxWidth()
            .background(C.panel, RoundedCornerShape(4.dp))
            .border(1.dp, C.line, RoundedCornerShape(4.dp))
            .clickable(onClick = onClick)
            .padding(12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(mapName(m.map), fontWeight = FontWeight.Bold, fontSize = 16.sp)
                ModePill(m.mode)
            }
            Muted(relDay(m.date))
            Text("${m.kills ?: "–"}/${m.deaths ?: "–"}/${m.assists ?: "–"} · ADR ${fmt(m.adr, 0)} · HS ${pct(m.hs)}", fontSize = 13.sp)
        }
        Column(horizontalAlignment = Alignment.End) {
            Row {
                Text("${m.rounds_won ?: "–"}", color = res, fontSize = 20.sp, fontWeight = FontWeight.Bold)
                Text(":", color = C.muted, fontSize = 20.sp)
                Text("${m.rounds_lost ?: "–"}", fontSize = 20.sp, fontWeight = FontWeight.Bold)
            }
            Text("Rating ${fmt(m.rating)}", fontSize = 13.sp, color = if ((m.rating ?: 1.0) >= 1.0) C.good else C.bad)
            val icons = listOfNotNull(if (m.coach) "Coach" else null, if (m.clips > 0) "${m.clips} Clip" + (if (m.clips > 1) "s" else "") else null)
            if (icons.isNotEmpty()) Muted(icons.joinToString(" · "))
        }
    }
}
