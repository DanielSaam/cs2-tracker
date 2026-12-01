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
- POST `/api/check|backup|rebuild|config|overview|goal|clip` nur mit Kopfzeile `X-CS2-Tracker: 1`, alle Anfragen nur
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
