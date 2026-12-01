# CS2-Tracker – Hinweise für Claude Code

Lokales Tool, das CS2-Demos des Nutzers auswertet und ein statisches Dashboard erzeugt.
Sprache für Code-Kommentare, UI-Texte, Konsolenausgaben und Commits: **Deutsch**.
Plattform des Nutzers: Windows (Python von python.org über `py`, kein MSYS2-Python verwenden).
Der Tracker soll auch unter Linux laufen: keine Windows-only-APIs ohne `sys.platform`-Weiche, Hinweistexte über
`START_CMD`, jedes `.bat` hat ein `.sh`-Gegenstück. Linux-Test über WSL (Ubuntu): Projekt nach `~` kopieren
(nicht in `/mnt/d` arbeiten, sonst kollidiert `.venv`), `./test.sh` und echte Demos über einen Link-Ordner.

## Aufbau

- `cs2tracker.py` – alles Python: Demos finden, mit `demoparser2` auswerten, SQLite, Dashboard bauen.
  - `analyze_demo()` liefert ein Dict pro Match (wird als JSON in `matches.data` gespeichert).
    Schlüssel mit `_` (`_walk`, `_replay`) werden in `main()` herausgenommen und separat gespeichert.
  - `DATA_VERSION`: bei neuen Stats erhöhen. Einträge älterer Versionen werden automatisch neu
    ausgewertet, solange die Demo existiert (`known_keys`). Matches ohne Demo behalten alte Daten,
    das Dashboard muss fehlende Felder also immer abfangen.
  - Rundenzuordnung über `round_officially_ended` (Fallback `round_end`), Warmup über
    `round_announce_match_start`. Teams pro Runde aus `parse_ticks(["team_num"])` am Rundenende (Seitenwechsel!).
  - Spieldatum aus `.dem.info` (Protobuf, Feld 2 = matchtime), sonst Dateidatum (`date_src`).
  - Karten-Hintergrund: echte Radar-Karten aus `game/csgo/pak01_dir.vpk` (`Vpk`, `radar_infos()`), einmalig als PNG
    nach `maps/` (Valves Bilder, nicht committen), gemerkt in `maps/radar.json` (auch Maps ohne Radar, neu bei
    geänderter VPK). Übersichtsdatei `resource/overviews/<map>.txt` (KeyValues, `parse_kv`): `pos_x`, `pos_y`,
    `scale`, `verticalsections` → `split` (Ebenengrenze, `ensure_levels()` überschreibt `LEVELS`). Bild
    `panorama/images/overheadmaps/<map>[_lower]_radar_psd.vtex_c`: alle Defuse-Radare Format 28 (BGRA8888), 1024²,
    eine Stufe, LZ4-Block hinter dem Ressourcen-Teil (`vtex_decode`). DXT5 (cs_italy u. a.) wird nicht gelesen.
    `box` = deckende Pixel (Alpha ≥ 100) als Ausschnitt; die `inset_*`-Werte der Übersicht passen nicht (Nuke 0,33).
    Dashboard: `radarFor()`/`drawRadar()`, Bildpixel = ((x − pos_x)/scale, (pos_y − y)/scale). Fehlt das Bild,
    Grundriss aus den Laufwegen (Tabelle `walk`) wie bisher.
  - 2D-Replay: `replays/<sha1>.js` (JSONP, lädt auch über `file://`), 4 Bilder/s. Ab Datenversion 23 pro Runde
    `hits` = [Tick, Opfer, Angreifer, Schaden, Kopf] (Schaden aus `hurt_damage()`, siehe Eigenheiten) und
    `blind` = [Tick, Spieler, Dauer in Ticks] (nur Lebende). Dashboard: Leben im Replay aus `hits` (genau, sofort),
    HP-Ring, Schadenszahlen, Treffer-Blitz, Blend-Schein, Laufspur (`RP_TRAIL_S`), Zeitlupe um eigene Kills/Tode
    (`rpSlowNow()`), Marker über dem Slider (`rpMarks()`, Klick = `RP_JUMP_LEAD_S` davor), Tasten N/P = Kill vor/zurück.
    Optionen Zeitlupe/Spuren in `localStorage` (`cs2_rp_opts`).
  - Demo-Download (`download_new_matches()`, vor `collect_demos()`): lädt `steam_api64.dll` / `libsteam_api.so` aus
    `game/bin/...` des CS2-Ordners per `ctypes`, `SteamAPI_InitFlat` mit `SteamAppId=730`, ISteamGameCoordinator über
    `SteamInternal_FindOrCreateUserInterface` und die vtable. GC-Anfrage 9141 (RecentUserGames, Account-ID) → Antwort
    9139 (MatchList, Feld 4 = MatchInfo). Protobuf von Hand (`pb_*`), kein Paket. `auto_download` in `config.json`
    (None = einmal fragen, ohne Konsole nie), `--no-download`. Fehler (Steam aus, CS2 läuft) brechen den Lauf nie ab.
  - Live-Ansicht (`--serve`, `live.bat`/`.sh`, `serve()` → `start_live()`): nach dem normalen Lauf ein
    `ThreadingHTTPServer` nur auf 127.0.0.1 (`live_port`, Standard 8730, sonst die nächsten 10). `GET /` = Vorlage mit
    `/*__LIVE__*/false` → `true` (Daten nicht eingebettet), `/api/data` (fertiges JSON aus `dashboard_payload()`, Bilder
    unter `maps/`), `/api/status`, `/api/events` (Server-Sent Events `status`/`data`), `/replays/*.js`, `/maps/*.png`.
    POST `/api/check|backup|rebuild|config` nur mit Kopfzeile `X-CS2-Tracker: 1`, alle Anfragen nur mit Host
    127.0.0.1/localhost (CSRF/DNS-Rebinding). Klasse `Live`: Hintergrund-Thread mit eigener DB-Verbindung, alle
    `LIVE_SCAN_S` Ordner prüfen (Datei ≥ `LIVE_SETTLE_S` unverändert), `analyze_new()` wie in `main()`, danach
    `dashboard.html` und Payload neu, Version hoch, Push. Fehlgeschlagene Demos in `failed` (nur einmal pro Lauf).
    Download nur per `--download-only` im eigenen Prozess (Steam-Sitzung endet sicher), mit `auto_download` nach dem
    Schließen von CS2 (`LIVE_AFTER_CS2_S`) und alle `LIVE_DOWNLOAD_S`, per „Jetzt prüfen“ auch ohne. Unter Windows
    `allow_reuse_address` aus (sonst zwei Server auf einem Port). Geprüft mit echten Daten im Browser (Radar, Replay,
    echter Steam-Abruf im Unterprozess). Dashboard: `show()` baut Kopf/Filter neu (Auswahl bleibt), `liveInit()`,
    `liveLoad()` leert `sprayRefCache` und `window.__replays`.
  - KI-Coach (`coach_*`, Tabelle `coach` pro demo_key/steamid): `coach_facts()` baut ein Fakten-Paket (Werte mit
    „Schnitt“ der `COACH_BASE_N` Matches davor und der Map, Tode/Utility/Wirtschaft, auffällige Runden 1-basiert,
    `highlights.r` ist 0-basiert), `coach_chat()` ruft `<coach_url>/chat/completions` (OpenAI-Format, Ollama/llama.cpp/
    LM Studio), `coach_unchecked()` prüft jede Zahl der Antwort gegen die Fakten (Komma/Punkt, Tausenderpunkt,
    Rundung, ganze Zahlen ≤ `COACH_SMALL` frei) → einmal nachfragen, Rest als `unchecked` speichern. Das Modell soll
    nie rechnen. `reasoning_effort: "none"` (`coach_reasoning`) ist Pflicht für Gemma 4: mit Denk-Modus > 5 min,
    ohne ~10 s pro Bericht (geprüft 30.11.2026, gemma4-32k = Gemma 4 26B-A4B Q4_K_M, 18,5 GB, RTX 4080 Super 16 GB,
    teilweise auf der CPU, 45 Token/s). Gibt ein Server 400 zurück, wird ohne `reasoning_effort` wiederholt.
    Live: eigener Thread `coach_run()`, automatisch für neue Matches (`coach_auto`), bei laufendem CS2 in `coach_wait`
    bis zum Schließen. Event `coach` (running/done/error), Dashboard `coachCard()`/`coachHtml()` (kleines Markdown,
    „Runde N“ → Replay). `--coach [Demo]` für die Konsole, `CS2_DEBUG=1` zeigt das Fakten-Paket.
  - Gesamtbild und Ziele (`overview_*`, `METRICS`, Tabellen `coach_overview` und `goals`): Python wählt die
    Schwächen, nicht das Modell. `METRICS` = Kennzahl mit Richtwert, Mindestmenge und Richtung, einzige Quelle: `tips()` im
    Dashboard liest Richtwert/Mindestmenge über `REF(k)`/`MIN(k)` (Regeln ohne Kennzahl wie Abend-Form, Distanz, Seiten
    stehen nur dort). `metric_values()` nimmt Werte und Mengen aus `coach_stats()` (rechnet wie `agg()`). Bewertung = relativer Abstand
    zum Richtwert × min(1, Menge/Mindestmenge). Zeitraum letzte `OVERVIEW_WINDOW` = 30, Trend gegen die 30 davor,
    sonst neuere gegen ältere Hälfte (ab 2 × `OVERVIEW_TREND_MIN`), kleine Änderungen (`TREND_MIN`) = „gleich“.
    Ziel-Vorschlag = halber Weg zum Richtwert (Richtung Richtwert gerundet), Ziele zählen Matches mit `date` > `start`.
    Live: `overview_due()` nach `OVERVIEW_EVERY` neuen Matches, Auftrag `OVERVIEW_JOB` im Coach-Thread,
    POST `/api/overview`, `/api/goal` (anlegen, `{"delete": id}`). Dashboard `overviewCard()`/`bindOverview()` oben
    im Reiter Übersicht, unabhängig von den Filtern. Mit Gemma geprüft (30.11.2026): 25 s kalt, 6 s mit geladenem Modell.
  - Clips (`clip_*`, `Obs`, `Netcon`, `ClipSession`, Ordner `clips/`, nicht committen): echte Spielszenen. CS2 spielt
    die Demo ab, OBS nimmt auf. Steuerung von CS2 über die VConsole (Port `NETCON_PORT` = 29000, Pakete `CMND`/`PRNT`,
    `vcon_chunk()`), die gibt es nur im Tools-Modus (`-tools`, braucht das kostenlose DLC „Counter-Strike 2 Workshop
    Tools“, `cs2_tools_installed()` = `game/bin/win64/tools/hammer.dll`). Die alte Option `-netconport` öffnet in CS2
    keinen Port mehr (geprüft 01.12.2026), `-vconsole` ohne `-tools` auch nicht. Der VConsole-Port hört auf 0.0.0.0.
    Paketkopf: Typ (4), Version (2), **Länge (4)**, Handle (2), big-endian. Beim Verbinden kommt `CVRB` (alle
    Konsolenvariablen, ~750 KB), mit 2-Byte-Länge geriete man aus dem Takt (so in CS2RemoteConsole). PRNT: Text ab
    Byte 28 des Inhalts. Gepufferte alte Ausgabe kommt oft erst nach dem nächsten Befehl → vor `playdemo` `ping()`.
    Echte Ausgabe: fertig geladen = `ChangeGameUIState: CSGO_GAME_UI_STATE_LOADINGSCREEN -> CSGO_GAME_UI_STATE_INGAME`
    (8–47 s), Sprung = `Demo Skipping finished at tick N` (Demo-Tick = Parser-Tick). `spec_mode 2` = Ego (4 = frei),
    `demoui` blendet die Steuerleiste aus. **Kamera:** Nach jedem Sprung wählt CS2 beim Fortsetzen selbst einen Spieler
    (`Added TrueView prediction for player slot N (<Name>)`, Namen HTML-maskiert: `-&gt;danzn&lt;-`). `spec_player`
    (Name mit/ohne Anführungszeichen oder Nummer) wirkte nur manchmal, nach bis zu 11 s, und wurde von dieser Wahl
    überschrieben → die Highlights begannen beim Gegner (vom Nutzer bemerkt). `clip_camera()`: erst die Wahl von CS2
    abwarten, dann `spec_next`, bis die zuletzt gemeldete Kamera der eigene Name ist (~0,5 s), sonst Abbruch mit
    Fehler statt Clip aus fremder Sicht. Bilder zum Prüfen:
    OBS `GetSourceScreenshot` (nur bei laufender Demo). **CS2 zeichnet im Tools-Modus nur mit Fokus**: ohne Fokus,
    minimiert oder verdeckt bleibt die Spielaufnahme auf dem letzten Bild stehen (Demo läuft trotzdem weiter), auch
    mit `engine_no_focus_sleep 0` und „immer im Vordergrund“. → `cs2_window()` holt CS2 nach vorne (Alt-Tastendruck
    + `SetForegroundWindow`, sonst lässt Windows das nicht zu), `clip_sleep()` hält es während der Aufnahme vorne,
    `ClipSession` gibt den Fokus am Ende zurück. Während einer Aufnahme kann man den PC also nicht nebenbei nutzen.
    Ohne Fokus verarbeitet CS2 auch keine Konsolenbefehle (Echo bleibt aus). Beenden: `ClipSession.close()` schließt
    **zuerst OBS** (mit eingehängter Spielaufnahme brauchte `quit` bis zu 2 min oder hing, ohne 3–5 s), dann `quit`
    mit CS2 im Vordergrund bis `CS2_QUIT_S`, sonst hart beenden und warten, bis der Prozess weg ist (sonst hält der
    Live-Server das Tools-CS2 für ein Spiel und fragt danach bei Steam), zuletzt Fokus zurück. **Steam startet CS2 nicht, solange ein Prozess lebt, der sich
    per steam_api als App 730 angemeldet hat** (auch nach `SteamAPI_Shutdown`, geprüft 01.12.2026). Deshalb holt der
    Live-Server auch beim Start nur per Unterprozess (`startup_download()`), eine Aufnahme wartet auf einen laufenden
    Abruf (`Live.dl_lock`), und während einer Aufnahme (`clip_active`) gibt es keinen Abruf und das Schließen des
    Tools-CS2 zählt nicht als „CS2 geschlossen“. Startet CS2 nicht, meldet `cs2_netcon()` das nach `CS2_LAUNCH_S`.
    `obs_fit()` passt die Fläche an die Fenstergröße an (Tools-Modus 1280x720, eigene Einstellungen in
    `cfg/cs2_video_tools.txt`), `capture_cursor` aus. OBS über obs-websocket 5
    (`WebSocket`/`Obs`, ohne Paket, Anmeldung SHA-256): `obs_websocket_settings()` schaltet den Server in der
    OBS-Konfiguration ein (nur bei geschlossenem OBS), `obs_connect()` startet OBS minimiert, `obs_prepare()` legt ein
    eigenes Profil und eine Szenensammlung „CS2-Tracker“ an (60 fps, MP4, Spielaufnahme `CLIP_WINDOW` mit Spielton,
    Desktop/Mikro stumm), `obs_restore()` schaltet zurück. OBS schaltet Profile verzögert um → `obs_switch()` wartet.
    Direkt nach dem Start antwortet OBS mit 207 (`Obs.ready()`). Eigenheiten von OBS 33.0.3 (geprüft 01.12.2026):
    im einfachen Ausgabemodus startet eine Aufnahme mit eigenem Encoder („Small“/„HQ“, auch x264) nicht, mit „wie
    Stream“ lässt sie sich nicht pausieren → erweiterter Modus mit `OBS_ENCODER` (NVENC, Standard 10 Mbit/s CBR);
    Ausgabemodus/Encoder gelten erst nach dem Laden des Profils (`obs_prepare()` lädt bei Änderung neu).
    `StartRecord`/`PauseRecord`/`StopRecord` melden auch dann Erfolg, wenn nichts passiert → `obs_recording()` fragt
    `GetRecordStatus` ab. `StopRecord` auf eine pausierte Aufnahme hebt nur die Pause auf und die Ausgabe hängt →
    nach dem letzten Abschnitt nie pausieren. Die Datei ist nach dem Stopp kurz gesperrt (`os.replace` wiederholen).
    Nach hartem Beenden fragt OBS beim Start nach dem abgesicherten Modus (ohne Fernsteuerung, wartet auf Klick,
    `--disable-shutdown-check` hilft nicht) → vor dem Start alte Marker `obs-studio/.sentinel/run_*` löschen.
    Aufnahme (`clip_record()`):
    playdemo, auf `DEMO_READY` warten, pro Abschnitt `demo_gototick` (`CLIP_SETTLE_S` früher), `demo_resume`,
    `clip_camera()`, Rest von `CLIP_SETTLE_S` abwarten, `Start`/`ResumeRecord`, warten, `PauseRecord` (nicht nach dem
    letzten), am Ende `StopRecord`; bei Abbruch erst fortsetzen, dann stoppen und verwerfen. Drei Clip-Arten (`kind`,
    `clip_kind_ok()`, `clip_path()`, `clip_label()`): Zahl = ganze Runde (`_rNN.mp4`), `"h<Runde>"` = nur das Highlight
    der Runde, `t0`…`t1` wie im 2D-Replay (`_hNN.mp4`), `"reel"` = alle Highlights hintereinander (`_reel.mp4`). In der
    Datei ist die Runde 1-basiert, in `m.clips` (`r4`, `h4`, `reel`) 0-basiert wie im Dashboard.
    Live: `/api/clip` {file, kind}, Thread `clip_run()`, Event `clip` (queued/running/done/error), `/clips/*.mp4` mit
    Range. Dashboard: `clipBtn()` (🎬 an jeder Runde = ganze Runde, 🎬 in „Highlights in diesem Match“ = Highlight,
    „Alle Highlights“ im Runden-Kopf), `clipKindOf()` liest die Art aus data-Attributen, `openClip()`. Reiter „Clips“
    (`renderClips()`, folgt den Filtern): alle Clips als Kacheln (`clipTile()`, Vorschau = Video ab 1 s, beim
    Darüberfahren stumm abspielen, Abzeichen nach Art des Highlights), Filter Highlights/Ganze Runden/Zusammenschnitte,
    Sortierung neueste/beste; live darunter `renderClipTodo()` = beste `CLIP_TODO_N` Highlights ohne Highlight-Clip
    mit „Aufnehmen“ (nimmt nur das Highlight auf). Echt geprüft: Mirage-4K 17,97 s = t1 − t0, CS2/OBS nach 4 s zu.
    Geprüft mit echtem OBS 33.0.3 und CS2 im Tools-Modus (01.12.2026, Cobblestone): alle 3 Highlights (24,3 s =
    Summe t0…t1), jeder Anfang aus eigener Sicht (Waffe passt zu den Highlight-Daten), OBS selbst gestartet und
    wieder beendet. Attrappen in `run_tests.py` bilden OBS- und CS2-Eigenheiten oben nach (Kamera-Wahl nach dem Sprung,
    HTML-maskierte Namen). Echter Ablauf über die Live-Ansicht mit Steam-Abruf beim Start (Startkonfiguration
    `live-voll` in `.claude/launch.json`): Runden-Clips Cobblestone 5, Mirage 12, Cache 16 aus eigener Sicht, CS2 und
    OBS danach geschlossen, kein Abruf ausgelöst. Ungeprüft: Linux.
    Hintergrund-Threads des Live-Servers prüfen nach dem Warten `stop` (sonst durchsucht ein beendeter Test-Server
    noch einmal den Demo-Ordner und wertet Demos anderer Tests aus).
    Testbefehle wie `help` nicht über die VConsole schicken (CS2 hing einmal danach, Ursache unklar).
- `dashboard_template.html` – komplettes Dashboard (HTML/CSS/Vanilla-JS, Canvas, keine Libraries).
  Python ersetzt in `render_page()` `/*__CONST__*/null` durch `page_consts()` (Richtwerte/Mindestmengen aus `METRICS`,
  `ALONE_M`, `OVERPEEK_S`, `SESSION_GAP_H`, `LATE_FROM`, `RANK_PREMIER`, `OVERVIEW_MIN`, schon beim Laden nötig, z. B.
  für `WEEK_METRICS`) und statisch `/*__DATA__*/null` durch die Daten → `dashboard.html`. Diese Werte nie im JS
  eintragen. Live: Seite ohne Daten, `/api/data` gzip-gepackt (~4:1); `Live.refresh()` baut die Daten einmal und schreibt
  daraus auch `dashboard.html`.
  Reiter (`TABS`, `curTab`, Hash in der URL): Alle Reiter werden gerendert, inaktive per CSS versteckt, damit die
  Event-Handler bestehen bleiben. Reiterwechsel ruft `render()` neu auf, weil Canvas-Grafiken ihre Breite nur sichtbar messen.
  Neue Karten in den passenden `<div class="tab" data-tab="…">` einhängen.
  Stil „Taktik-HUD“: Farben nur über die CSS-Variablen in `:root` (`--t` Gold = Akzent, `--ct` Blau, `--good/--meh/--bad`),
  Überschriften, Reiter, Kachel-Zahlen in `--hud` (Bahnschrift, unter Linux Ersatzschriften). Kacheln mit METRICS-Schlüssel
  werden über `quality()` gegen den Richtwert eingefärbt (`QUAL_MEH` = Anzeige-Toleranz), `formStrip()` = letzte 10
  Matches, Highlights farbig nach Art (Ace/4K/Clutch/3K). Farbe pro Reiter über `--sec` (`[data-tab=…]`), eigene
  SVG-Icons in `ICONS` (`ico()`, Kartentitel automatisch über `H2_ICONS`/`decorateTitles()`), `#bgArt` = Radar der
  gewählten bzw. meistgespielten Map als Hintergrund rechts (`setBgArt()`, nur wenn das Bild unter `maps/` lädt).
  Kacheln mit Mini-Verlauf (`sparkSvg()`, letzte 10 Werte aus `perMatch`), CS Rating mit Fortschritt zur nächsten Stufe
  (`csNextTier()`, Rekord über alle Matches), Verlauf mit Stufen-Bändern bei „CS Rating“. Map-Farben in `MAP_COLORS`
  (`mapColor()`, unbekannte Maps aus dem Namen), Match-Zeilen mit Ergebnis-Streifen und Mini-Radar (`mapThumb()`),
  Maps als Kacheln (`mapCard()`, Klick setzt/löscht den Map-Filter).
  Reiter „Trophäen“ (nur Dashboard, über alle Matches, unabhängig vom Filter): `TROPHIES` (Gruppen `TROPHY_GROUPS`,
  `f(m)` = in einem Match erreicht, `sum`+`goal` = Summe, `streak` = Siege am Stück) und `RECORDS`, `trophyScan()`
  geht die Matches zeitlich durch (Trophäe gehört dem ersten Match). Schwellen vergleichen den angezeigten, gerundeten
  Wert (Rating 1,50 = `fmt`). Clutches und Spezial-Kills aus den Highlights (Titel „Clutch 1vN“, Tags). Live:
  `trophyState()` vor/nach `liveLoad()`, `trophyNews()` → Hinweis. Geprüft 30.11.2026 mit 10 echten Matches: alle
  freigeschalteten Trophäen und Rekorde mit Python aus der DB nachgerechnet, gleiche Matches.
  Match-Fenster: Kopf `.mhead` (Radar, Map-Farbe, großes Ergebnis, Runden pro Seite T/CT), Runden-Zeitstrahl mit
  Seitenfarbe, Icons für Ausgang (`o`) und gelegte Bombe (`pl`), Highlight-Runden leuchten (Klasse `rhl`, nicht `hl` –
  die gehört der Highlight-Liste). Spieler-Profil im Kopf (`profileHtml()`, über alle Matches): Lieblingswaffe,
  meistgespielte/beste Map, stärkere Seite, Spielstil aus `STYLE_RULES` (Anzeige-Regeln, erst ab 100 Runden).
  Bewegung: `animNext` ("data" bei Laden/Filter, "tab" bei Reiterwechsel, sonst keine), `playAnim()` (Hochzählen per
  `countUp()`, Kacheln/Form einblenden, Reiter einschieben), Hover-Anheben; alles aus bei `prefers-reduced-motion`.
- `start.bat` – legt `.venv` über den `py`-Starter an, installiert `demoparser2`, startet den Tracker.
  `start.sh` macht dasselbe unter Linux (`.venv-linux`, falls schon eine Windows-`.venv` im Ordner liegt).
  `.gitattributes` erzwingt LF für `.sh` und CRLF für `.bat`; `.sh` sind in Git ausführbar (`git update-index --chmod=+x`).
- `reset.bat` → `start.bat --reset` (Rückfrage, leert DB und `replays/`).
- Sicherung (`make_backup()`, `restore_backup()`): ZIP in `backups/` mit `cs2stats.db` (über `con.backup()`, konsistent
  bei offener DB), `replays/*` und `info.json` (Datum, Grund, `DATA_VERSION`, Anzahl Matches). `backup.bat`/`.sh` =
  `--backup`, `restore.bat`/`.sh` = `--restore [zip]` (Auswahl, Rückfrage, vorher Sicherung des aktuellen Stands, danach
  nur Dashboard, keine Auswertung). Automatisch (`auto_backup()`) vor `--reset`, `--rebuild` und bevor Einträge einer
  älteren Datenversion überschrieben werden (`overwritten_keys()`, pro Version nur einmal). Automatische werden auf
  `BACKUP_KEEP` = 5 gekürzt, `_manuell` nie. Das Dashboard kann nicht sichern (statisch, kennt `walk`/`skipped` nicht).
- `tests/` – Attrappe von `demoparser2`, Generator für simulierte Demos und Regressionstest `run_tests.py`
  (`test.bat`, ~100 s, siehe `tests/README.md`).

Optionen: `--rebuild`, `--reset`, `--only-dashboard`, `--choose-player`, `--no-open`, `--serve`, `--coach [Demo]`, `--coach-overview`, Debug mit `CS2_DEBUG=1`.

## Arbeitsweise

- Nach jeder Änderung `tests/run_tests.py` laufen lassen. Neue Stats dort mit einer Summen- oder Rohdaten-Prüfung
  absichern, neue Tick-Props/Events auch in der Attrappe (`tests/demoparser2.py`, `tests/gen_demos.py`) nachbilden.
- Danach mit echten Demos des Nutzers prüfen (CS2-Ordner `...\Counter-Strike Global Offensive\game\csgo\replays`),
  am besten mit einer unabhängigen Nachrechnung aus den Rohdaten.
- Zahlen gegen Rohdaten gegenprüfen (Kills, Treffer, Runden), nicht nur „läuft ohne Fehler“.
- Dashboard nach Änderungen im Browser ansehen und auf JS-Fehler prüfen.
- Persönliches nie committen: `config.json`, `cs2stats.db`, `dashboard.html`, `replays/`, `maps/`, `clips/` (siehe `.gitignore`).

## Diagnose

`diagnose.py` / `diagnose.bat [demo]` prüft an einer echten Demo, ob alle erwarteten Event-Felder und
Tick-Props vorhanden und gefüllt sind, zeigt die Z-Verteilung für `LEVELS` und gibt einen
`demo_gototick`-Befehl zum manuellen Prüfen aus. Ausgabe auch in `diagnose.txt` (nicht committen).
`diagnose_download.py` / `.bat` / `.sh [--raw]` fragt die letzten Matches bei Steam ab und prüft die Links ohne
Download. `--raw` zeigt die GC-Antwort als Feldbaum. Ausgabe auch in `diagnose_download.txt` (nicht committen).

`cheat_check.py [Anzahl|Demos]` (Prototyp „Cheat-Detektor“, noch nicht im Dashboard): wertet alle Spieler aus
(Verfolgen durch Wände, Reaktion, Kills ohne Sicht), vergleicht per Perzentil, listet Momente mit `demo_gototick`.
Ausgabe auch in `cheat_check.txt` (nicht committen). Erkenntnisse (30.11.2026, 10 echte Demos):
`approximate_spotted_by` ist einseitig und lückenhaft (Gegner trifft 3x, ist für ihn aber „unsichtbar“; ~20 % aller
Kills ohne vorherige Sichtbarkeit) → Sichtkontakt in beide Richtungen plus Treffer ±1 s werten. Verfolgung in Metern
am Ziel messen (bei 70 m sind 3° schon 3,5 m), Verfolgung beim Tod beenden, stehende Gegner nicht werten (Vorzielen).
Vorzielen aussortieren: erklärt ein fester Punkt auf dem Weg des Gegners (bis `PREAIM_AFTER_S` danach) den Blick bis auf
`PREAIM_MARGIN` so gut wie der Gegner selbst, war es Vorzielen. Kalibriert am einzigen starken Fall (wEEEEEzY → Mike-C,
Anubis, Blick 1,0° zum Gegner / 1,6° zum festen Punkt), den der Nutzer im Spiel als normales Vorzielen bestätigt hat.
Danach 0 Verfolgungen in 100 Spieler-Matches. Ob echte Wallhacks erkannt werden, ist ohne Cheater-Demo ungeprüft.

## Offene Punkte (mit echten Demos noch nicht geprüft)

- Ebenen mit echten Demos: Die Grenzen (Nuke −495, Vertigo 11700, Train −50) stehen so in Valves Übersichtsdateien,
  die unteren Radar-Bilder wurden aber noch nicht mit einer Nuke-/Vertigo-/Train-Demo im Dashboard angesehen.
- `.dem.info`: matchtime aus Feld 2 wird gelesen, ob das Datum stimmt, muss der Nutzer bestätigen.
- Match-Art FACEIT (`match_mode()`): Erkennung über „faceit“ im `server_name` des Headers oder im Dateipfad ist mit
  echten FACEIT-Demos noch nicht geprüft. `diagnose.py` gibt den `server_name` aus. Premier wurde mit 9 echten Demos
  bestätigt (Valve-Servername „Valve Counter-Strike 2 …“, `rank_type_id` 11); Competitive/Wingman nur mit der Attrappe.

Mit echten Demos bestätigt (Diagnose 29.11.2026, de_mirage): Grund-Stats, Spielerauswahl,
Heatmap-Grundriss, Treffer-Zuordnung (Treffer werden unabhängig vom Waffennamen dem Schuss zugeordnet,
weil CS2 Waffen beim Schuss und Treffer unterschiedlich benennt), alle genutzten Event-Felder
(`user_velocity_X/Y` stimmt mit der Positionsdifferenz überein, `attacker_/user_X/Y/Z`, alle Kill-Flags,
Granaten mit `x/y/z`/`entityid`, Bomben-Events mit Position), Tick-Props `yaw`, `health`, `team_num`.

`demo_gototick <tick>` landet in CS2 an der Parser-Tick-Position (vom Nutzer bestätigt 01.12.2026).

Eigenheiten echter Demos:
- `round_officially_ended` kommt pro Runde doppelt mit gleichem Tick → Grenzen immer deduplizieren.
- `player_death` liefert zusätzlich `distance` (Meter, deckt sich mit `duel_bucket()`), `attacker_name`, `user_name`, `assister_X/Y/Z`.
- `player_blind` hat denselben Tick und dieselbe `entityid` wie `flashbang_detonate`. `entityid` wird über Runden
  wiederverwendet, deshalb über (Tick, entityid) zuordnen. Tote Spieler (Zuschauer) werden auch „geblendet“,
  deshalb über `health` filtern. Die Dauer ist zweigeteilt (unter 0,8 s / 2–5 s), wirksam = ab 1 s (`FLASH_MIN_S`).
  Der Flash-Assist des Spiels (`assistedflash`) zählt auch Kills kurz nach Ablauf von `blind_duration`.
- `.dem.gz`/`.bz2`: Temp-Datei aus `mkstemp()` muss geschlossen werden, sonst bleibt sie unter Windows gesperrt.
- Wirtschaft: `current_equip_value` bei `buytime_ended` (20 s nach `round_freeze_end`) ist stabil und enthält
  auch behaltene Waffen. Messpunkt über den Rundenstart zuordnen, nicht über `round_of(buytime_ended)`.
  Schwellen pro Team-Schnitt: Eco < 2000, Halb < 4000, sonst voll; Pistole = erste Runde einer Hälfte ≤ 1200.
- `active_weapon_name` (Anzeigename wie „AK-47“) ist am Todes-Tick des Opfers schon leer → einen Tick vorher
  lesen. Messer heißen uneinheitlich (`knife_t`, Skin-Namen) → `weapon_group()` fasst Messer und Granaten zusammen.
- Crosshair Placement: Sichtbarkeit aus der Tick-Prop `approximate_spotted_by` (Liste der SteamIDs, die den
  Spieler sehen; vom Spiel berechnet). Augen- und Kopfhöhe 64 Units stehend, 46 geduckt (`duck_amount`);
  mit One-Tap-Headshots geprüft (Median −0,1°). `pitch` positiv = nach unten. Spray-Headshots liegen ~7 Units
  tiefer (Rückstoß), deshalb nie mit allen Headshots kalibrieren. Rund 20 % der Kills haben keinen Sichtkontakt
  davor (Smoke, Wallbang, nur teilweise sichtbar, Markierung erst im Kill-Tick) – das ist so gewollt.
  Abfrage alle 2 Ticks im Rundenfenster dauert ~2 s pro Match (Attrappe deutlich langsamer).
- Rundenausgang (`round_outcome()`, Felder `o` und `pl` in `rounds_detail`, ab Datenversion 21): `round_end.reason`
  kommt in echten Demos als Text: `bomb_exploded`, `bomb_defused`, `t_killed`, `ct_killed`, `time_ran_out`
  (`target_saved` und Zahlencodes als Rückfall) → explode/defuse/elim/time. `pl` = `bomb_planted` in der Runde.
  Geprüft 30.11.2026 mit 10 echten Demos: alle 211 Runden (176 elim, 27 defuse, 7 explode, 1 time) und alle
  gelegten Bomben stimmen mit den Events überein, Runden pro Seite = `t_won`/`ct_won`.
- `player_hurt.dmg_health` ist bei ~25 % der Treffer um 1 zu klein (abgerundet), `health` (Rest-Leben danach) stimmt
  mit der Tick-Prop überein. Geprüft 01.12.2026 mit 11 echten Demos: Leben aus `health`-Differenzen = Tick-Prop in
  allen 416.189 Replay-Bildern (mit `dmg_health` nur 91 %). Ab Datenversion 24 rechnet aller Schaden (ADR, Utility,
  Scoreboard, Replay) über `hurt_damage()` = Rest-Leben vorher − `health`. Mit 11 echten Demos unabhängig
  nachgerechnet (Teams über `team_num`): gleich. Eigener Schaden ändert sich um −10 bis +9 pro Match, weniger dann,
  wenn Mitspieler vorher getroffen haben (deren Treffer zählen 1 mehr, der Kill-Treffer nur noch das echte Rest-Leben).
  `hitgroup` kommt als Text (`head`, `chest`, `stomach`, `generic`, …).
- Highlights (`find_highlights()`, `SPECIAL_KILLS`): Ab Datenversion 25 zählt jeder Headshot mit Deagle/R8 als
  Spezial-Kill (20 Punkte, mehrere in einer Runde → Titel „2× Deagle-Headshot“). Echte Demos: 11 Deagle-Headshots
  in 11 Matches, alle in den Highlights (vorher keiner, eine Runde mit nur Kopfschüssen war nie ein Highlight).
- Für spätere Features sind auch die Tick-Props `balance`, `armor_value` und `is_alive` vorhanden.
  Die Tick-Prop `velocity_X` ist unbrauchbar (riesige Werte, oft leer).
- CS Rating: Event `rank_update` am Matchende, ein Eintrag pro Spieler (`rank_old`, `rank_new`, `rank_change`,
  `rank_type_id` 11 = Premier, 12 = Competitive, 7 = Wingman, `num_wins`). 0 = kein sichtbares Rating (Platzierung);
  nach der Platzierung ist nur `rank_old` 0. Bei Premier schließt `rank_new` an `rank_old` des nächsten Matches an
  (gute Kontrolle, Lücken = fehlende Demos). Farbstufen in `CS_TIERS` im Dashboard.
- Spray (`spray_stats()`, Felder `spray` und `recoil_ref`, ab Datenversion 17): Event `fire_bullets` kommt für jede
  Kugel (alle Spieler) mit `angles_x/y` = Schussrichtung inklusive Rückstoß, `origin_x/y/z` = Augenposition,
  `recoil_index` (= Kugel-Nummer, Nachkommastellen = abgeklungen nach Pause), `item_def_index` (7 AK, 60 M4A1-S,
  16 M4A4, 10 FAMAS, 13 Galil, 34 MP9, 17 MAC-10 …), `inaccuracy`, `seed`. `bullet_damage` (nur Kugeln mit Schaden)
  hat dieselbe Schussrichtung (`shoot_ang_x/y`) plus `aim_punch_x/y`. Geprüft: Schussrichtung = Blick-Tick-Prop +
  `aim_punch` (Faktor 1, Median 0,10°). Die Tick-Prop `aim_punch_angle` ist in den Demos leer. Originalmuster =
  Ø (Schussrichtung − Blick) über durchgehende Salven aller Spieler, stimmt mit `aim_punch` auf meist < 0,2° überein
  (AK: ~10° hoch, dann links, dann rechts). Ziel einer Salve = Gegner, dessen Kopf (`_eye`) der ersten Kugel am
  nächsten liegt (≤ 8°), Ende bei Tod oder > 15°. Treffer = `bullet_damage` mit gleichem Tick ±1 und `recoil_index`.
  Echte Werte (10 Matches, AK): 94 Salven, Rückstoß nach oben 97 % ausgeglichen, zur Seite 40 % (Kugel 7–9 links).
  Die Attrappe rechnet `fire_bullets` aus Blick + `punch()`; mein Blick zielt dort auf das Ziel mit `SPRAY_COMP` = 0,6.
  Ab Datenversion 18 (`spray_context()`): Salve = [Waffe, Distanz, Kugeln [dx, dy, Treffer, Ticks seit erster],
  Runde, Start-Tick, Ziel-ID, Ziel-Name, Ergebnis "k"/"d"/"kd"/""] (bis `SPRAY_RESULT_S` nach der letzten Kugel).
  Replay-Runden haben `shots` = [Tick, Spieler, Yaw] aus `fire_bullets` (alle Spieler) für die Schusslinien.
  Ab Datenversion 19: Kill zählt nur bis `SPRAY_KILL_TICKS` nach der letzten Kugel (vorher 1,5 s → eine Salve ohne
  Treffer bekam den Kill der nächsten Salve gegen denselben Gegner), eigener Tod nur bis zur nächsten eigenen Salve.
  Die tödliche Kugel gehört zur Salve: Im Todes-Tick hat das Ziel schon 0 HP (`died_at` aus `player_death`).
  Kontrolle mit echten Demos: alle 57 Kill-Salven enden mit einem Treffer, keine hat einen Kill ohne Treffer.
  Vorher geprüft: 158 Salven, Ergebnis und Runde gegen `player_death` nachgerechnet, 0 Abweichungen;
  Richtung der Schusslinien zum Ziel (aus Replay-Positionen) = seitlicher Fehler der Salve auf ~0,5°.
  Dashboard: Liste `renderSprayList`, Einzelansicht `drawSprayOne`, im Replay Panel `#rpSpray` und Zielmarkierung.
- Kontext der Tode (`death_context()`, Feld `death_ctx`, ab Datenversion 16): pro eigenem Tod Runde, Sekunden seit
  eigenem Kill (≤ `OVERPEEK_S`, gleicher Tick zählt nicht), Abstand zum nächsten lebenden Mitspieler (−1 = keiner mehr
  am Leben), getradet. Mit 4 echten Demos unabhängig nachgerechnet (`is_alive` statt `health`): 61 von 61 Toden gleich.
  Echte Werte (10 Matches): 50 % allein (> 15 m), davon 6 % getradet, nah am Team 28 %; 13 % bis 3 s nach eigenem Kill.
  Die Attrappe setzt `health` toter Spieler bis Rundenende auf 0.
  „Form am Abend“ rechnet nur das Dashboard (`sessionAgg`, Abstand < 3 h = gleicher Abend).
- Wochen-Rückblick nur im Dashboard (`weekReview`/`weekBlock`, Kennzahlen in `WEEK_METRICS` mit Mindestabstand und
  Schwerpunkt-Text): ISO-Woche, Vergleich mit 4 Wochen davor (sonst bis zu 20 Matches davor), hervorgehoben erst ab je
  `WEEK_MIN` = 3 Matches. Geprüft: Werte von KW 48 mit Python nachgerechnet, Auswahl von besser/schlechter/Schwerpunkt
  mit künstlicher Vergleichsbasis im Browser. Ein Funktionstest in `run_tests.py` fehlt (dort nur Syntaxprüfung mit node).
- Radar-Karten (geprüft 29.11.2026 mit 10 echten Demos): Positionen landen auf deckenden Radar-Pixeln, Mirage, Dust2,
  Inferno, Anubis, Cache 100 %, Ancient 99 %, Cobblestone 86 % (Rest in Bereichen, die das Radar-Bild nicht zeigt).
  Prüfung im Browser über einen lokalen Server (`python -m http.server`), `file://` lässt der Browser-Bereich nicht zu.
- Demo-Download (geprüft 29.11.2026 mit echtem Steam): Auf das GC-Hello (4006) kommt bei CS2 keine Begrüßung (4004),
  die Abfrage klappt trotzdem (Antwort nach ~5 s). Link im letzten Rundenstand (MatchInfo Feld 5, darin Feld 3):
  `http://replay<N>.valve.net/730/<id>_<reservation>.dem.bz2`. CS2 speichert das als `match730_<id>_<reservation>_<N>.dem`.
  `.dem.info` = MatchInfo ohne diesen Link (`dem_info()`, Byte für Byte mit CS2 verglichen).
  Der Stand (Feld 12) ist pro Team, nicht aus eigener Sicht. Die Map steht nicht in der Antwort.
  Die Steam-Bibliothek schreibt Debug-Zeilen auf stderr. `tasklist` antwortet in der Konsolen-Codepage → Bytes prüfen.
  Test: Steam-Attrappe plus lokaler Server über `http_proxy`, damit die echten Valve-Links erhalten bleiben.
- Granaten-Karte (`grenade_paths()`, Feld `nades`, ab Datenversion 20): `parser.parse_grenades()` liefert pro Tick
  jede Granate (`grenade_type`, `grenade_entity_id`, `x/y/z`, `steamid`), ~1,5 Mio. Zeilen, ~3 s pro Match. Nur Klassen
  `…Projectile` sind fliegende Granaten (die anderen = gehalten, ohne Position). entityids werden über Runden
  wiederverwendet → Lücke in den Ticks = neuer Wurf (`nade_segments()`). Smoke/HE-Projektil bleibt nach der Detonation
  liegen → Flugbahn am Detonations-Tick abschneiden. Zuordnung über entityid und Tick (Smoke/Flash/HE/Decoy); das Feuer
  (`inferno_startburn`) hat eine eigene entityid → über Werfer und Tick (Projektil endet 0–8 Ticks davor).
  Wurfposition/Blick einen Tick vor dem ersten Projektil-Tick (≤ 35 Units zum ersten Flugpunkt), `is_airborne` für
  Sprungwürfe. Von oben ist jeder Flugabschnitt gerade → Ramer-Douglas-Peucker (`NADE_PATH_EPS`), Ø 3 Punkte pro Wurf.
  Geprüft mit 10 echten Demos: alle eigenen Detonationen 1:1 zugeordnet, Flash-Wirkung pro Flash = `flash_stats`,
  HE-/Molotov-Schaden pro Granate = `util_damage` (HE-Direkttreffer im Flug = 1 Schaden, deshalb Fenster ab Wurf).
  Offen: ob `setpos`/`setang` aus `o` im Spiel genau die Wurfposition trifft (Z = Füße).
  Dashboard: Reiter „Granaten“ (`setupNades`, `drawNades`, Stammgranaten = `nadeClusters`, Umkreis `NADE_CLUSTER`).
  Ab Datenversion 22: `parse_grenades()` nur einmal pro Demo (`nade_throws()` = alle Würfe aller Spieler mit Detonation
  über `nade_end()`), daraus `grenade_paths()` (eigene) und im Replay `fly` pro Runde (`nade_flights()`): k, p, t =
  Wurf-Tick, l, q = [dTick, x, y, …], zeitlich vereinfacht (`simplify_timed()`, Abstand zur Position zum selben Tick
  ≤ `NADE_FLY_EPS`), letzter Punkt = Detonation. Geprüft mit 3 echten Demos: `nades` vorher/nachher gleich, alle 735
  Detonationen haben eine Flugbahn, die dort endet. Wirkungsdauer im Replay (`nades` t…e): Smoke bis
  `smokegrenade_expired` = 22,06 s (Ersatz 22 s, vorher fest 18 s), Molotov `inferno_expire` (5–7 s), Decoy
  `decoy_detonate` (~15 s). Ende-Events über entityid UND erstes Ende danach zuordnen (IDs kommen wieder; vorher bekamen
  spätere Smokes 18 s oder einmal 809 s). Der Generator vergibt entityids deshalb wie echte Demos mehrfach (`r % 4`).
  Dashboard: `drawReplay()` zeichnet Spur + fliegende Granate (Farbe = Art `NADE_COL`, Rand = Team), nach der Landung
  `NADE_TRAIL_S` ausblenden; Smoke/Molotov mit Restzeit-Ring (`timerRing`), Smoke blasst in den letzten
  `SMOKE_FADE_S` aus (Ring rot), Seitenleiste `#rpUtil` „Aktive Granaten“ mit Restzeit.
- Attrappe und Generator: nie über Sets von Strings iterieren, wenn davon Zufall abhängt (`sorted()` davor), sonst
  ändern sich die Testdaten pro Prozess (hat einmal die Abdeckungsprüfung von `death_ctx` wackeln lassen).
- Attrappe: Zufall nur mit int-Seeds (`hash()` von Strings ändert sich pro Prozess, Nachrechnungen weichen sonst ab).

## Ideen für später

Weitere Tipps aus dem Brainstorming (Map-Pool für den Veto, Crosshair seitlich/vertikal als eigener Tipp,
Todeszeitpunkt in der Runde, Spray nach Kugel-Nummer, Gegenstrafen im Duell, ungenutzte Granaten), KI-Coach Stufe B (Fragen stellen, Abendbericht), Zugriff vom Handy (Live-Server im LAN mit PIN), Game State Integration für Live-Daten im Match.
