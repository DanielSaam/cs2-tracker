package de.cs2tracker.app

import de.cs2tracker.app.data.Api
import de.cs2tracker.app.data.ApiException
import de.cs2tracker.app.data.GsiBomb
import de.cs2tracker.app.data.SseEvent
import de.cs2tracker.app.data.SseParser
import de.cs2tracker.app.ui.agoText
import de.cs2tracker.app.ui.bombStage
import de.cs2tracker.app.ui.clockText
import de.cs2tracker.app.ui.itemName
import de.cs2tracker.app.ui.money
import kotlinx.coroutines.flow.toList
import kotlinx.coroutines.runBlocking
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import okhttp3.OkHttpClient
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test
import java.util.concurrent.TimeUnit

/** Live-Verbindung (SSE wie LiveHandler._events()) und Anzeige im Reiter Ingame. */
class LiveTest {
    private lateinit var srv: MockWebServer
    private val client = OkHttpClient.Builder().readTimeout(2, TimeUnit.SECONDS).build()

    @Before
    fun start() {
        srv = MockWebServer()
        srv.start()
    }

    @After
    fun stop() = srv.close()

    private fun base() = srv.url("/").toString().trimEnd('/')

    @Test
    fun parserWieDerServer() {
        val p = SseParser()
        val lines = listOf(
            "event: status", "data: {\"version\": 3}", "",
            ": ping", "",                                        // Lebenszeichen, kein Ereignis
            "event: gsi", "data: {\"a\":", "data: 1}", "",       // mehrere data-Zeilen
            "data: ohne Name", "",
        )
        val out = lines.mapNotNull { p.line(it) }
        assertEquals(
            listOf(SseEvent("status", "{\"version\": 3}"), SseEvent("gsi", "{\"a\":\n1}"), SseEvent("message", "ohne Name")),
            out,
        )
    }

    @Test
    fun ereignisseMitBearer() = runBlocking {
        val body = "event: status\ndata: {\"version\": 2}\n\n: ping\n\nevent: data\ndata: {\"version\": 3, \"new\": []}\n\n" +
            "event: gsi\ndata: {\"state\": null, \"age\": 0}\n\n"
        srv.enqueue(MockResponse.Builder().code(200).addHeader("Content-Type", "text/event-stream; charset=utf-8").body(body).build())
        val got = mutableListOf<SseEvent>()
        try {
            Api(base(), "tok", client).events().toList(got)
            fail("Ende der Verbindung muss als Fehler kommen (App verbindet sich neu)")
        } catch (e: ApiException) {
            assertTrue(e.offline)
        }
        assertEquals(listOf("status", "data", "gsi"), got.map { it.event })
        val req = srv.takeRequest()
        assertEquals("/api/events", req.url.encodedPath)
        assertEquals("Bearer tok", req.headers["Authorization"])
    }

    @Test
    fun ereignisse401HeisstNeuKoppeln() = runBlocking {
        srv.enqueue(MockResponse.Builder().code(401).body("Nicht gekoppelt").build())
        try {
            Api(base(), "tok", client).events().toList()
            fail("keine Ausnahme")
        } catch (e: ApiException) {
            assertTrue(e.unpaired)
        }
    }

    @Test
    fun anzeige() {
        assertEquals("$0", money(0))
        assertEquals("$800", money(800))
        assertEquals("$4.100", money(4100))
        assertEquals("$16.000", money(16000))
        assertEquals("1:55", clockText(114.2))          // aufgerundet wie im Dashboard
        assertEquals("0:10", clockText(10.0))
        assertEquals("0:00", clockText(-3.0))
        val b = GsiBomb(left = 40.0, timer = 40.0, kit = 5.0, nokit = 10.0)
        assertEquals(listOf(0, 1, 1, 2, 2), listOf(10.1, 10.0, 5.1, 5.0, 0.0).map { bombStage(it, b) })
        assertEquals("1 min", agoText(10.0))
        assertEquals("2 h", agoText(7200.0))
        assertEquals("AK-47", itemName("weapon_ak47"))
        assertEquals("Flash", itemName("flashbang"))
        assertEquals("Neuewaffe", itemName("weapon_neuewaffe"))
    }
}
