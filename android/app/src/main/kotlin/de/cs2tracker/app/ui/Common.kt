package de.cs2tracker.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/** Karte im Stil des Dashboards: dunkles Feld, feiner Rand, farbige Kante oben. */
@Composable
fun Card(
    modifier: Modifier = Modifier,
    title: String? = null,
    edge: Color = C.accent,
    content: @Composable ColumnScope.() -> Unit,
) {
    Column(
        modifier
            .fillMaxWidth()
            .background(C.panel, RoundedCornerShape(4.dp))
            .border(1.dp, C.line, RoundedCornerShape(4.dp))
            .padding(top = 0.dp),
    ) {
        Box(Modifier.fillMaxWidth().padding(0.dp).background(edge).padding(top = 3.dp))
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            if (title != null) Heading(title)
            content()
        }
    }
}

@Composable
fun Heading(text: String) {
    Text(
        text.uppercase(),
        color = C.muted,
        fontSize = 12.sp,
        fontWeight = FontWeight.Bold,
        letterSpacing = 1.sp,
        fontFamily = FontFamily.SansSerif,
    )
}

/** Beschriftete Zahl (wie die Kacheln im Dashboard). */
@Composable
fun Stat(label: String, value: String, modifier: Modifier = Modifier, color: Color = C.text, extra: String? = null,
         extraColor: Color = C.muted, extraBelow: Boolean = false) {
    Column(modifier) {
        Text(label, color = C.muted, fontSize = 11.sp)
        Row {
            Text(value, color = color, fontSize = 20.sp, fontWeight = FontWeight.Bold, fontFamily = FontFamily.SansSerif)
            if (extra != null && !extraBelow) Text(" $extra", color = extraColor, fontSize = 12.sp, modifier = Modifier.padding(top = 6.dp))
        }
        // Unter der Zahl, wenn die Spalte schmal ist (drei Spalten im Reiter Ingame)
        if (extra != null && extraBelow) Text(extra, color = extraColor, fontSize = 11.sp)
    }
}

@Composable
fun Pill(text: String, color: Color) {
    Text(
        text,
        color = color,
        fontSize = 11.sp,
        fontWeight = FontWeight.Bold,
        modifier = Modifier
            .border(1.dp, color.copy(alpha = 0.6f), RoundedCornerShape(3.dp))
            .padding(horizontal = 6.dp, vertical = 1.dp),
    )
}

@Composable
fun ModePill(mode: String?) {
    val m = MODES[mode] ?: return
    Pill(m.first, Color(m.second))
}

@Composable
fun Muted(text: String, modifier: Modifier = Modifier) {
    Text(text, color = C.muted, fontSize = 13.sp, modifier = modifier)
}
