package de.cs2tracker.app

import android.Manifest
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.IconButton
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.core.content.ContextCompat
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.LifecycleStartEffect
import de.cs2tracker.app.data.clipUrl
import de.cs2tracker.app.ui.C
import de.cs2tracker.app.ui.ClipScreen
import de.cs2tracker.app.ui.ShareImage
import de.cs2tracker.app.ui.HomeScreen
import de.cs2tracker.app.ui.IngameScreen
import de.cs2tracker.app.ui.MatchScreen
import de.cs2tracker.app.ui.MatchesScreen
import de.cs2tracker.app.ui.Muted
import de.cs2tracker.app.ui.PairScreen
import de.cs2tracker.app.ui.TrackerTheme
import de.cs2tracker.app.ui.WebScreen
import de.cs2tracker.app.ui.mapName
import de.cs2tracker.app.ui.relDay

class MainActivity : ComponentActivity() {
    private val model: AppModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        if (savedInstanceState == null) handle(intent)
        setContent {
            TrackerTheme {
                Box(Modifier.fillMaxSize()) {
                    if (!model.paired) PairScreen(model) else App(model)
                }
            }
        }
    }

    // Benachrichtigung oder Widget, während die App schon läuft (launchMode singleTop)
    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handle(intent)
    }

    private fun handle(i: Intent?) {
        i ?: return
        model.openFromIntent(i.getStringExtra(EXTRA_FILE), i.getBooleanExtra(EXTRA_MATCHES, false))
        i.removeExtra(EXTRA_FILE)
        i.removeExtra(EXTRA_MATCHES)
    }
}

/** Darf die App Benachrichtigungen zeigen (ab Android 13 Laufzeit-Berechtigung)? */
private fun notifyGranted(ctx: Context) = Build.VERSION.SDK_INT < 33 ||
    ContextCompat.checkSelfPermission(ctx, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun App(model: AppModel) {
    // Beim Öffnen und bei jeder Rückkehr in die App neu laden
    LifecycleResumeEffect(Unit) {
        model.refresh()
        onPauseOrDispose { }
    }
    // Live-Verbindung (SSE) nur, solange die App sichtbar ist: neue Auswertungen und Ingame-Daten
    LifecycleStartEffect(Unit) {
        model.startLive()
        onStopOrDispose { model.stopLive() }
    }
    BackHandler(enabled = model.stack.size > 1 && model.screen !is Screen.Web) { model.back() }

    val s = model.summary
    val screen = model.screen
    val ctx = LocalContext.current
    var menu by remember { mutableStateOf(false) }
    var confirmUnpair by remember { mutableStateOf(false) }
    var notifyOn by remember { mutableStateOf(model.store.notify && notifyGranted(ctx)) }
    val askNotify = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        model.store.notify = ok
        notifyOn = ok
    }
    // Einmal nach dem Koppeln fragen; abgelehnt bleibt es aus (einschalten über das Menü)
    LaunchedEffect(Unit) {
        if (Build.VERSION.SDK_INT >= 33 && !model.store.notifyAsked && !notifyGranted(ctx)) {
            model.store.notifyAsked = true
            askNotify.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
    }
    fun toggleNotify() {
        when {
            notifyOn -> { model.store.notify = false; notifyOn = false }
            notifyGranted(ctx) -> { model.store.notify = true; notifyOn = true }
            // Zweimal abgelehnt fragt Android nicht mehr → Einstellungen der App öffnen
            ctx is Activity && Build.VERSION.SDK_INT >= 33 &&
                (!model.store.notifyAsked || ctx.shouldShowRequestPermissionRationale(Manifest.permission.POST_NOTIFICATIONS)) -> {
                model.store.notifyAsked = true
                askNotify.launch(Manifest.permission.POST_NOTIFICATIONS)
            }
            else -> {
                model.store.notify = true
                ctx.startActivity(Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                    .putExtra(Settings.EXTRA_APP_PACKAGE, ctx.packageName))
            }
        }
    }
    // Zurück aus den Einstellungen: Stand neu lesen
    LifecycleResumeEffect(Unit) {
        notifyOn = model.store.notify && notifyGranted(ctx)
        onPauseOrDispose { }
    }

    Scaffold(
        containerColor = C.bg,
        topBar = {
            TopAppBar(
                colors = TopAppBarDefaults.topAppBarColors(containerColor = C.bg),
                navigationIcon = {
                    if (model.stack.size > 1) IconButton(onClick = { model.back() }) { Text("←", fontSize = 22.sp) }
                },
                title = {
                    Column {
                        val title = when (screen) {
                            is Screen.Match -> model.match?.map?.let { mapName(it) } ?: "Match"
                            is Screen.Web -> "Dashboard"
                            is Screen.Clip -> screen.label
                            is Screen.Matches -> "Matches"
                            is Screen.Ingame -> "Ingame"
                            else -> "CS2 Tracker" + (s?.player?.takeIf { it.isNotEmpty() }?.let { " · $it" } ?: "")
                        }
                        Text(title, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        val sub = when {
                            screen is Screen.Ingame -> if (model.live) "Live mit ${model.store.base?.removePrefix("http://")}" else "Keine Live-Verbindung"
                            model.loading -> "Lade …"
                            model.offline -> "Offline · Stand ${relDay(s?.generated)}"
                            s != null -> "${s.total} Matches · Stand ${relDay(s.generated)}"
                            else -> null
                        }
                        val warn = if (screen is Screen.Ingame) !model.live else model.offline
                        sub?.let { Text(it, fontSize = 12.sp, color = if (warn) C.meh else C.muted) }
                    }
                },
                actions = {
                    IconButton(onClick = { model.refresh() }) { Text("⟳", fontSize = 22.sp) }
                    IconButton(onClick = { menu = true }) { Text("⋮", fontSize = 22.sp) }
                    DropdownMenu(menu, { menu = false }) {
                        DropdownMenuItem(text = { Text("Verbunden mit ${model.store.base?.removePrefix("http://")}") }, onClick = {}, enabled = false)
                        DropdownMenuItem(
                            text = { Text("Benachrichtigung bei neuen Matches") },
                            trailingIcon = { Text(if (notifyOn) "✓" else "", color = C.accent) },
                            onClick = { menu = false; toggleNotify() },
                        )
                        DropdownMenuItem(text = { Text("Entkoppeln") }, onClick = { menu = false; confirmUnpair = true })
                    }
                },
            )
        },
        bottomBar = {
            if (screen !is Screen.Match && screen !is Screen.Clip) NavigationBar(containerColor = C.panel) {
                listOf(Triple(Screen.Home, "◉", "Übersicht"), Triple(Screen.Ingame, "⌖", "Ingame"),
                    Triple(Screen.Matches, "☰", "Matches"), Triple(Screen.Web(), "▦", "Dashboard"))
                    .forEach { (target, icon, label) ->
                        NavigationBarItem(
                            selected = screen::class == target::class,
                            onClick = { if (target is Screen.Web) model.open(Screen.Web()) else model.open(target) },
                            icon = { Text(icon, fontSize = 20.sp) },
                            label = { Text(label) },
                        )
                    }
            }
        },
    ) { padding ->
        val onMatch = { file: String -> model.open(Screen.Match(file)) }
        when (screen) {
            is Screen.Ingame -> IngameScreen(model, s?.metrics?.get("adr")?.ref, padding)
            is Screen.Web -> WebScreen(model.store.base ?: "", model.store.token ?: "", screen.hash, padding) { model.back() }
            is Screen.Clip -> ClipScreen(screen.url, model.store.token ?: "", padding)
            is Screen.Match -> MatchScreen(model.match, model.matchError, s?.steamid, padding,
                onRetry = { model.loadMatch(screen.file) }, onWeb = { model.open(Screen.Web(it)) },
                onShare = { m -> ShareImage.share(ctx, m, s?.player) },
                onClip = { c -> model.open(Screen.Clip(clipUrl(model.store.base ?: "", c), c.label)) })
            else -> PullToRefreshBox(isRefreshing = model.loading, onRefresh = { model.refresh() }, modifier = Modifier.fillMaxSize()) {
                when {
                    s == null && model.error != null -> Box(Modifier.padding(padding).padding(20.dp)) { Muted(model.error ?: "") }
                    s == null -> Box(Modifier.padding(padding).padding(20.dp)) { Muted("Lade Daten vom PC …") }
                    screen is Screen.Matches -> MatchesScreen(s, padding, onMatch)
                    else -> HomeScreen(s, padding, onMatch)
                }
            }
        }
    }

    model.hint?.let { h ->
        AlertDialog(
            onDismissRequest = { model.dismissHint() },
            confirmButton = { TextButton(onClick = { model.dismissHint() }) { Text("OK") } },
            title = { Text("Versionen passen nicht") },
            text = { Text(h) },
        )
    }
    if (model.error != null && model.summary != null && !model.offline) {
        AlertDialog(
            onDismissRequest = { model.dismissError() },
            confirmButton = { TextButton(onClick = { model.dismissError() }) { Text("OK") } },
            text = { Text(model.error ?: "") },
        )
    }
    if (confirmUnpair) {
        AlertDialog(
            onDismissRequest = { confirmUnpair = false },
            title = { Text("Entkoppeln?") },
            text = { Text("Die App vergisst den PC und die gespeicherten Daten. Am PC bleibt das Gerät in der Liste, bis du es dort entfernst.") },
            confirmButton = { TextButton(onClick = { confirmUnpair = false; model.unpair() }) { Text("Entkoppeln") } },
            dismissButton = { TextButton(onClick = { confirmUnpair = false }) { Text("Abbrechen") } },
        )
    }
}

