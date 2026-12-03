package de.cs2tracker.app

import android.Manifest
import android.annotation.SuppressLint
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
import androidx.glance.appwidget.updateAll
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
import de.cs2tracker.app.data.NotifyText
import de.cs2tracker.app.data.Store
import de.cs2tracker.app.data.newMatches
import de.cs2tracker.app.data.notifyText
import de.cs2tracker.app.widget.TrackerWidget
import java.util.concurrent.TimeUnit

/** Intent-Extra: dieses Match öffnen (aus Benachrichtigung oder Widget). */
const val EXTRA_FILE = "de.cs2tracker.app.FILE"
/** Intent-Extra: Reiter Matches öffnen (Benachrichtigung über mehrere neue Matches). */
const val EXTRA_MATCHES = "de.cs2tracker.app.MATCHES"

/**
 * Hintergrund: alle 15 min (kürzer erlaubt Android nicht) beim PC nachsehen, ob neue Matches ausgewertet wurden.
 * Neue Zusammenfassung speichern, Widget auffrischen und, falls eingeschaltet, eine Benachrichtigung zeigen.
 * Ist die App offen, hat die Live-Verbindung den neuen Stand schon gespeichert → keine doppelte Meldung.
 */
class UpdateWorker(ctx: Context, params: WorkerParameters) : CoroutineWorker(ctx, params) {
    override suspend fun doWork(): Result {
        val ctx = applicationContext
        val store = Store(ctx)
        if (!store.paired) return Result.success()
        try {
            val api = Api(store.base ?: return Result.success(), store.token)
            val st = api.status()
            if (st.api == null || st.api > API_VERSION) return Result.success()
            val old = store.loadSummary()
            if (old != null && st.version != null && st.version == old.live_version) return Result.success()
            val (s, raw) = api.summary()
            store.saveSummary(raw)
            Background.summaryChanged(ctx)
            if (store.notify) notifyText(newMatches(old, s))?.let { Background.notify(ctx, it) }
        } catch (e: ApiException) {
            // PC aus oder nicht im WLAN: einfach beim nächsten Mal wieder. Entkoppelt: aufhören.
            if (e.unpaired) {
                store.unpair()
                Background.summaryChanged(ctx)
                Background.stop(ctx)
            }
        }
        return Result.success()
    }
}

object Background {
    private const val WORK = "neue-matches"
    private const val CHANNEL = "matches"
    private const val NOTIFY_MANY = 1

    /** Abruf einplanen (nach dem Koppeln und bei jedem Start der App; ein laufender Plan bleibt). */
    fun start(ctx: Context) {
        val req = PeriodicWorkRequestBuilder<UpdateWorker>(15, TimeUnit.MINUTES)
            .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
            .build()
        WorkManager.getInstance(ctx).enqueueUniquePeriodicWork(WORK, ExistingPeriodicWorkPolicy.KEEP, req)
    }

    fun stop(ctx: Context) {
        WorkManager.getInstance(ctx).cancelUniqueWork(WORK)
    }

    /** Neue Zusammenfassung gespeichert (oder gelöscht): Widget neu zeichnen. */
    suspend fun summaryChanged(ctx: Context) {
        runCatching { TrackerWidget().updateAll(ctx) }
    }

    fun canNotify(ctx: Context): Boolean =
        (Build.VERSION.SDK_INT < 33 || ContextCompat.checkSelfPermission(ctx, Manifest.permission.POST_NOTIFICATIONS) ==
            PackageManager.PERMISSION_GRANTED) && NotificationManagerCompat.from(ctx).areNotificationsEnabled()

    @SuppressLint("MissingPermission")    // canNotify() prüft die Berechtigung
    fun notify(ctx: Context, t: NotifyText) {
        if (!canNotify(ctx)) return
        val nm = ctx.getSystemService(NotificationManager::class.java)
        if (Build.VERSION.SDK_INT >= 26) {
            nm.createNotificationChannel(
                NotificationChannel(CHANNEL, "Neue Matches", NotificationManager.IMPORTANCE_DEFAULT)
                    .apply { description = "Ein Match ist am PC fertig ausgewertet" },
            )
        }
        val open = Intent(ctx, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP
            if (t.file != null) putExtra(EXTRA_FILE, t.file) else putExtra(EXTRA_MATCHES, true)
        }
        // Pro Match eine eigene Meldung (eigener Request-Code, sonst öffnen alle das neueste Match);
        // die Sammelmeldung über mehrere ersetzt ihre Vorgängerin
        val id = t.file?.let { 1000 + (it.hashCode() and 0xFFFFFF) } ?: NOTIFY_MANY
        val pi = PendingIntent.getActivity(ctx, id, open, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        val style = if (t.lines.isEmpty()) NotificationCompat.BigTextStyle().bigText(t.text)
        else NotificationCompat.InboxStyle().also { s -> t.lines.take(6).forEach { s.addLine(it) } }
        val n = NotificationCompat.Builder(ctx, CHANNEL)
            .setSmallIcon(R.drawable.ic_notify)
            .setColor(0xFFE8B23A.toInt())
            .setContentTitle(t.title)
            .setContentText(t.text.substringBefore('\n'))
            .setStyle(style)
            .setContentIntent(pi)
            .setAutoCancel(true)
            .build()
        runCatching { NotificationManagerCompat.from(ctx).notify(id, n) }
    }
}
