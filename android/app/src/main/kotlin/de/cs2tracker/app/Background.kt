package de.cs2tracker.app

import android.content.Context
import androidx.glance.appwidget.updateAll
import de.cs2tracker.app.widget.TrackerWidget

/** Gespeicherte Zusammenfassung hat sich geändert (App, SyncWorker, Entkoppeln). */
object Background {
    /** Widget neu zeichnen (liest nur die gespeicherte Zusammenfassung, ruft selbst nichts ab). */
    suspend fun summaryChanged(ctx: Context) {
        runCatching { TrackerWidget().updateAll(ctx) }
    }
}
