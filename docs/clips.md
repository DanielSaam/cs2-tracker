# Clips: echte Spielszenen (CS2 spielt die Demo ab, OBS nimmt auf)

Code: `clip_*`, `Obs`, `Netcon`, `ClipSession`, Ordner `clips/` (nicht committen). Ungeprüft: Linux.

## CS2-Steuerung über die VConsole

- Port `NETCON_PORT` = 29000 (hört auf 0.0.0.0), nur im Tools-Modus (`-tools`, kostenloses DLC „Counter-Strike 2
  Workshop Tools“, `cs2_tools_installed()` = `game/bin/win64/tools/hammer.dll`). `-netconport` öffnet keinen Port
  mehr, `-vconsole` ohne `-tools` auch nicht (01.12.2026).
- Pakete `CMND`/`PRNT` (`vcon_chunk()`). Kopf: Typ (4), Version (2), **Länge (4)**, Handle (2), big-endian. Beim
  Verbinden kommt `CVRB` (~750 KB) – mit 2-Byte-Länge geriete man aus dem Takt. PRNT: Text ab Byte 28 des Inhalts.
- Gepufferte alte Ausgabe kommt oft erst nach dem nächsten Befehl → vor `playdemo` `ping()`.
- Fertig geladen = `ChangeGameUIState: CSGO_GAME_UI_STATE_LOADINGSCREEN -> CSGO_GAME_UI_STATE_INGAME` (8–47 s),
  Sprung fertig = `Demo Skipping finished at tick N`. `spec_mode 2` = Ego (4 = frei), `demoui` blendet die Leiste aus.
- Testbefehle wie `help` nicht schicken (CS2 hing einmal danach).
- **Kamera:** Nach jedem Sprung wählt CS2 beim Fortsetzen selbst einen Spieler (`Added TrueView prediction for player
  slot N (<Name>)`, Namen HTML-maskiert: `-&gt;danzn&lt;-`). `spec_player` wirkte nur manchmal und wurde
  überschrieben. `clip_camera()`: Wahl von CS2 abwarten, dann `spec_next`, bis die gemeldete Kamera der eigene Name
  ist (~0,5 s), sonst Abbruch mit Fehler statt Clip aus fremder Sicht.
- **CS2 zeichnet im Tools-Modus nur mit Fokus** (sonst bleibt das Bild stehen, Demo läuft weiter; auch
  `engine_no_focus_sleep 0` hilft nicht), ohne Fokus auch keine Konsolenbefehle. `cs2_window()` holt CS2 nach vorne
  (Alt-Tastendruck + `SetForegroundWindow`), `clip_sleep()` hält es vorne, `ClipSession` gibt den Fokus zurück.
- Startet CS2 nicht, meldet `cs2_netcon()` das nach `CS2_LAUNCH_S`. Tools-Modus 1280x720 (`cfg/cs2_video_tools.txt`),
  `obs_fit()` passt die Fläche an, `capture_cursor` aus.

## OBS (obs-websocket 5, `WebSocket`/`Obs`, ohne Paket, Anmeldung SHA-256)

- `obs_websocket_settings()` schaltet den Server in der OBS-Konfiguration ein (nur bei geschlossenem OBS),
  `obs_connect()` startet OBS minimiert, direkt danach antwortet OBS mit 207 (`Obs.ready()`).
- `obs_prepare()`: eigenes Profil und Szenensammlung „CS2-Tracker“ (60 fps, MP4, Spielaufnahme `CLIP_WINDOW` mit
  Spielton, Desktop/Mikro stumm), `obs_restore()` schaltet zurück. Profilwechsel verzögert → `obs_switch()` wartet.
- OBS 33.0.3: im einfachen Ausgabemodus startet Aufnahme mit eigenem Encoder nicht, mit „wie Stream“ nicht
  pausierbar → erweiterter Modus mit `OBS_ENCODER` (NVENC, 10 Mbit/s CBR); gilt erst nach Laden des Profils.
- `Start/Pause/StopRecord` melden immer Erfolg → `obs_recording()` fragt `GetRecordStatus`. `StopRecord` auf pausierte
  Aufnahme hängt → nach dem letzten Abschnitt nie pausieren. Datei nach Stopp kurz gesperrt (`os.replace` wiederholen).
- Nach hartem Beenden fragt OBS nach dem abgesicherten Modus (`--disable-shutdown-check` hilft nicht) → vorher
  `obs-studio/.sentinel/run_*` löschen.

## Ablauf

- `clip_record()`: playdemo, `DEMO_READY` abwarten, pro Abschnitt `demo_gototick` (`CLIP_SETTLE_S` früher),
  `demo_resume`, `clip_camera()`, Rest von `CLIP_SETTLE_S`, Start/ResumeRecord, warten, `PauseRecord` (nicht nach dem
  letzten), am Ende `StopRecord`; bei Abbruch erst fortsetzen, dann stoppen und verwerfen.
- `ClipSession.close()`: **zuerst OBS** schließen (sonst brauchte `quit` bis 2 min), dann `quit` mit CS2 vorne bis
  `CS2_QUIT_S`, sonst hart beenden und warten, bis der Prozess weg ist (sonst hält der Live-Server es für ein Spiel),
  zuletzt Fokus zurück. Steam-Sperre durch steam_api-Prozesse: `docs/download-live.md`.
- Arten (`kind`, `clip_kind_ok()`, `clip_path()`, `clip_label()`): Zahl = ganze Runde (`_rNN.mp4`), `"h<Runde>"` =
  Highlight `t0`…`t1` wie im Replay (`_hNN.mp4`), `"reel"` = alle Highlights (`_reel.mp4`). Datei 1-basiert,
  `m.clips` (`r4`, `h4`, `reel`) 0-basiert.
- Live: `/api/clip` {file, kind}, Thread `clip_run()`, Event `clip` (queued/running/done/error).
- **Vorabprüfung** `clip_requirements()`: OBS (`obs_exe()` – Program Files oder Registry `HKLM\SOFTWARE\OBS Studio` –
  oder Prozess läuft), CS2 gefunden + Workshop Tools, Steam (nur gelistet, wenn es fehlt). `/api/clip` antwortet bei
  Fehlendem mit 409 `{setup: [...]}` und startet nichts; `GET /api/clip-check` liefert dieselbe Liste. Dashboard:
  `clipSetup()` (Einrichtungsfenster mit ✓/✗, Anleitung, Links, „Erneut prüfen“, danach „Aufnahme starten“),
  `clipCheck()` beim Start der Live-Ansicht → Hinweis `.clipwarn` im Reiter Clips. Die späten Prüfungen in
  `obs_connect()`/`cs2_netcon()` bleiben als Absicherung. Launch-Eintrag `live-ohne-clips` simuliert beides fehlend.
- Dashboard: `clipBtn()` (Runde / Highlight / „Alle Highlights“), `clipKindOf()`, `openClip()`. Reiter „Clips“
  (`renderClips()`, folgt Filtern, `clipTile()`, Filter und Sortierung), live `renderClipTodo()` = beste
  `CLIP_TODO_N` Highlights ohne Clip.
- Geprüft 01.12.2026 mit OBS 33.0.3 und CS2: Highlights aus eigener Sicht, Längen = t1 − t0, CS2/OBS danach zu,
  Runden-Clips über die Live-Ansicht ohne ausgelösten Abruf. Attrappen in `run_tests.py` bilden die Eigenheiten nach.
