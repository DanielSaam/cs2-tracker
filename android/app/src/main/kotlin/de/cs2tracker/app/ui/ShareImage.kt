package de.cs2tracker.app.ui

import android.content.ClipData
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Typeface
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.toArgb
import androidx.core.content.FileProvider
import de.cs2tracker.app.data.MatchDetail
import de.cs2tracker.app.data.headStats
import de.cs2tracker.app.data.shareText
import de.cs2tracker.app.data.sideScore
import java.io.File

/**
 * Match als Bild teilen (Messenger, Discord …): Kopf wie in der App, Runden-Zeitstrahl und die besten Highlights.
 * Gezeichnet mit android.graphics (kein Bildschirmfoto), Format 4:5 wie bei Fotos üblich.
 */
object ShareImage {
    const val W = 1080
    const val H = 1350
    private const val PAD = 72f

    fun render(m: MatchDetail, player: String?): Bitmap {
        val bmp = Bitmap.createBitmap(W, H, Bitmap.Config.ARGB_8888)
        val c = Canvas(bmp)
        c.drawColor(C.bg.toArgb())
        val res = resultColor(m.result)
        val bold = Typeface.create(Typeface.SANS_SERIF, Typeface.BOLD)
        val norm = Typeface.create(Typeface.SANS_SERIF, Typeface.NORMAL)
        fun paint(col: Color, size: Float, face: Typeface = norm, align: Paint.Align = Paint.Align.LEFT) =
            Paint(Paint.ANTI_ALIAS_FLAG).apply { color = col.toArgb(); textSize = size; typeface = face; textAlign = align }
        val fill = Paint(Paint.ANTI_ALIAS_FLAG)
        fun rect(l: Float, t: Float, r: Float, b: Float, col: Color, rad: Float = 8f) {
            fill.color = col.toArgb()
            c.drawRoundRect(RectF(l, t, r, b), rad, rad, fill)
        }

        // Karte mit Kante in der Farbe des Ergebnisses (wie Card() in der App)
        rect(36f, 36f, W - 36f, H - 36f, C.panel, 16f)
        rect(36f, 36f, W - 36f, 48f, res, 6f)

        var y = 130f
        c.drawText("CS2-TRACKER", PAD, y, paint(C.accent, 34f, bold).apply { letterSpacing = 0.15f })
        val mode = MODES[m.mode]
        val head = listOfNotNull(relDay(m.date), mode?.first).joinToString(" · ")
        c.drawText(head, W - PAD, y, paint(C.muted, 34f, align = Paint.Align.RIGHT))

        // Map und Ergebnis
        y += 150f
        val pMap = paint(C.text, 120f, bold)
        c.drawText(ellipsize(mapName(m.map), pMap, W - 2 * PAD - 440f), PAD, y, pMap)   // rechts steht der Stand
        val lost = "${m.rounds_lost ?: "–"}"
        val pLost = paint(C.text, 120f, bold, Paint.Align.RIGHT)
        c.drawText(lost, W - PAD, y, pLost)
        val xColon = W - PAD - pLost.measureText(lost) - 16f
        val pColon = paint(C.muted, 90f, align = Paint.Align.RIGHT)
        c.drawText(":", xColon, y - 10f, pColon)
        c.drawText("${m.rounds_won ?: "–"}", xColon - pColon.measureText(":") - 16f, y, paint(res, 120f, bold, Paint.Align.RIGHT))

        y += 70f
        var x = PAD
        sideScore(m, "T")?.let {
            val p = paint(C.t, 40f)
            c.drawText("T $it", x, y, p)
            x += p.measureText("T $it") + 40f
        }
        sideScore(m, "CT")?.let { c.drawText("CT $it", x, y, paint(C.ct, 40f)) }
        c.drawText(resultText(m.result), W - PAD, y, paint(res, 40f, bold, Paint.Align.RIGHT))

        // Kennzahlen in zwei Reihen (dieselben Werte wie der Kopf in der App)
        val st = headStats(m)
        val colW = (W - 2 * PAD) / 4
        listOf(st.take(4), st.drop(4)).forEach { row ->
            y += 120f
            row.forEachIndexed { i, (label, value) ->
                val cx = PAD + i * colW
                c.drawText(label, cx, y - 64f, paint(C.muted, 32f))
                c.drawText(value, cx, y, paint(C.text, 64f, bold))
            }
        }
        m.cs?.takeIf { it.new != null }?.let { cs ->
            val cx = PAD + 3 * colW
            c.drawText("CS Rating", cx, y - 64f, paint(C.muted, 32f))
            val ch = cs.change ?: 0
            c.drawText("${cs.new}", cx, y, paint(C.text, 64f, bold))
            if (ch != 0) c.drawText(if (ch > 0) "+$ch" else "$ch", cx, y + 44f, paint(if (ch > 0) C.good else C.bad, 36f, bold))
        }

        // Runden-Zeitstrahl: Kästchen pro Runde (grün/rot, Unterkante in Seitenfarbe, Zahl = eigene Kills)
        val rd = m.rounds_detail
        if (rd.isNotEmpty()) {
            y += 110f
            c.drawText("RUNDEN", PAD, y, paint(C.muted, 30f, bold).apply { letterSpacing = 0.1f })
            y += 24f
            val perRow = 16
            val gap = 8f
            val bw = ((W - 2 * PAD) - (perRow - 1) * gap) / perRow
            val bh = 64f
            rd.forEachIndexed { i, r ->
                val bx = PAD + (i % perRow) * (bw + gap)
                val by = y + (i / perRow) * (bh + gap)
                rect(bx, by, bx + bw, by + bh, (if (r.w) C.good else C.bad).copy(alpha = 0.75f), 4f)
                rect(bx, by + bh - 8f, bx + bw, by + bh, if (r.s == "T") C.t else C.ct, 2f)
                if (r.k > 0) c.drawText("${r.k}", bx + bw / 2, by + 42f, paint(C.bg, 32f, bold, Paint.Align.CENTER))
            }
            y += ((rd.size + perRow - 1) / perRow) * (bh + gap)
        }

        // Die besten Highlights
        val hls = m.highlights.sortedByDescending { it.score }.take(3)
        if (hls.isNotEmpty()) {
            y += 70f
            c.drawText("HIGHLIGHTS", PAD, y, paint(C.muted, 30f, bold).apply { letterSpacing = 0.1f })
            val pTitle = paint(C.text, 40f)
            hls.forEach { h ->
                y += 62f
                if (y > H - 140f) return@forEach
                c.drawText("${h.score}", PAD, y, paint(C.accent, 40f, bold))
                val title = ellipsize("${h.title} · Runde ${h.r + 1}", pTitle, W - 2 * PAD - 100f)
                c.drawText(title, PAD + 100f, y, pTitle)
            }
        }

        // Fuß: Spielername
        player?.takeIf { it.isNotBlank() }?.let {
            c.drawText(ellipsize(it, paint(C.muted, 34f), W - 2 * PAD), PAD, H - 80f, paint(C.muted, 34f))
        }
        return bmp
    }

    private fun ellipsize(s: String, p: Paint, max: Float): String {
        if (p.measureText(s) <= max) return s
        var t = s
        while (t.isNotEmpty() && p.measureText("$t…") > max) t = t.dropLast(1)
        return "$t…"
    }

    /** Bild im Cache ablegen und das Teilen-Menü öffnen. Freigabe nur für diese eine Datei (FileProvider). */
    fun share(context: Context, m: MatchDetail, player: String?) {
        val dir = File(context.cacheDir, "share").apply { mkdirs() }
        val f = File(dir, "match.png")
        val bmp = render(m, player)
        f.outputStream().use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
        bmp.recycle()
        val uri = FileProvider.getUriForFile(context, context.packageName + ".share", f)
        val send = Intent(Intent.ACTION_SEND).apply {
            type = "image/png"
            putExtra(Intent.EXTRA_STREAM, uri)
            putExtra(Intent.EXTRA_TEXT, shareText(m))
            clipData = ClipData.newRawUri(null, uri)      // Vorschau im Teilen-Menü
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        context.startActivity(Intent.createChooser(send, "Match teilen"))
    }
}
