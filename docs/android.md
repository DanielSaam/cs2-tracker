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
| 1 | App-Gerüst, Kopplung per QR, Start, Match-Liste/-Detail, WebView, Offline-Cache (Room) | offen |
| 2 | Live per SSE, natives Ingame-HUD (Bombentimer mit Vibration, Bildschirm bleibt an) | offen |
| 3 | Benachrichtigungen (WorkManager), Widgets (Glance), Teilen als Bild, Clip-Player (Media3) | offen |
| 4 | Build in GitHub Actions, signierte APK in den Releases (eigener Tag, getrennt von `APP_VERSION`) | offen |
| 5 | optional: Fernsteuerung mit Freigabe pro Gerät, HTTPS mit Pinning, Wear OS, Play Store | offen |

Code der App später im Ordner `android/` (Gradle). UI-Texte Deutsch, Farben wie `:root` im Dashboard.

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
unbekannten Feldern abzustürzen. `API_VERSION` nur bei inkompatiblen Änderungen erhöhen; neue Felder sind kein Grund.
Alle Felder können fehlen oder `null` sein (alte Matches ohne Demo behalten alte Daten).

### `GET /api/v1/summary`

Wird in `Live.refresh()` einmal gebaut (wie `/api/data`) und mit gzip ausgeliefert, wenn `Accept-Encoding` es erlaubt.
Mit 8 Test-Matches 8,6 KB statt 950 KB für `/api/data`.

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

Wie das Dashboard über `GET /api/events` (SSE). Ereignis `data` mit `version` → Zusammenfassung neu laden. Für das
Ingame-HUD `GET /api/gsi` (Stand beim Öffnen) und danach SSE-Ereignis `gsi` (`docs/gsi.md`).

## Geprüft

- `lan_tests()`/`app_summary_checks()` in `tests/run_tests.py` (siehe `tests/README.md`).
- Testserver mit 8 simulierten Demos: Größe der Antworten, Dashboard ohne JS-Fehler (`QUAL_MEH` jetzt aus
  `page_consts()`).
- Ungeprüft: echte Demos, echtes Handy (kommt mit Phase 1).
