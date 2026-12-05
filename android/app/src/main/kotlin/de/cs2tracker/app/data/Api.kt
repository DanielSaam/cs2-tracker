package de.cs2tracker.app.data

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.callbackFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.net.SocketTimeoutException
import java.net.ConnectException
import java.net.URLEncoder
import java.util.concurrent.TimeUnit

/** Kopfzeile, ohne die der Server jedes POST ablehnt (LIVE_HEADER in cs2tracker.py). */
const val LIVE_HEADER = "X-CS2-Tracker"

/** Fehler mit deutscher Meldung für die Oberfläche. [unpaired] = Token ungültig, neu koppeln. */
class ApiException(message: String, val unpaired: Boolean = false, val offline: Boolean = false) : Exception(message)

/** Ein Ereignis aus /api/events (Server-Sent Events): status, data, gsi, coach, clip, … */
data class SseEvent(val event: String, val data: String)

/** Zeilen eines SSE-Stroms zu Ereignissen. Kommentare („: ping“, LIVE_PING_S am Server) zählen nicht. */
class SseParser {
    private var event = ""
    private val data = StringBuilder()

    fun line(l: String): SseEvent? {
        if (l.isEmpty()) {
            if (event.isEmpty() && data.isEmpty()) return null
            val e = SseEvent(event.ifEmpty { "message" }, data.toString())
            event = ""
            data.clear()
            return e
        }
        if (l.startsWith(":")) return null
        val key = l.substringBefore(':')
        val value = if (':' in l) l.substringAfter(':').removePrefix(" ") else ""
        when (key) {
            "event" -> event = value
            "data" -> {
                if (data.isNotEmpty()) data.append('\n')
                data.append(value)
            }
        }
        return null
    }
}

/** Neue Zusammenfassung mit Rohtext (zum Speichern) und ETag des Servers. */
class SummaryFetch(val summary: Summary, val raw: String, val etag: String?)

/** Adresse und PIN aus dem QR-Code des PCs (http://<IP>:<Port>/pair?pin=123456). */
data class PairLink(val base: String, val pin: String?)

/**
 * QR-Inhalt oder eingetippte Adresse lesen. Akzeptiert den vollen Kopplungs-Link, eine Adresse mit oder ohne
 * http:// und mit oder ohne Port (Standard 8730 wie LIVE_PORT). Null = keine brauchbare Adresse.
 */
fun parsePairLink(text: String): PairLink? {
    var t = text.trim()
    if (t.isEmpty()) return null
    if (!t.contains("://")) t = "http://$t"
    val url = t.toHttpUrlOrNull() ?: return null
    if (url.scheme != "http" && url.scheme != "https") return null
    val port = if (t.substringAfter("://").substringBefore('/').substringBefore('?').contains(Regex(":\\d+$"))) url.port else 8730
    val base = HttpUrl.Builder().scheme(url.scheme).host(url.host).port(port).build().toString().trimEnd('/')
    val pin = url.queryParameter("pin")?.takeIf { it.matches(Regex("\\d{6}")) }
    return PairLink(base, pin)
}

class Api(private val base: String, private val token: String?, client: OkHttpClient = defaultClient) {
    private val http = client

    companion object {
        val defaultClient: OkHttpClient = OkHttpClient.Builder()
            .connectTimeout(6, TimeUnit.SECONDS)
            .readTimeout(20, TimeUnit.SECONDS)
            .build()
        private val JSON_TYPE = "application/json; charset=utf-8".toMediaType()
    }

    fun url(path: String): String = base.trimEnd('/') + path

    private fun request(path: String): Request.Builder {
        val b = Request.Builder().url(url(path))
        if (token != null) b.header("Authorization", "Bearer $token")
        return b
    }

    private suspend fun get(path: String): String = fetch(path).body!!

    /** Antwort: [body] null = 304 (unverändert seit [etag]). */
    private class Fetched(val body: String?, val etag: String?)

    private suspend fun fetch(path: String, ifNoneMatch: String? = null): Fetched = withContext(Dispatchers.IO) {
        try {
            val b = request(path)
            if (ifNoneMatch != null) b.header("If-None-Match", ifNoneMatch)
            http.newCall(b.get().build()).execute().use { r ->
                val body = r.body.string()
                when (r.code) {
                    200 -> Fetched(body, r.header("ETag"))
                    304 -> Fetched(null, r.header("ETag") ?: ifNoneMatch)
                    401 -> throw ApiException("Dieses Handy ist nicht (mehr) gekoppelt. Bitte neu koppeln.", unpaired = true)
                    403 -> throw ApiException("Der PC lässt das Handy nicht zu. Ist „Handy-Zugriff im WLAN“ am PC eingeschaltet?")
                    404 -> throw ApiException("Nicht gefunden (PC-Programm zu alt? Bitte aktualisieren).")
                    else -> throw ApiException("Fehler vom PC (${r.code}).")
                }
            }
        } catch (e: ApiException) {
            throw e
        } catch (e: IOException) {
            throw offline(e)
        }
    }

    suspend fun status(): Status = ApiJson.decodeFromString(get("/api/status"))

    suspend fun summary(): Pair<Summary, String> {
        val raw = get("/api/v1/summary")
        return ApiJson.decodeFromString<Summary>(raw) to raw
    }

    /**
     * Zusammenfassung nur, wenn sie sich seit [etag] geändert hat (PC ab 1.3.0 antwortet sonst mit 304, ältere
     * liefern immer alles). Null = unverändert.
     */
    suspend fun summaryIfChanged(etag: String?): SummaryFetch? {
        val f = fetch("/api/v1/summary", etag)
        val raw = f.body ?: return null
        return SummaryFetch(ApiJson.decodeFromString<Summary>(raw), raw, f.etag)
    }

    suspend fun match(file: String): MatchDetail =
        ApiJson.decodeFromString(get("/api/v1/match?file=" + URLEncoder.encode(file, "UTF-8")))

    /** Ingame-Stand beim Öffnen (danach kommt er per SSE „gsi“). */
    suspend fun gsi(): GsiEnvelope = ApiJson.decodeFromString(get("/api/gsi"))

    /**
     * Live-Verbindung /api/events. Endet, wenn der Server sie schließt (Fehler als [ApiException]). Der Server
     * schickt alle 15 s ein Lebenszeichen; bleibt es länger aus, bricht das Lese-Timeout die tote Verbindung ab.
     */
    fun events(): Flow<SseEvent> = callbackFlow {
        val call = http.newBuilder().readTimeout(40, TimeUnit.SECONDS).build()
            .newCall(request("/api/events").header("Accept", "text/event-stream").get().build())
        val reader = launch(Dispatchers.IO) {
            try {
                call.execute().use { r ->
                    when (r.code) {
                        200 -> Unit
                        401 -> throw ApiException("Dieses Handy ist nicht (mehr) gekoppelt. Bitte neu koppeln.", unpaired = true)
                        403 -> throw ApiException("Der PC lässt das Handy nicht zu. Ist „Handy-Zugriff im WLAN“ am PC eingeschaltet?")
                        else -> throw ApiException("Fehler vom PC (${r.code}).")
                    }
                    val src = r.body.source()
                    val parser = SseParser()
                    while (true) {
                        val line = src.readUtf8Line() ?: break
                        parser.line(line)?.let { send(it) }
                    }
                }
                close(ApiException("Live-Verbindung vom PC beendet.", offline = true))
            } catch (e: ApiException) {
                close(e)
            } catch (e: IOException) {
                close(offline(e))
            }
        }
        awaitClose {
            call.cancel()
            reader.cancel()
        }
    }

    /** PIN gegen ein Token tauschen. Liefert das Token. */
    suspend fun pair(pin: String, name: String): String = withContext(Dispatchers.IO) {
        val body = buildJsonObject {
            put("pin", pin)
            put("name", name)
            put("client", "app")
        }.toString().toRequestBody(JSON_TYPE)
        val req = Request.Builder().url(url("/api/pair")).header(LIVE_HEADER, "1").post(body).build()
        try {
            http.newCall(req).execute().use { r ->
                val raw = r.body.string()
                val res = runCatching { ApiJson.decodeFromString<PairResult>(raw) }.getOrNull()
                if (r.code == 200 && res?.token != null) {
                    if ((res.api ?: 0) > API_VERSION) {
                        throw ApiException("Das PC-Programm ist neuer als die App. Bitte die App aktualisieren.")
                    }
                    return@use res.token
                }
                if (r.code == 200) throw ApiException("Das PC-Programm ist zu alt für die App. Bitte am PC auf Version $MIN_PC_VERSION oder neuer aktualisieren (Update-Knopf im Dashboard).")
                throw ApiException(res?.msg ?: when (r.code) {
                    403 -> "Kopplung abgelehnt. Ist „Handy-Zugriff im WLAN“ am PC eingeschaltet?"
                    400 -> "Kopplung am PC selbst nicht nötig."
                    else -> "Fehler vom PC (${r.code})."
                })
            }
        } catch (e: ApiException) {
            throw e
        } catch (e: IOException) {
            throw offline(e)
        }
    }

    private fun offline(e: IOException): ApiException {
        val hint = when (e) {
            // Ab Android 17 laufen Verbindungen ins WLAN ohne Berechtigung in einen Timeout statt in einen Fehler
            is SocketTimeoutException -> " Keine Antwort: gleiches WLAN? Berechtigung „Geräte in der Nähe“ erteilt? " +
                "Firewall am PC?"
            is ConnectException -> " Läuft die Live-Ansicht (live.bat / ./live.sh) am PC?"
            else -> ""
        }
        return ApiException("PC nicht erreichbar.$hint", offline = true)
    }
}
