package de.cs2tracker.app

import android.app.Application
import android.os.Build
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import de.cs2tracker.app.data.API_VERSION
import de.cs2tracker.app.data.Api
import de.cs2tracker.app.data.ApiException
import de.cs2tracker.app.data.MatchDetail
import de.cs2tracker.app.data.MIN_PC_VERSION
import de.cs2tracker.app.data.PairLink
import de.cs2tracker.app.data.Store
import de.cs2tracker.app.data.Summary
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch

/** Bildschirme der App (eigener kleiner Rückwärts-Stapel statt Navigation-Bibliothek). */
sealed interface Screen {
    data object Home : Screen
    data object Matches : Screen
    data class Match(val file: String) : Screen
    /** Eingebettetes Dashboard; [hash] z. B. "m=<Datei>&r=3" (openDeepLink() im Dashboard). */
    data class Web(val hash: String = "") : Screen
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

    val stack = mutableStateListOf<Screen>(Screen.Home)
    val screen: Screen get() = stack.last()

    var match by mutableStateOf<MatchDetail?>(null)
        private set
    var matchError by mutableStateOf<String?>(null)
        private set

    private var refreshJob: Job? = null

    fun api() = Api(store.base ?: "", store.token)

    fun open(s: Screen) {
        if (s is Screen.Home || s is Screen.Matches) {     // Reiter: Stapel zurücksetzen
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
                hint = when {
                    st.api == null -> "Das PC-Programm ist zu alt für die App. Bitte am PC auf Version $MIN_PC_VERSION oder neuer aktualisieren (Update-Knopf im Dashboard)."
                    st.api > API_VERSION -> "Das PC-Programm ist neuer als die App. Bitte die App aktualisieren."
                    else -> null
                }
                if (st.api != null && st.api <= API_VERSION) {
                    val (s, raw) = api.summary()
                    summary = s
                    store.saveSummary(raw)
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
            paired = true
            error = null
            stack.clear()
            stack.add(Screen.Home)
            refresh()
            null
        } catch (e: ApiException) {
            e.message
        }
    }

    fun unpair() {
        store.unpair()
        paired = false
        summary = null
        stack.clear()
        stack.add(Screen.Home)
    }

    fun dismissError() {
        error = null
    }

    fun dismissHint() {
        hint = null
    }
}
