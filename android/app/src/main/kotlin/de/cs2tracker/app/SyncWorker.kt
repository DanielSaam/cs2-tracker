package de.cs2tracker.app

import android.content.Context
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.NetworkType
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import de.cs2tracker.app.data.API_VERSION
import de.cs2tracker.app.data.Api
import de.cs2tracker.app.data.ApiException
import de.cs2tracker.app.data.Store
import de.cs2tracker.app.data.changes
import java.util.concurrent.TimeUnit

/** Abstand der Hintergrundabfrage (WorkManager erlaubt mindestens 15 min, im Energiesparmodus wird es später). */
const val SYNC_MINUTES = 30L

/**
 * Hintergrundabfrage: Zusammenfassung holen (mit ETag, unverändert = 304), speichern, Widget auffrischen und,
 * falls eingeschaltet, Änderungen melden. Läuft, solange das Handy gekoppelt ist (das Widget braucht den Stand auch
 * ohne Benachrichtigungen). Ist der PC aus oder nicht erreichbar, endet sie still: Das ist der Normalfall, kein Fehler.
 */
class SyncWorker(ctx: Context, params: WorkerParameters) : CoroutineWorker(ctx, params) {
    override suspend fun doWork(): Result {
        val store = Store(applicationContext)
        val base = store.base
        if (!store.paired || base == null) return Result.success()
        try {
            val f = Api(base, store.token).summaryIfChanged(store.etag) ?: return Result.success()
            if ((f.summary.api ?: 0) > API_VERSION) return Result.success()
            val c = synchronized(Store.LOCK) {
                val old = store.loadSummary()
                store.saveSummary(f.raw, f.etag)
                changes(old, f.summary)
            }
            Background.summaryChanged(applicationContext)
            if (store.notify) Notify.post(applicationContext, noteTexts(c, f.summary))
        } catch (e: ApiException) {
            if (e.unpaired && store.notify && !store.unpairNotified) {
                store.unpairNotified = true
                Notify.unpaired(applicationContext)
            }
        } catch (_: Exception) {
            // unlesbare Antwort: beim nächsten Mal wieder
        }
        return Result.success()
    }

    companion object {
        private const val NAME = "zusammenfassung"
        /** Abfrage eines früheren Zwischenstands (UpdateWorker, gibt es nicht mehr): beim Abgleich entfernen. */
        private const val OLD_NAME = "neue-matches"

        /** Abfrage einplanen oder abstellen, je nach Kopplung. [restart] = sofort einmal laufen lassen. */
        fun schedule(ctx: Context, restart: Boolean = false) {
            val store = Store(ctx)
            val wm = WorkManager.getInstance(ctx)
            wm.cancelUniqueWork(OLD_NAME)
            if (!store.paired) {
                wm.cancelUniqueWork(NAME)
                return
            }
            val req = PeriodicWorkRequestBuilder<SyncWorker>(SYNC_MINUTES, TimeUnit.MINUTES)
                .setConstraints(Constraints.Builder()
                    .setRequiredNetworkType(if (store.wlanOnly) NetworkType.UNMETERED else NetworkType.CONNECTED)
                    .build())
                .build()
            wm.enqueueUniquePeriodicWork(NAME,
                if (restart) ExistingPeriodicWorkPolicy.CANCEL_AND_REENQUEUE else ExistingPeriodicWorkPolicy.UPDATE, req)
        }
    }
}
