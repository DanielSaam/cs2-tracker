package de.cs2tracker.app.data

import android.content.Context
import java.io.File

/**
 * Gespeicherte Kopplung und Offline-Stand. Alles im privaten App-Speicher (andere Apps kommen nicht heran,
 * allowBackup ist aus, damit das Token nicht in Cloud-Backups landet).
 */
class Store(context: Context) {
    private val prefs = context.getSharedPreferences("kopplung", Context.MODE_PRIVATE)
    private val cacheFile = File(context.filesDir, "summary.json")

    var base: String?
        get() = prefs.getString("base", null)
        set(v) = prefs.edit().putString("base", v).apply()

    var token: String?
        get() = prefs.getString("token", null)
        set(v) = prefs.edit().putString("token", v).apply()

    val paired: Boolean get() = base != null && token != null

    /** Vibration beim Bombentimer (Legen, „nur mit Kit“, „zu spät“). */
    var vibrate: Boolean
        get() = prefs.getBoolean("vibrate", true)
        set(v) = prefs.edit().putBoolean("vibrate", v).apply()

    /** Benachrichtigung, wenn am PC ein neues Match ausgewertet ist (UpdateWorker). */
    var notify: Boolean
        get() = prefs.getBoolean("notify", true)
        set(v) = prefs.edit().putBoolean("notify", v).apply()

    /** Nach der Berechtigung für Benachrichtigungen wurde schon einmal gefragt (nicht bei jedem Start erneut). */
    var notifyAsked: Boolean
        get() = prefs.getBoolean("notify_asked", false)
        set(v) = prefs.edit().putBoolean("notify_asked", v).apply()

    fun unpair() {
        prefs.edit().remove("token").apply()
        cacheFile.delete()
    }

    /** Letzte Zusammenfassung vom PC (roh), damit die App auch ohne Verbindung etwas zeigt. */
    @Synchronized    // App und UpdateWorker schreiben beide
    fun saveSummary(raw: String) {
        val tmp = File(cacheFile.parentFile, "summary.json.tmp")
        tmp.writeText(raw)
        tmp.renameTo(cacheFile)
    }

    fun loadSummary(): Summary? = runCatching {
        if (cacheFile.exists()) ApiJson.decodeFromString<Summary>(cacheFile.readText()) else null
    }.getOrNull()
}
