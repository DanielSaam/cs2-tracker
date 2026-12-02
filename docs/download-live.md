# Demo-Download und Live-Ansicht

## Demo-Download (`download_new_matches()`, vor `collect_demos()`)

- Lädt `steam_api64.dll` / `libsteam_api.so` aus `game/bin/...` per `ctypes`, `SteamAPI_InitFlat` mit
  `SteamAppId=730`, ISteamGameCoordinator über `SteamInternal_FindOrCreateUserInterface` und die vtable.
- GC-Anfrage 9141 (RecentUserGames, Account-ID) → Antwort 9139 (MatchList, Feld 4 = MatchInfo). Protobuf von Hand
  (`pb_*`), kein Paket. Auf GC-Hello (4006) kommt keine Begrüßung (4004), Abfrage klappt trotzdem (~5 s).
- Link im letzten Rundenstand (MatchInfo Feld 5, darin Feld 3): `http://replay<N>.valve.net/730/<id>_<reservation>.dem.bz2`.
  CS2 speichert als `match730_<id>_<reservation>_<N>.dem`. `.dem.info` = MatchInfo ohne Link (`dem_info()`, Byte für
  Byte mit CS2 verglichen). Stand (Feld 12) ist pro Team, nicht aus eigener Sicht. Die Map steht nicht drin.
- `auto_download` in `config.json` (None = einmal fragen, ohne Konsole nie), `--no-download`. Fehler (Steam aus, CS2
  läuft) brechen den Lauf nie ab. Steam-Bibliothek schreibt Debug-Zeilen auf stderr. `tasklist` antwortet in der
  Konsolen-Codepage → Bytes prüfen.
- **Steam startet CS2 nicht, solange ein Prozess lebt, der sich per steam_api als App 730 angemeldet hat** (auch nach
  `SteamAPI_Shutdown`). Deshalb Abruf im Live-Server nur per Unterprozess (`--download-only`, `startup_download()`).
- Test: Steam-Attrappe plus lokaler Server über `http_proxy` (echte Valve-Links bleiben erhalten).

## Live-Ansicht (`--serve`, `live.bat`/`.sh`, `serve()` → `start_live()`)

- Nach dem normalen Lauf `ThreadingHTTPServer` nur auf 127.0.0.1 (`live_port`, Standard 8730, sonst die nächsten 10).
  Unter Windows `allow_reuse_address` aus (sonst zwei Server auf einem Port).
- `GET /` = Vorlage mit `/*__LIVE__*/false` → `true` (Daten nicht eingebettet), `/api/data` (JSON aus
  `dashboard_payload()`, gzip ~4:1), `/api/status`, `/api/events` (SSE `status`/`data`/`coach`/`clip`),
  `/replays/*.js`, `/maps/*.png`, `/clips/*.mp4` (mit Range), `/api/clip-check`.
- **Verbindungslimit:** Browser erlauben 6 Verbindungen pro Server über alle Tabs. Jede SSE-Verbindung belegt eine
  dauerhaft; mit mehreren offenen Live-Tabs plus Videos luden Clips und sogar die Seite endlos, auch nach Neuladen
  (nachgestellt 01.12.2026 mit 6 Tabs). Darum trennt `liveConnect()` die SSE-Verbindung, sobald der Tab im
  Hintergrund ist (`visibilitychange`), und verbindet beim Zurückkehren neu; dabei werden verpasste Clip-/Coach-
  „läuft“-Zustände anhand des ersten `status` aufgeräumt.
- Videos: Firefox pausiert Video-Downloads bei genug Puffer (Vorschau mit `preload=metadata` sofort) und hält die
  Verbindung offen; `bytes=0-` lieferte die ganze Datei → jede Kachel blockierte eine Verbindung. Darum Range-Antworten
  höchstens `CLIP_CHUNK` (4 MB), danach schließt der Server (HTTP/1.0) und der Player fragt weiter. Gegencheck mit
  Firefox headless (eigenes Profil): ohne Grenze 2 dauerhafte Verbindungen pro Tab, mit Grenze nur die SSE.
- Ingame-Daten aus CS2 (`POST /api/gsi`, Ausnahme ohne Kopfzeile, nur mit Token): `docs/gsi.md`.
- POST `/api/check|backup|rebuild|config|overview|goal|clip|gsi-setup` nur mit Kopfzeile `X-CS2-Tracker: 1`, alle Anfragen nur
  mit Host 127.0.0.1/localhost (CSRF/DNS-Rebinding).
- Klasse `Live`: Hintergrund-Thread mit eigener DB-Verbindung, alle `LIVE_SCAN_S` Ordner prüfen (Datei
  ≥ `LIVE_SETTLE_S` unverändert), `analyze_new()` wie in `main()`, dann `dashboard.html` und Payload neu
  (`Live.refresh()`), Version hoch, Push. Fehlgeschlagene Demos in `failed` (einmal pro Lauf).
- Download mit `auto_download` nach dem Schließen von CS2 (`LIVE_AFTER_CS2_S`) und alle `LIVE_DOWNLOAD_S`, per
  „Jetzt prüfen“ auch ohne. Clip-Aufnahme wartet auf laufenden Abruf (`Live.dl_lock`); während `clip_active` kein
  Abruf, Schließen des Tools-CS2 zählt nicht als „CS2 geschlossen“.
- Hintergrund-Threads prüfen nach dem Warten `stop` (sonst durchsucht ein beendeter Test-Server noch einmal den
  Demo-Ordner und wertet Demos anderer Tests aus).
- Dashboard: `show()` baut Kopf/Filter neu (Auswahl bleibt), `liveInit()`, `liveLoad()` leert `sprayRefCache` und
  `window.__replays`. Startkonfiguration `live-voll` in `.claude/launch.json` (mit Steam-Abruf beim Start).

## Handy-Zugriff im WLAN (`lan_access`, Dialog „📱 Handy“)

- Aus per Standard. An: Server beim Start auf `0.0.0.0`; zur Laufzeit eingeschaltet startet `Live.lan_open()` einen
  zweiten `LiveServer` auf `0.0.0.0` (Windows erlaubt das neben `127.0.0.1` auf demselben Port, getestet 01.12.2026),
  sonst auf den einzelnen LAN-Adressen (Linux). Geht beides nicht: Hinweis „erst nach Neustart“.
- Sicherheit hängt nicht an der Bindung, sondern an `LiveHandler._who()`: Absender `127.0.0.1`/`::1` mit Host
  127.0.0.1/localhost = PC (darf alles, wie bisher). Jeder andere Absender nur bei `lan_access` und mit Host = IP-Adresse,
  Name ohne Punkt, `.local` oder `.ts.net` (`lan_host_ok()`, gegen DNS-Rebinding), sonst 403. Der PC über seine
  LAN-Adresse zählt als Gerät im LAN.
- Kopplung: PC erzeugt per `POST /api/lan {"pair": true}` eine 6-stellige PIN (`LAN_PIN_S` = 5 min, einmalig,
  `LAN_PIN_TRIES` = 5 Fehlversuche, dann verbraucht). QR-Code (`qr_svg()`, eigener Encoder: Byte-Modus, Stufe M,
  Version 1–10) enthält `http://<IP>:<Port>/pair?pin=…`; die Seite `/pair` (`PAIR_PAGE`) schickt die PIN sofort ab und
  löscht sie aus der Adresszeile. Erfolg: Cookie `cs2tracker_token` (`lan_cookie()`: HttpOnly, SameSite=Lax, 1 Jahr,
  bei jedem Öffnen von `/` erneuert), in `config.json` unter `lan_devices` nur SHA-256 des Tokens. Der Encoder wurde
  gegen OpenCVs `QRCodeDetector` geprüft (Versionen 1–10, bis 213 Byte); die Tests halten zwei Matrizen per
  Fingerabdruck fest.
- **Nicht Strict (01.12.2026, vom Nutzer gemeldet):** Mit `SameSite=Strict` landete ein gekoppeltes Handy nach dem
  QR-Scan auf der PIN-Seite: Wird die Seite aus einer anderen App geöffnet (Kamera, QR-Scanner, Messenger), zählt das
  als fremde Seite und Strict-Cookies fehlen. Lax schickt das Cookie bei normalem Seitenaufruf mit; POST bleibt über
  `LIVE_HEADER` geschützt und ist im LAN ohnehin gesperrt. Zusätzlich fragt `/pair` beim Laden `api/status` ab (von der
  eigenen Seite aus geht jedes Cookie mit) und springt bei 200 ins Dashboard; so kommen auch Handys mit altem
  Strict-Cookie ohne neue Kopplung rein. Bleibt es trotzdem bei der PIN: andere Adresse als beim Koppeln (Cookies gelten
  pro IP) oder der Scanner öffnet einen eigenen Browser ohne die Cookies des normalen Browsers.
- Gerät im LAN: ungekoppelt nur `/pair` und `POST /api/pair`, `/` leitet nach `/pair` um, alles andere 401. Gekoppelt
  alle GET außer `/api/lan` und `/api/clip-check`; **jedes andere POST 403** (nur lesend). Seite mit
  `/*__REMOTE__*/false` → `true`; im JS `CAN = LIVE && !REMOTE` für alle Knöpfe, die etwas auslösen.
- Android-App: Kopplung mit `"client": "app"` gibt das Token zusätzlich im JSON zurück, danach
  `Authorization: Bearer <Token>` statt Cookie (`_token()` nimmt beides). Gleiche Rechte wie der Browser am Handy.
  Details und `/api/v1/*`: `docs/android.md`.
- Entfernen (`{"remove": id}`) oder Ausschalten beendet offene SSE-Verbindungen der Geräte (Prüfung bei jedem Ereignis
  oder Ping). Das Dashboard am Handy geht bei 401 (Daten oder abgelehnte SSE) zurück nach `/pair`.
- Ohne aktive PIN zeigt der Dialog die Adresse als QR-Code (`qr_url`): gekoppelte Handys öffnen damit direkt das
  Dashboard, neue landen auf `/pair`.
- `last seen` der Geräte nur im Speicher. Ereignis `lan` (`{"paired": Name}`) aktualisiert den offenen Dialog am PC.
- Vorschau ohne Firewall-Dialog: `Live.lan_open` und `lan_ips` ersetzen und einen zweiten Server auf 127.0.0.1
  starten, dessen Handler eine LAN-Adresse als Absender meldet (wie `lan_tests()`), mit Kopie der `config.json`
  (`t.CONFIG_PATH` umbiegen: die `live-*`-Konfigurationen speichern sonst `live_port` in die echte Datei).
- Vom Nutzer mit echtem Handy im WLAN geprüft (01.12.2026): Firewall, Kopplung per QR-Code, erneutes Öffnen ohne PIN,
  Live-Verbindung. Ungeprüft: Linux mit LAN-Adressen einzeln.
