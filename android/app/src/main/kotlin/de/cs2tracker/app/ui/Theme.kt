package de.cs2tracker.app.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

/** Farben wie :root im Dashboard (--bg, --panel, --t Gold, --ct Blau, --good/--meh/--bad). */
object C {
    val bg = Color(0xFF0E1013)
    val panel = Color(0xFF16191E)
    val panel2 = Color(0xFF1F232A)
    val line = Color(0xFF2B3038)
    val text = Color(0xFFECE9E1)
    val muted = Color(0xFF8F8C82)
    val accent = Color(0xFFE8B23A)
    val good = Color(0xFF4FBF74)
    val meh = Color(0xFFE0A53A)
    val bad = Color(0xFFE5534B)
    val t = Color(0xFFE8B23A)
    val ct = Color(0xFF6F9BE0)
}

fun resultColor(r: String?): Color = when (r) {
    "W" -> C.good
    "L" -> C.bad
    else -> C.muted
}

fun qualityColor(q: String?): Color = when (q) {
    "good" -> C.good
    "meh" -> C.meh
    "bad" -> C.bad
    else -> C.text
}

@Composable
fun TrackerTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = darkColorScheme(
            primary = C.accent,
            onPrimary = C.bg,
            secondary = C.ct,
            background = C.bg,
            onBackground = C.text,
            surface = C.panel,
            onSurface = C.text,
            surfaceVariant = C.panel2,
            onSurfaceVariant = C.muted,
            surfaceContainer = C.panel,
            surfaceContainerHigh = C.panel2,
            outline = C.line,
            error = C.bad,
        ),
        content = content,
    )
}
