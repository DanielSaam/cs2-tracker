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

    /** Benachrichtigungen aus der Hintergrundabfrage (Arten einzeln in den Android-Einstellungen, Notify.kt).
     *  Standard aus: die Berechtigung wird erst beim Einschalten erfragt (NotifyDialog). */
    var notify: Boolean
        get() = prefs.getBoolean("notify", false)
        set(v) = prefs.edit().putBoolean("notify", v).apply()

    /** Hintergrundabfrage nur in einem Netz ohne Volumen (WLAN), sonst auch mobil (z. B. Tailscale unterwegs). */
    var wlanOnly: Boolean
        get() = prefs.getBoolean("wlan_only", true)
        set(v) = prefs.edit().putBoolean("wlan_only", v).apply()

    /** Hinweis „neu koppeln“ schon gezeigt (nur einmal pro verlorener Kopplung). */
    var unpairNotified: Boolean
        get() = prefs.getBoolean("unpair_notified", false)
        set(v) = prefs.edit().putBoolean("unpair_notified", v).apply()

    /** ETag der gespeicherten Zusammenfassung (nur gültig, solange die Datei da ist). */
    val etag: String?
        get() = if (cacheFile.exists()) prefs.getString("etag", null) else null

    fun unpair() {
        prefs.edit().remove("token").remove("etag").apply()
        cacheFile.delete()
    }

    /** Letzte Zusammenfassung vom PC (roh), damit die App auch ohne Verbindung etwas zeigt. */
    fun saveSummary(raw: String, etag: String? = null) = synchronized(LOCK) {
        val tmp = File(cacheFile.parentFile, "summary.json.tmp")
        tmp.writeText(raw)
        tmp.renameTo(cacheFile)
        prefs.edit().putString("etag", etag).apply()
    }

    companion object {
        /** App und Hintergrundabfrage schreiben dieselbe Datei (eigene Store-Instanzen, darum ein gemeinsames Schloss). */
        val LOCK = Any()
    }

    fun loadSummary(): Summary? = runCatching {
        if (cacheFile.exists()) ApiJson.decodeFromString<Summary>(cacheFile.readText()) else null
    }.getOrNull()
}
