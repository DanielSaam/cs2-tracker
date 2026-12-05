package de.cs2tracker.app

import android.app.Application
import android.os.Build
import android.os.SystemClock
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import de.cs2tracker.app.data.API_VERSION
import de.cs2tracker.app.data.Api
import de.cs2tracker.app.data.ApiException
import de.cs2tracker.app.data.ApiJson
import de.cs2tracker.app.data.DataEvent
import de.cs2tracker.app.data.GsiEnvelope
import de.cs2tracker.app.data.GsiState
import de.cs2tracker.app.data.MatchDetail
import de.cs2tracker.app.data.SseEvent
import de.cs2tracker.app.data.Status
import de.cs2tracker.app.data.MIN_PC_VERSION
import de.cs2tracker.app.data.PairLink
import de.cs2tracker.app.data.Store
import de.cs2tracker.app.data.Summary
import de.cs2tracker.app.data.versionOlder
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch

/** Bildschirme der App (eigener kleiner Rückwärts-Stapel statt Navigation-Bibliothek). */
sealed interface Screen {
    data object Home : Screen
    data object Matches : Screen
    /** Natives Ingame-HUD (Spielstand aus CS2 per SSE). */
    data object Ingame : Screen
    data class Match(val file: String) : Screen
    /** Eingebettetes Dashboard; [hash] z. B. "m=<Datei>&r=3" (openDeepLink() im Dashboard). */
    data class Web(val hash: String = "") : Screen
    /** Clip vom PC abspielen. */
    data class Clip(val url: String, val label: String) : Screen
}

class AppModel(app: Application) : AndroidViewModel(app) {
    val store = Store(app)

    var paired by mutableStateOf(store.paired)
        private set
    var summary by mutableStateOf(store.loadSummary())
        private set
    /** Stand kommt aus dem Speicher, der PC war beim letzten Versuch nicht erreichbar. */
    var offline by mutableStateOf(false)
        private set
    var loading by mutableStateOf(false)
        private set
    var error by mutableStateOf<String?>(null)
        private set
    var hint by mutableStateOf<String?>(null)   // z. B. Programm am PC zu alt
        private set
    /** Weggeklickter Hinweis: kommt beim nächsten Aktualisieren nicht wieder, bis sich der Text ändert. */
    private var dismissedHint: String? = null
    /** PC-Programm älter als [MIN_PC_VERSION]: Übersicht geht, im Reiter Ingame fehlen Rundenuhr und Bombentimer. */
    var pcOld by mutableStateOf(false)
        private set

    val stack = mutableStateListOf<Screen>(Screen.Home)
    val screen: Screen get() = stack.last()

    var match by mutableStateOf<MatchDetail?>(null)
        private set
    var matchError by mutableStateOf<String?>(null)
        private set

    private var refreshJob: Job? = null

    // ---- Live (SSE /api/events) und Ingame-Stand
    /** Live-Verbindung zum PC steht. */
    var live by mutableStateOf(false)
        private set
    var gsi by mutableStateOf<GsiState?>(null)
        private set
    /** Zeitpunkt des Pakets hinter [gsi] (elapsedRealtime in ms); die App zählt Uhr und Bombe selbst weiter. */
    var gsiAt by mutableStateOf(0L)
        private set
    /** Ab so vielen Sekunden ohne Paket gilt CS2 als geschlossen (GSI_STALE_S vom Server). */
    var gsiStale = 30.0
        private set
    private var liveJob: Job? = null
    private var autoMatch = -1      // Match, für das schon einmal automatisch in den Reiter gewechselt wurde

    init {
        // Hintergrundabfrage (Widget, Benachrichtigungen) mit Kopplung und Einstellungen abgleichen
        SyncWorker.schedule(app)
    }

    fun api() = Api(store.base ?: "", store.token)

    /** Alter des Ingame-Stands in Sekunden. */
    fun gsiAge(now: Long = SystemClock.elapsedRealtime()): Double = if (gsiAt == 0L) 1e9 else (now - gsiAt) / 1000.0

    fun gsiFresh(now: Long = SystemClock.elapsedRealtime()) = gsi?.map != null && gsiAge(now) < gsiStale

    fun open(s: Screen) {
        if (s is Screen.Home || s is Screen.Matches || s is Screen.Ingame) {     // Reiter: Stapel zurücksetzen
            stack.clear()
            stack.add(s)
        } else {
            stack.add(s)
        }
        if (s is Screen.Match) loadMatch(s.file)
    }

    /** Zurück; false = nichts mehr auf dem Stapel (App schließen). */
    fun back(): Boolean {
        if (stack.size <= 1) return false
        stack.removeAt(stack.lastIndex)
        return true
    }

    fun refresh() {
        if (!paired || refreshJob?.isActive == true) return
        refreshJob = viewModelScope.launch {
            loading = true
            try {
                val api = api()
                val st = api.status()
                pcOld = st.api == null || versionOlder(st.app_version, MIN_PC_VERSION)
                val h = when {
                    st.api == null -> "Das PC-Programm ist zu alt für die App. Bitte am PC auf Version $MIN_PC_VERSION oder neuer aktualisieren (Update-Knopf im Dashboard)."
                    st.api > API_VERSION -> "Das PC-Programm ist neuer als die App. Bitte die App aktualisieren."
                    pcOld -> "Das PC-Programm (${st.app_version}) ist älter als $MIN_PC_VERSION: Im Reiter Ingame fehlen " +
                        "Rundenuhr, Bombentimer und Kauf-Tipp. Bitte am PC aktualisieren (Update-Knopf im Dashboard)."
                    else -> null
                }
                hint = h?.takeIf { it != dismissedHint }
                if (st.api != null && st.api <= API_VERSION) {
                    // Mit ETag: unverändert (304) → gespeicherten Stand nehmen, den evtl. die Hintergrundabfrage
                    // inzwischen aktualisiert hat. Was die App so lädt, meldet die Hintergrundabfrage nicht mehr.
                    val f = api.summaryIfChanged(if (summary != null) store.etag else null)
                    if (f == null) {
                        summary = store.loadSummary() ?: summary
                    } else {
                        summary = f.summary
                        store.saveSummary(f.raw, f.etag)
                        Background.summaryChanged(getApplication())
                    }
                }
                offline = false
                error = null
            } catch (e: ApiException) {
                if (e.unpaired) {
                    unpair()
                    error = e.message
                } else {
                    offline = e.offline
                    error = e.message
                }
            } finally {
                loading = false
            }
        }
    }

    fun loadMatch(file: String) {
        match = null
        matchError = null
        viewModelScope.launch {
            try {
                match = api().match(file)
            } catch (e: ApiException) {
                matchError = e.message
                if (e.unpaired) unpair()
            }
        }
    }

    /** Koppeln mit Adresse und PIN; bei Erfolg Daten laden. Fehlermeldung oder null. */
    suspend fun pair(link: PairLink, pin: String): String? {
        return try {
            val name = listOfNotNull(Build.MANUFACTURER?.replaceFirstChar { it.uppercaseChar() }, Build.MODEL)
                .distinct().joinToString(" ").take(40).ifBlank { "Android" }
            val token = Api(link.base, null).pair(pin, name)
            store.base = link.base
            store.token = token
            store.unpairNotified = false
            paired = true
            SyncWorker.schedule(getApplication())
            error = null
            stack.clear()
            stack.add(Screen.Home)
            refresh()
            null
        } catch (e: ApiException) {
            e.message
        }
    }

    /** Live-Verbindung aufbauen (App im Vordergrund). Bricht sie ab, neu versuchen: 1 s, 2 s, … bis 15 s. */
    fun startLive() {
        if (!paired || liveJob?.isActive == true) return
        liveJob = viewModelScope.launch {
            var wait = 1000L
            while (isActive && paired) {
                try {
                    val api = api()
                    runCatching { api.gsi() }.getOrNull()?.let { setGsi(it) }
                    api.events().collect { ev ->
                        live = true
                        wait = 1000L
                        onEvent(ev)
                    }
                } catch (e: ApiException) {
                    if (e.unpaired) {
                        live = false
                        unpair()
                        error = e.message
                        return@launch
                    }
                }
                live = false
                delay(wait)
                wait = (wait * 2).coerceAtMost(15_000L)
            }
        }
    }

    /** App im Hintergrund: Verbindung schließen (kein Akku; im Hintergrund fragt SyncWorker selten nach). */
    fun stopLive() {
        liveJob?.cancel()
        liveJob = null
        live = false
    }

    private fun onEvent(ev: SseEvent) {
        when (ev.event) {
            // status kommt direkt nach dem Verbinden: im Hintergrund verpasste Auswertungen nachholen
            "status" -> runCatching { ApiJson.decodeFromString<Status>(ev.data) }.getOrNull()?.version?.let { newData(it) }
            "data" -> runCatching { ApiJson.decodeFromString<DataEvent>(ev.data) }.getOrNull()?.version?.let { newData(it) }
            "gsi" -> runCatching { ApiJson.decodeFromString<GsiEnvelope>(ev.data) }.getOrNull()?.let { setGsi(it) }
        }
    }

    private fun newData(version: Int) {
        if (version != 0 && version != summary?.live_version) refresh()
    }

    private fun setGsi(env: GsiEnvelope) {
        env.stale_s?.let { gsiStale = it }
        gsi = env.state
        gsiAt = if (env.age == null) 0L else SystemClock.elapsedRealtime() - (env.age * 1000).toLong()
        // Läuft ein Match (neu oder beim Öffnen der App), einmal in den Reiter Ingame wechseln (wie igAutoTab() im
        // Dashboard). Wechselt man danach selbst, bleibt es dabei; nie aus einem geöffneten Match oder dem Dashboard.
        val s = env.state ?: return
        if (s.map != null && s.match != autoMatch && gsiFresh() && s.map.phase != "gameover") {
            autoMatch = s.match
            if (screen is Screen.Home || screen is Screen.Matches) open(Screen.Ingame)
        }
    }

    fun unpair() {
        stopLive()
        gsi = null
        store.unpair()
        paired = false
        SyncWorker.schedule(getApplication())     // Hintergrundabfrage abstellen
        viewModelScope.launch { Background.summaryChanged(getApplication()) }   // Widget leeren
        summary = null
        stack.clear()
        stack.add(Screen.Home)
    }

    /** Aus Benachrichtigung oder Widget (Notify.EXTRA_OPEN): „match:<Datei>“, „matches“ oder „home“. */
    fun openFromIntent(target: String) {
        if (!paired) return
        open(Screen.Home)
        when {
            target.startsWith("match:") -> open(Screen.Match(target.removePrefix("match:")))
            target == "matches" -> open(Screen.Matches)
        }
    }

    // ---- Benachrichtigungen (Hintergrundabfrage, SyncWorker)
    var notify by mutableStateOf(store.notify)
        private set
    var wlanOnly by mutableStateOf(store.wlanOnly)
        private set

    fun changeNotify(on: Boolean) {
        store.notify = on
        notify = on
        SyncWorker.schedule(getApplication(), restart = on)
    }

    fun changeWlanOnly(on: Boolean) {
        store.wlanOnly = on
        wlanOnly = on
        SyncWorker.schedule(getApplication())
    }

    fun dismissError() {
        error = null
    }

    fun dismissHint() {
        dismissedHint = hint
        hint = null
    }
}
