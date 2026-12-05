package de.cs2tracker.app

import de.cs2tracker.app.data.Api
import de.cs2tracker.app.data.ApiException
import de.cs2tracker.app.data.LIVE_HEADER
import de.cs2tracker.app.data.parsePairLink
import kotlinx.coroutines.runBlocking
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import okhttp3.OkHttpClient
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test
import java.util.concurrent.TimeUnit

class ApiTest {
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
    private fun json(body: String, code: Int = 200) = MockResponse.Builder().code(code).body(body)
        .addHeader("Content-Type", "application/json").build()

    @Test
    fun zusammenfassungMitEtag() = runBlocking {
        val body = javaClass.classLoader!!.getResource("summary.json")!!.readText()
        srv.enqueue(MockResponse.Builder().code(200).body(body).addHeader("ETag", "\"ab12cd34-7\"").build())
        srv.enqueue(MockResponse.Builder().code(304).addHeader("ETag", "\"ab12cd34-7\"").build())
        val api = Api(base(), "tok", client)
        val f = api.summaryIfChanged(null)!!
        assertEquals("\"ab12cd34-7\"", f.etag)
        assertEquals(body, f.raw)
        assertNull(srv.takeRequest().headers["If-None-Match"])
        assertNull(api.summaryIfChanged(f.etag))                       // 304 = unverändert
        val req = srv.takeRequest()
        assertEquals("\"ab12cd34-7\"", req.headers["If-None-Match"])
        assertEquals("Bearer tok", req.headers["Authorization"])
    }

    @Test
    fun koppelnSchicktPinUndKopfzeile() = runBlocking {
        srv.enqueue(json("""{"ok":true,"token":"abc","api":1}"""))
        val token = Api(base(), null, client).pair("123456", "Pixel 8")
        assertEquals("abc", token)
        val req = srv.takeRequest()
        assertEquals("POST", req.method)
        assertEquals("/api/pair", req.url.encodedPath)
        assertEquals("1", req.headers[LIVE_HEADER])
        val body = req.body!!.utf8()
        assertTrue(body.contains("\"client\":\"app\"") && body.contains("\"pin\":\"123456\""))
    }

    @Test
    fun falschePinZeigtMeldungDesServers() = runBlocking {
        srv.enqueue(json("""{"ok":false,"msg":"Falsche PIN."}""", 403))
        try {
            Api(base(), null, client).pair("000000", "x")
            fail("keine Ausnahme")
        } catch (e: ApiException) {
            assertEquals("Falsche PIN.", e.message)
        }
    }

    @Test
    fun alterServerOhneTokenImJson() = runBlocking {
        srv.enqueue(json("""{"ok":true}"""))
        try {
            Api(base(), null, client).pair("123456", "x")
            fail("keine Ausnahme")
        } catch (e: ApiException) {
            assertTrue(e.message!!.contains("zu alt"))
        }
    }

    @Test
    fun datenMitBearerUnd401HeisstNeuKoppeln() = runBlocking {
        val summary = javaClass.classLoader!!.getResource("summary.json")!!.readText()
        srv.enqueue(json(summary))
        srv.enqueue(MockResponse.Builder().code(401).body("Nicht gekoppelt").build())
        val api = Api(base(), "tok", client)
        val (s, raw) = api.summary()
        assertEquals(summary, raw)
        assertEquals(8, s.total)
        assertEquals("Bearer tok", srv.takeRequest().headers["Authorization"])
        try {
            api.summary()
            fail("keine Ausnahme")
        } catch (e: ApiException) {
            assertTrue(e.unpaired)
        }
    }

    @Test
    fun matchKodiertDateinamen() = runBlocking {
        srv.enqueue(json("""{"file":"match 1&2.dem"}"""))
        val m = Api(base(), "tok", client).match("match 1&2.dem")
        assertEquals("match 1&2.dem", m.file)
        val req = srv.takeRequest()
        assertEquals("/api/v1/match", req.url.encodedPath)
        assertEquals("match 1&2.dem", req.url.queryParameter("file"))
    }

    @Test
    fun pcAusIstOffline() = runBlocking {
        val url = base()
        srv.close()
        try {
            Api(url, "tok", client).status()
            fail("keine Ausnahme")
        } catch (e: ApiException) {
            assertTrue(e.offline)
        }
    }

    @Test
    fun kopplungsLinkLesen() {
        val l = parsePairLink("http://192.168.178.23:8730/pair?pin=012345")!!
        assertEquals("http://192.168.178.23:8730", l.base)
        assertEquals("012345", l.pin)
        assertEquals("http://192.168.1.5:8730", parsePairLink("192.168.1.5")!!.base)        // Standard-Port
        assertEquals("http://192.168.1.5:8731", parsePairLink(" 192.168.1.5:8731 ")!!.base)
        assertEquals("http://mein-pc.tail1234.ts.net:8730", parsePairLink("mein-pc.tail1234.ts.net")!!.base)
        assertEquals("http://[fe80::1]:8730", parsePairLink("http://[fe80::1]:8730/")!!.base)
        assertNull(parsePairLink("http://192.168.1.5:8730/pair?pin=12")!!.pin)               // keine 6 Ziffern
        assertNull(parsePairLink(""))
        assertNull(parsePairLink("ftp://x"))
    }
}
