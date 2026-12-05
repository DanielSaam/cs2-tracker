# Android-App

Ziel: native App (Kotlin, Jetpack Compose) zusätzlich zum Dashboard im Handy-Browser. Sie spricht mit dem Live-Server
(`--serve`) im WLAN oder über Tailscale. Für das Ingame-HUD, Benachrichtigungen, Widgets und den Offline-Cache ist sie
nativ; Replay, Spray und Radar bleiben als eingebettetes Dashboard (WebView).

**Grundsatz:** Die App rechnet keine Statistiken. Alles, was das Dashboard in JS ausrechnet (`agg()`, Trophäen,
`tips()`), käme in Kotlin ein zweites Mal vor und liefe auseinander. Werte, die die App braucht, berechnet der Server
(`app_summary()`), Richtwerte und Grenzen stehen weiter nur in Python (`METRICS`, `QUAL_MEH`).

## Stand

| Phase | Inhalt | Stand |
|---|---|---|
| 0 | Server: Token für die App, `/api/v1/*`, API-Version, Tests | erledigt (02.12.2026) |
| 1 | App-Gerüst, Kopplung per QR, Start, Match-Liste/-Detail, WebView, Offline-Stand | erledigt; Kopplung von Hand am echten Handy geprüft (02.12.2026), QR-Scan noch nicht |
| 2 | Live per SSE, natives Ingame-HUD (Bombentimer mit Vibration, Bildschirm bleibt an) | erledigt (02.12.2026), am echten Handy mit `gsi_sim.py` geprüft; mit echtem CS2 offen |
| 3 | Benachrichtigungen (WorkManager), Widgets (Glance), Teilen als Bild, Clip-Player (Media3) | gebaut (03.12.2026, App 0.3.0; zwei parallele Stände am 05.12.2026 zusammengeführt), Unit-Tests; am echten Handy offen |
| 4 | Build in GitHub Actions, signierte APK in den Releases (eigener Tag, getrennt von `APP_VERSION`) | offen |
| 5 | optional: Fernsteuerung mit Freigabe pro Gerät, HTTPS mit Pinning, Wear OS, Play Store | offen |

Code im Ordner `android/` (Gradle, eigenes Projekt neben dem Python-Teil). UI-Texte Deutsch, Farben wie `:root` im Dashboard.

## Entscheidungen (Nutzer, 02.12.2026)

- **Verteilung:** nur APK zum selbst Installieren (GitHub Releases), kein Play Store vorerst.
- **Handy des Nutzers: Android 17** → `targetSdk` 37. Folgen:
  - **Berechtigung für das lokale Netz:** Ab Android 17 ist der Zugriff aufs LAN für Apps mit `targetSdk` ≥ 37
    standardmäßig gesperrt, nötig ist die Laufzeit-Berechtigung `ACCESS_LOCAL_NETWORK` (Gruppe „Geräte in der
    Nähe“). Ohne sie laufen TCP-Verbindungen in einen Timeout (nicht sofort ein Fehler) → App muss die Berechtigung vor
    der Kopplung anfragen und einen Timeout ins LAN als „Berechtigung fehlt?“ deuten. Ausnahme: Adressen, die über
    `NsdManager#resolveService` gefunden wurden, brauchen sie nicht (Grund mehr für mDNS-Suche, Phase 1 oder 3).
    Zum Testen gibt es den adb-Schalter `RESTRICT_LOCAL_NETWORK`. Quelle:
    https://developer.android.com/privacy-and-security/local-network-permission (nachgelesen 02.12.2026; dass
    einfaches HTTP an private IPs genauso betroffen ist, steht dort nicht ausdrücklich → am echten Handy prüfen).
    Über Tailscale (100.64.0.0/10) ist es vermutlich kein „lokales Netz“, ebenfalls prüfen.
  - Unverschlüsseltes HTTP an private Adressen über `network_security_config` erlauben.
- `minSdk` 26 (Android 8), damit die App auch auf älteren Zweithandys läuft.

## Entscheidungen Phase 3 (Nutzer, 03.12.2026)

- Benachrichtigungen: neues Match ausgewertet, Coach-Bericht fertig (Match und Gesamtbild), Ziel erreicht/verfehlt;
  jede Art einzeln abschaltbar (eigene Kanäle). Ab 4 neuen Matches auf einmal eine Sammelmeldung. Trophäen nicht:
  die rechnet nur das Dashboard in JS (`TROPHIES`).
- Hintergrundabfrage alle 30 min, Schalter „Nur im WLAN“ (aus = auch mobil, z. B. Tailscale).
- Widget: klein = letztes Match (Map, Stand, Rating, Ø davor), breit zusätzlich Formleiste der letzten 10 und erstes
  laufendes Ziel, immer mit „Stand …“.
- Teilen-Bild: Map, Datum, Ergebnis, K/D/A, ADR, HS, Rating, beste 3 Highlights, Spielername ja, Steam-ID nie.
- Clips nur in der Match-Ansicht (Daten aus `/api/v1/match`, kein neues Server-Feld). Aufnehmen bleibt Phase 5 (POST).
- ETag/304 für `/api/v1/summary` am Server.

## Kopplung

- Gleicher Ablauf wie im Browser (`docs/download-live.md`, Abschnitt Handy-Zugriff): PC erzeugt PIN und QR-Code
  `http://<IP>:<Port>/pair?pin=…`. Die App liest Adresse und PIN aus diesem Link, ein Code reicht für Browser und App.
- `POST /api/pair` mit Kopfzeile `X-CS2-Tracker: 1` und `{"pin": "…", "name": "Pixel 8", "client": "app"}`.
  Antwort `{"ok": true, "token": "…", "api": 1}`, zusätzlich das Cookie wie beim Browser. Ohne `"client": "app"`
  steht das Token nie im JSON (im Browser bleibt es HttpOnly).
- Danach jede Anfrage mit `Authorization: Bearer <Token>` (`LiveHandler._token()`: erst Bearer, dann Cookie).
  Rechte genau wie das Handy im Browser: alle GET außer `/api/lan` und `/api/clip-check`, jedes POST 403.
- Gerät in `lan_devices` mit `"client": "app"` (Dialog am PC zeigt die Art über `lan_state()`), gespeichert wie immer
  nur die Prüfsumme des Tokens. Entfernen am PC → 401, App soll dann neu koppeln lassen.
- WebView: `GET /` mit Bearer setzt das Cookie (wie bei jedem Öffnen durch ein Gerät), danach laufen `/api/data`,
  `/api/events`, `/replays`, `/maps`, `/clips` in der WebView ohne zweite Kopplung. Alternativ Cookie per `CookieManager`.
- Android lässt unverschlüsseltes HTTP nur mit `network_security_config` zu (für private Adressen freigeben).

## Schnittstelle `/api/v1` (`API_VERSION` = 1, nur lesend)

`/api/status` enthält `"api": API_VERSION`. Die App vergleicht und meldet „PC-Programm aktualisieren“, statt mit
unbekannten Feldern abzustürzen. Erste PC-Version mit `/api/v1`: 1.1.0. `MIN_PC_VERSION` in der App = 1.2.0
(Rundenuhr, Bombentimer, Kauf-Tipp in `/api/gsi`): Ist `app_version` aus `/api/status` älter, laufen Übersicht und
Matches weiter, die App zeigt einmal einen Hinweis (weggeklickt kommt er bis zu einem anderen Text nicht wieder) und
im Reiter Ingame eine Karte „PC-Programm zu alt“. Bei neuen Server-Feldern, die die App braucht: `APP_VERSION`
erhöhen und `MIN_PC_VERSION` mitziehen. `API_VERSION` nur bei inkompatiblen Änderungen erhöhen; neue Felder sind kein Grund.
Alle Felder können fehlen oder `null` sein (alte Matches ohne Demo behalten alte Daten).

### `GET /api/v1/summary`

Wird in `Live.refresh()` einmal gebaut (wie `/api/data`) und mit gzip ausgeliefert, wenn `Accept-Encoding` es erlaubt.
Mit 8 Test-Matches 8,6 KB statt 950 KB für `/api/data`.
Ab PC 1.3.0 mit `ETag` = `"<Start-Kennung>-<live_version>"` (`Live.boot`, zufällig pro Start, weil `version` nach
jedem Start wieder bei 1 beginnt). Gleiches `If-None-Match` → 304 ohne Inhalt. Ältere PC-Programme liefern immer
200; die App kommt mit beidem zurecht, deshalb bleibt `MIN_PC_VERSION` bei 1.2.0.

| Feld | Inhalt |
|---|---|
| `api`, `app_version`, `generated`, `live_version` | Version der Schnittstelle/des Programms, Stand der Daten (gleich wie `/api/data`) |
| `player`, `steamid`, `total` | Spieler, Anzahl Matches |
| `last` | letztes Match als Zeile (siehe unten) plus `prev_rating` (Schnitt der bis zu 10 davor, wie `lastCard()`), `prev_n`, `highlights` (beste 3, komplett) |
| `form` | letzte 10: `file`, `date`, `map`, `result`, `rounds_won`, `rounds_lost`, `rating` |
| `metrics` | pro `METRICS`-Schlüssel mit Daten: `label`, `fmt`, `higher`, `ref`, `min`, `unit`, `value`, `n`, `conf`, `score`, `quality` (good/meh/bad wie `quality()` im Dashboard), `trend` (besser/schlechter/gleich/null) |
| `metrics_window` | Anzahl Matches dahinter (letzte `OVERVIEW_WINDOW`, wie das Gesamtbild) |
| `goals` | wie `goals_list()` |
| `overview` | Gesamtbild des Coaches (`text`, `created`, `model`, `matches`, `until`, `goal`) oder `null` |
| `matches` | alle Matches als Zeile, neueste zuerst |

Zeile (`app_match_row()`): `file`, `date`, `map`, `mode` (wie `modeOf()`), `result`, `rounds_won`, `rounds_lost`,
`kills`, `deaths`, `assists`, `adr`, `hs` (Anteil 0–1), `rating`, `cs` (wie im Match), `coach`/`replay` (bool),
`clips` (Anzahl).

### `GET /api/v1/match?file=<file>`

Ein Match vollständig, genau wie in `/api/data` (Runden, Highlights, Coach-Bericht, Clip-Pfade relativ zum Server).
Unbekannt = 404 mit JSON.

### Live

Wie das Dashboard über `GET /api/events` (SSE). Ereignis `data` mit `version` → Zusammenfassung neu laden (ebenso
`status` direkt nach dem Verbinden, falls `version` ≠ `live_version` der gespeicherten Zusammenfassung). Für das
Ingame-HUD `GET /api/gsi` (Stand beim Öffnen, dazu `stale_s` = `GSI_STALE_S`) und danach SSE-Ereignis `gsi`
(`docs/gsi.md`). Uhr, Bombe und Kauf-Tipp stehen fertig im Snapshot (`clock`, `bomb_timer`, `buy`, siehe
`docs/gsi.md`), ebenso `here.anti_eco_weak`; die App zählt nur mit eigener Uhr ab dem Paket weiter (Alter `age`).

## App (`android/`)

- Kotlin mit Jetpack Compose (Material 3), Android Gradle Plugin 9 (Kotlin eingebaut), OkHttp, kotlinx.serialization,
  zxing-android-embedded für den QR-Scanner (ohne Google-Dienste). `compileSdk` 37.2 (Compose 1.13 verlangt
  mindestens 37.1), `targetSdk` 37, `minSdk` 26. App-Version `versionName` in `app/build.gradle.kts`, unabhängig von
  `APP_VERSION`.
- Aufbau: `data/` (`Models.kt` = Felder von `/api/v1`, alle optional; `Api.kt` = HTTP mit deutschen Fehlermeldungen,
  `parsePairLink()`; `Store.kt` = Adresse, Token, letzte Zusammenfassung als Datei), `AppModel.kt` (Zustand,
  eigener Rückwärts-Stapel `Screen`), `ui/` (ein Bildschirm pro Datei, `Format.kt` = Anzeige wie `fmt()`/`pct()`/
  `mapName()`/`relDay()` im Dashboard, `Theme.kt` = Farben aus `:root`).
- Bildschirme: Kopplung (QR oder Adresse + PIN; fragt ab Android 17 `ACCESS_LOCAL_NETWORK` an), Übersicht (letztes
  Match, Formkurve, Coach-Gesamtbild, Ziele, Kennzahlen), Ingame, Matches (Filter nach Map), Match (Kopf,
  Runden-Zeitstrahl mit Fakten wie `facts()` im Dashboard, Highlights, Scoreboard, Coach), Dashboard (WebView).
- **Live (`AppModel.startLive()`):** SSE-Verbindung nur, solange die App sichtbar ist (`LifecycleStartEffect`), im
  Hintergrund geschlossen (kein Akku; dort fragt nur `SyncWorker` selten nach). Abbruch → neu verbinden nach 1, 2, 4 … 15 s;
  401 → entkoppeln. Lese-Timeout 40 s (Server pingt alle 15 s). SSE selbst geparst (`SseParser`, kein okhttp-sse).
- **Benachrichtigungen (`SyncWorker.kt`, `Notify.kt`, `data/Changes.kt`, `ui/NotifyDialog.kt`):** Menü ⋮ →
  „Benachrichtigungen …“ (Standard aus). Erst beim Einschalten fragt die App ab Android 13 `POST_NOTIFICATIONS` an
  (zweimal abgelehnt: Hinweis und Knopf zu den Systemeinstellungen). Die periodische Abfrage mit WorkManager läuft,
  solange das Handy gekoppelt ist, auch mit Benachrichtigungen aus, weil das Widget den Stand braucht
  (`SYNC_MINUTES` = 30, Netz `UNMETERED` bei „Nur im WLAN“, sonst `CONNECTED`; `schedule()` beim Start des
  `AppModel`, Koppeln, Entkoppeln und Umschalten; entfernt dabei auch `neue-matches` des früheren Zwischenstands
  `UpdateWorker`). Gemeldet wird nur mit eingeschalteten Benachrichtigungen. Der Worker holt die
  Zusammenfassung mit `If-None-Match` (ETag in `Store`), speichert sie und vergleicht sie mit dem alten Stand
  (`changes()`: neue `file`, `coach` false → true, anderes `overview.created`, Ziel `läuft` → `erreicht`/`verfehlt`;
  ohne alten Stand oder bei anderer `steamid` nichts), speichert und frischt das Widget auf
  (`Background.summaryChanged()`). Die Texte kommen aus `noteTexts()` (testbar ohne Android): neues Match → „Neues
  Match: Mirage · Sieg 13:9“, K/D/A, ADR, HS, Rating, aufgeklappt das beste Highlight (`bestHighlight()`, nur für
  `summary.last`, die Zeilen in `matches` haben keine Highlights); ab 4 neuen Matches eine Sammelmeldung.
  Da App und Worker dieselbe Datei schreiben (`Store.LOCK`), meldet der Worker nichts, was die App schon geladen hat;
  bei 304 lädt die App die Datei neu, die der Worker inzwischen geschrieben haben kann. PC aus/nicht erreichbar →
  still beenden. 401 → einmal „Neu koppeln“ (`Store.unpairNotified`, beim Koppeln zurückgesetzt). Kanäle `match`,
  `coach`, `goal`, `pair`. Tippen öffnet das Match (`Notify.EXTRA_OPEN` = `match:<Datei>`), bei der Sammelmeldung die
  Liste (`matches`), sonst die Übersicht (`home`); dasselbe Extra nutzt das Widget (`singleTop`, `onNewIntent`,
  `AppModel.openFromIntent()`). „Test senden“ im Dialog prüft Berechtigung und Darstellung.
- **Ingame (`ui/IngameScreen.kt`)** wie der Dashboard-Reiter: Kopf mit Stand, Rundenuhr (Kaufzeit grün, ab 10 s rot),
  Bombentimer mit Balken und Stufe (ohne Kit / nur mit Kit / zu spät), Rundenverlauf; in der Kaufzeit zuerst Kaufen
  und Gegner, sonst zuerst „Du“; „Dieses Match“ mit Zielen und Schaden pro Runde (Richtwert ADR aus `metrics.adr.ref`
  der Zusammenfassung); Tipps; bei `gameover` Kurzbilanz. Todesorte (Radar) nur im Dashboard.
  - Läuft ein Match (neues `match`, Daten frisch), wechselt die App einmal aus Übersicht/Matches in den Reiter.
  - Bildschirm bleibt an, solange der Reiter offen ist und frische Daten da sind (`View.keepScreenOn`).
  - Vibration pro gelegter Bombe (Match + Runde) je Stufe einmal: gelegt (2 kurz), nur mit Kit (lang), zu spät (3).
    Abschaltbar im Reiter („Vibrieren beim Bombentimer“, `Store.vibrate`).
- **Widget „Letztes Match“ (`widget/TrackerWidget.kt`, Glance):** Map, Stand, Ergebnis, K/D/A, ADR, HS, Rating, Form
  der letzten 10 als Kästchen. Drei Größen (`SizeMode.Responsive`: 2×1 nur Map und Stand). Liest nur die gespeicherte
  Zusammenfassung, kein eigener Abruf (`updatePeriodMillis` 0); aufgefrischt von App und `SyncWorker`
  (`Background.summaryChanged()`). Tippen öffnet das Match. Abweichend von den Entscheidungen oben fehlen noch
  „Ø davor“ (klein) und das erste laufende Ziel (breit).
- **Teilen als Bild (`ui/ShareImage.kt`):** 1080 × 1350 mit `android.graphics` gezeichnet (kein Bildschirmfoto): Kopf wie
  in der App (`headStats()`, gemeinsam mit `MatchHead`), CS Rating, Runden-Zeitstrahl, beste 3 Highlights,
  Spielername. Datei `cache/share/match.png`, freigegeben über `FileProvider` (`${applicationId}.share`, nur dieser
  Ordner), dazu Text (`shareText()`) für Apps ohne Bilder. Knopf „Als Bild teilen“ unter dem Kopf des Matches.
- **Clips (`ui/ClipScreen.kt`, Media3):** Karte „Clips“ im Match (`clipList()`: Zusammenschnitt, dann Highlights und
  Runden nach Runde; Beschriftung wie `clip_label()`), Knopf „Clip“ bei Highlights mit Aufnahme. ExoPlayer mit
  `Authorization: Bearer` auf `/clips/<Dateiname>` (Pfad im Match relativ oder `file://`, darum nur der Dateiname;
  der Server spult per Range). Hintergrund hält an. `MainActivity` hat `configChanges` für Drehen: Clip, Replay in
  der WebView und Bildschirme laufen beim Querhalten weiter statt neu zu laden.
- Neu laden beim Öffnen und bei jeder Rückkehr in die App, dazu Wischen nach unten. Ohne Verbindung bleibt der letzte
  Stand sichtbar („Offline · Stand …“). 401 → Kopplung vergessen, zurück zur Kopplung.
- **Direkt-Link ins Dashboard:** `/#m=<Datei>&r=<Runde>&t=<Tick>` (`openDeepLink()` im Dashboard, nach dem ersten
  Laden der Daten): öffnet das Match, mit `r` das Replay ab der Runde (0-basiert), mit `t` ab dem Tick (Highlight).
  Danach wird der Hash entfernt, damit Neuladen nicht erneut öffnet.
- Bauen: Android-SDK (Plattform 37.2, Build-Tools), `local.properties` mit `sdk.dir=…` (nicht committen) oder
  `ANDROID_HOME`, dann `./gradlew assembleDebug` → `app/build/outputs/apk/debug/app-debug.apk`. Tests:
  `./gradlew testDebugUnitTest` (Vertrag gegen echte Server-Antworten, HTTP gegen MockWebServer, Formatierung,
  `ChangesTest` = Benachrichtigungen aus `summary.json` mit verändertem alten Stand, `UpdatesTest` = Clips und Kopfwerte).
- In der Cloud-Sitzung (02.12.2026): Maven Central antwortet bei vielen parallelen Downloads mit 429 →
  `--max-workers=1` und wiederholen. Kein KVM → kein Emulator. Bildschirm-Tests mit Robolectric/Roborazzi
  (Screenshots auf der JVM) gingen dort nicht: `nativeruntime-dist-compat` (Robolectric, groß) liefert Maven Central
  pro IP nur begrenzt („per-IP download limit“, dauerhaft 429). Lokal oder in GitHub Actions nachholen.

- GitHub Actions (`.github/workflows/android.yml`): bei jeder Änderung unter `android/` Tests und Debug-APK als
  Artefakt `cs2-tracker-android-debug` (Actions → Android → Lauf → Artifacts). Debug-signiert, zum Selbstinstallieren.

### Testdaten

`gsi.json` = `GET /api/gsi` im Rundenende nach `gsi_sim.py` und einer gelegten Bombe, ohne `setup` (Pfade) und ohne
`here` (persönliche Werte aus der echten Datenbank).
`app/src/test/resources/summary.json` und `match.json` stammen aus dem Live-Server mit den 8 simulierten Demos aus
`tests/gen_demos.py` (dazu ein Ziel „HS-Quote 45 %“ über `POST /api/goal`). Neu erzeugen, wenn sich `/api/v1` ändert:
Demos erzeugen, Tracker darauf laufen lassen, `start_live()`, beide Endpunkte abrufen.

## Geprüft

- `lan_tests()`/`app_summary_checks()` in `tests/run_tests.py` (siehe `tests/README.md`).
- Testserver mit 8 simulierten Demos: Größe der Antworten, Dashboard ohne JS-Fehler (`QUAL_MEH` jetzt aus
  `page_consts()`).
- Echtes Handy (Samsung A55, Android 17, WLAN, 02.12.2026) gegen Testserver mit den echten Daten des Nutzers
  (Startkonfiguration `live-app`: Port 8730, `config.json` als Kopie in `%TEMP%/cs2tracker-app`, künstlicher
  CS2-Ordner, Handy-Zugriff an; PIN über `POST /api/lan {"pair": true}`):
  - Kopplung von Hand: Android fragt „Geräte in der Nähe“, danach lädt die App über HTTP an die private IP → die
    Berechtigung reicht für einfaches HTTP ins LAN. Proton Pass bot an, die PIN als Passwort zu speichern → Feld jetzt
    `KeyboardType.Number` statt `NumberPassword`.
  - Ingame mit `gsi_sim.py` und von Hand gesendeten Paketen (Bombe 44 s gelegt): automatischer Wechsel in den Reiter,
    Rundenuhr, Kaufzeit-Reihenfolge, Kauf-Tipp/Gegner nachgerechnet, Bombentimer zählt, alle drei Vibrationen im
    System-Protokoll (`dumpsys vibrator_manager`: gelegt, nach 30 s „nur mit Kit“, 5 s später „zu spät“),
    `SCREEN_BRIGHT_WAKE_LOCK` für die App (`dumpsys power`), Kurzbilanz bei Spielende.
  - Hintergrund schließt die SSE-Verbindung, Rückkehr baut eine neue auf (`netstat`).
  - WebView: Dashboard öffnet ohne zweite Kopplung, Reiter Ingame zeigt dieselben Server-Werte, keine JS-Fehler im
    Logcat.
- Ungeprüft: QR-Scan, Tailscale, Ingame mit echtem CS2, Vibration bei stummgeschaltetem Handy
  auf anderen Geräten (Samsung vibrierte trotz Stumm).
- Phase 3 ungeprüft am Gerät: ob der Worker im Hintergrund ins LAN darf (Berechtigung „Geräte in der Nähe“ gilt laut
  Doku für die App, nicht nur im Vordergrund) und wie pünktlich er im Energiesparmodus läuft (Doze verschiebt
  WorkManager); Aussehen von Widget und Bild; Clip-Wiedergabe über WLAN.
