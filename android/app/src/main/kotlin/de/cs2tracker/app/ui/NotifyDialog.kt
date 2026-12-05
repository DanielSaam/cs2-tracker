package de.cs2tracker.app.ui

import android.Manifest
import android.content.Intent
import android.os.Build
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import de.cs2tracker.app.AppModel
import de.cs2tracker.app.Notify
import de.cs2tracker.app.SYNC_MINUTES

/** Einstellungen der Benachrichtigungen (Menü ⋮). Die Berechtigung wird erst hier angefragt, nicht beim Start. */
@Composable
fun NotifyDialog(model: AppModel, onClose: () -> Unit) {
    val ctx = LocalContext.current
    var denied by remember { mutableStateOf(false) }
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        denied = !ok
        if (ok) model.changeNotify(true)
    }
    fun systemSettings() = ctx.startActivity(Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
        .putExtra(Settings.EXTRA_APP_PACKAGE, ctx.packageName))

    AlertDialog(
        onDismissRequest = onClose,
        title = { Text("Benachrichtigungen") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                SwitchRow("Benachrichtigungen", model.notify) { on ->
                    when {
                        !on -> model.changeNotify(false)
                        Build.VERSION.SDK_INT >= 33 && !Notify.allowed(ctx) -> ask.launch(Manifest.permission.POST_NOTIFICATIONS)
                        else -> model.changeNotify(true)
                    }
                }
                SwitchRow("Nur im WLAN", model.wlanOnly, enabled = model.notify) { model.changeWlanOnly(it) }
                Muted("Neues Match ausgewertet, Coach-Bericht fertig, Ziel erreicht oder verfehlt. " +
                    "Die App fragt etwa alle $SYNC_MINUTES Minuten beim PC nach – nur wenn er erreichbar ist und die " +
                    "Live-Ansicht läuft (WLAN, mit „Nur im WLAN“ aus auch über Tailscale). Im Energiesparmodus " +
                    "kann Android das verzögern. Was du in der App schon gesehen hast, wird nicht mehr gemeldet.")
                if (denied || (model.notify && !Notify.allowed(ctx))) {
                    Text("Android lässt keine Benachrichtigungen zu. Bitte in den Einstellungen erlauben.",
                        color = C.bad, fontSize = 13.sp, modifier = Modifier.padding(top = 8.dp))
                }
                Row {
                    TextButton(onClick = { systemSettings() }) { Text("Arten einzeln …") }
                    TextButton(onClick = { Notify.test(ctx) }, enabled = model.notify && Notify.allowed(ctx)) { Text("Test senden") }
                }
            }
        },
        confirmButton = { TextButton(onClick = onClose) { Text("Fertig") } },
    )
}

@Composable
private fun SwitchRow(label: String, checked: Boolean, enabled: Boolean = true, onChange: (Boolean) -> Unit) {
    Row(Modifier.fillMaxWidth().padding(vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(label, Modifier.weight(1f), color = if (enabled) C.text else C.muted)
        Switch(checked, onChange, enabled = enabled)
    }
}
