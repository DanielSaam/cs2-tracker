package de.cs2tracker.app.ui

import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions
import de.cs2tracker.app.AppModel
import de.cs2tracker.app.data.parsePairLink
import kotlinx.coroutines.launch

/** Ab Android 17 braucht die App diese Berechtigung für Verbindungen ins WLAN (Gruppe „Geräte in der Nähe“). */
const val PERM_LOCAL_NETWORK = "android.permission.ACCESS_LOCAL_NETWORK"
const val SDK_ANDROID_17 = 37

@Composable
fun PairScreen(model: AppModel) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    var address by rememberSaveable { mutableStateOf(model.store.base?.removePrefix("http://") ?: "") }
    var pin by rememberSaveable { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var msg by remember { mutableStateOf(model.error) }

    fun doPair() {
        val link = parsePairLink(address)
        if (link == null) {
            msg = "Adresse nicht erkannt. Beispiel: 192.168.178.23:8730"
            return
        }
        if (!pin.matches(Regex("\\d{6}"))) {
            msg = "Die PIN hat 6 Ziffern (am PC unter „📱 Handy“ → „Neues Gerät koppeln“)."
            return
        }
        busy = true
        msg = null
        scope.launch {
            msg = model.pair(link, pin)
            busy = false
        }
    }

    val needLocalNet = Build.VERSION.SDK_INT >= SDK_ANDROID_17
    val permLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        if (ok) doPair() else msg = "Ohne die Berechtigung „Geräte in der Nähe“ erreicht die App den PC im WLAN nicht. " +
            "Sie lässt sich in den Android-Einstellungen der App nachträglich erteilen."
    }
    fun pairWithPermission() {
        val has = !needLocalNet || ContextCompat.checkSelfPermission(ctx, PERM_LOCAL_NETWORK) == PackageManager.PERMISSION_GRANTED
        if (has) doPair() else permLauncher.launch(PERM_LOCAL_NETWORK)
    }

    val scanLauncher = rememberLauncherForActivityResult(ScanContract()) { res ->
        val text = res.contents ?: return@rememberLauncherForActivityResult
        val link = parsePairLink(text)
        if (link == null) {
            msg = "Das ist kein Kopplungs-Code des CS2-Trackers."
            return@rememberLauncherForActivityResult
        }
        address = link.base.removePrefix("http://")
        if (link.pin != null) {
            pin = link.pin
            pairWithPermission()
        } else {
            msg = "Code ohne PIN: am PC unter „📱 Handy“ zuerst „Neues Gerät koppeln“ wählen und den neuen Code scannen."
        }
    }

    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(20.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Text("CS2 Tracker", color = C.accent, fontSize = 26.sp, fontWeight = FontWeight.Bold, modifier = Modifier.padding(top = 24.dp))
        Card(title = "Mit dem PC koppeln") {
            Muted(
                "1. Am PC die Live-Ansicht starten (live.bat bzw. ./live.sh).\n" +
                    "2. Im Dashboard oben „📱 Handy“ öffnen, Handy-Zugriff einschalten und „Neues Gerät koppeln“ wählen.\n" +
                    "3. Den QR-Code hier scannen. Handy und PC müssen im selben WLAN sein.",
            )
            Button(
                onClick = {
                    scanLauncher.launch(
                        ScanOptions().setDesiredBarcodeFormats(ScanOptions.QR_CODE).setBeepEnabled(false)
                            .setOrientationLocked(false).setPrompt("QR-Code vom PC scannen"),
                    )
                },
                enabled = !busy,
                modifier = Modifier.fillMaxWidth(),
            ) { Text("QR-Code scannen") }
        }
        Card(title = "Oder von Hand") {
            OutlinedTextField(
                address, { address = it.trim() }, label = { Text("Adresse des PCs") },
                placeholder = { Text("192.168.178.23:8730") }, singleLine = true, modifier = Modifier.fillMaxWidth(),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
            )
            OutlinedTextField(
                pin, { pin = it.filter(Char::isDigit).take(6) }, label = { Text("PIN") }, singleLine = true,
                // Number statt NumberPassword: sonst bieten Passwort-Manager an, die Einmal-PIN zu speichern (am Handy gesehen)
                modifier = Modifier.fillMaxWidth(), keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
            )
            OutlinedButton(onClick = { pairWithPermission() }, enabled = !busy, modifier = Modifier.fillMaxWidth()) {
                Text(if (busy) "Kopple …" else "Koppeln")
            }
        }
        msg?.let { Text(it, color = C.bad, fontSize = 14.sp) }
        if (needLocalNet) {
            Muted("Android fragt beim Koppeln nach „Geräte in der Nähe“. Das braucht die App, um den PC im WLAN zu erreichen.")
        }
    }
}
