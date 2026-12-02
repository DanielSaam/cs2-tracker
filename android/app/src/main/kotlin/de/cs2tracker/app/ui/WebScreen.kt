package de.cs2tracker.app.ui

import android.annotation.SuppressLint
import android.graphics.Bitmap
import android.webkit.CookieManager
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.viewinterop.AndroidView

/** Name des Cookies, das der Server für gekoppelte Geräte setzt (LAN_COOKIE in cs2tracker.py). */
const val LAN_COOKIE = "cs2tracker_token"

/**
 * Das Dashboard des PCs eingebettet (Replay, Spray, Granaten, Radar: alles, was die App nicht selbst zeigt).
 * Anmeldung: Cookie vorab setzen und die erste Seite zusätzlich mit „Authorization: Bearer“ laden (der Server
 * erneuert dabei das Cookie). Fremde Seiten bleiben draußen.
 */
@SuppressLint("SetJavaScriptEnabled")
@Composable
fun WebScreen(base: String, token: String, hash: String, padding: PaddingValues, onBack: () -> Unit) {
    var web by remember { mutableStateOf<WebView?>(null) }
    var loading by remember { mutableStateOf(true) }
    val url = base.trimEnd('/') + "/" + if (hash.isNotEmpty()) "#$hash" else ""

    BackHandler {
        val w = web
        if (w != null && w.canGoBack()) w.goBack() else onBack()
    }
    DisposableEffect(Unit) {
        onDispose { web?.destroy() }
    }
    Box(Modifier.fillMaxSize().padding(padding)) {
        AndroidView(
            modifier = Modifier.fillMaxSize(),
            factory = { ctx ->
                CookieManager.getInstance().apply {
                    setAcceptCookie(true)
                    setCookie(base, "$LAN_COOKIE=$token; Path=/; SameSite=Lax")
                    flush()
                }
                WebView(ctx).apply {
                    settings.javaScriptEnabled = true
                    settings.domStorageEnabled = true
                    settings.mediaPlaybackRequiresUserGesture = true
                    setBackgroundColor(0xFF0E1013.toInt())
                    webViewClient = object : WebViewClient() {
                        override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean =
                            !request.url.toString().startsWith(base)    // nur der eigene PC
                        override fun onPageStarted(view: WebView, url: String?, favicon: Bitmap?) { loading = true }
                        override fun onPageFinished(view: WebView, url: String?) { loading = false }
                    }
                    loadUrl(url, mapOf("Authorization" to "Bearer $token"))
                    web = this
                }
            },
        )
        if (loading) LinearProgressIndicator(Modifier.fillMaxWidth())
    }
}
