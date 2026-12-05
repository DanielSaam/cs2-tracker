# Clips: echte Spielszenen (CS2 spielt die Demo ab, OBS nimmt auf)

Code: `clip_*`, `Obs`, `Netcon`, `ClipSession`, `csdm_*`, Ordner `clips/` (nicht committen). Ungeprüft: Linux (siehe unten).

Zwei Wege (`clip_backend()`, steht beim Öffnen der `ClipSession` fest): **`vconsole`** = CS2 im Tools-Modus + OBS (Windows, alles unten bis „Linux“), **`csdm`** = CS Demo Manager (Linux, dort gibt es die Workshop Tools nicht).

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

## Linux (Issue #6)

Befund eines Nutzers (CachyOS, KDE Wayland, CS2 1.42.0.1, OBS 33.0.3, 03.12.2026):
- Die „Counter-Strike 2 Workshop Tools“ (Steam-App 2279721) haben **kein Linux-Depot** → kein `libhammer.so`, kein
  `-tools`, keine VConsole auf Port 29000 → der `vconsole`-Weg ist unter Linux tot (außer evtl. CS2 über Proton).
- OBS unter Wayland bringt kein `xcomposite_input` mit, nur `pipewire-screen-capture-source` und
  `pipewire-window-capture-source`. `cs2_window()` liefert außerhalb von Windows `None` (Fokus, Fenstergröße fehlen).
- CS2 kennt `playdemo`, `demo_gototick`, `demo_timescale` auch ohne `-tools`: von Hand abspielen und mit OBS
  (PipeWire-Quelle) aufnehmen geht, nur steuern kann der Tracker es nicht.

Umsetzung:
- **`clip_backend()`**: `"vconsole"` unter Windows oder wenn die Tools doch da sind, sonst `"csdm"`.
- **CS Demo Manager** (https://cs-demo-manager.com, getestet vom Nutzer: 3.21.1 AppImage, `csdm --version`,
  `video list`, `analyze` ok; die AppImage ist zugleich die CLI). `csdm_cmd()`: Umgebungsvariable `CS2_CSDM`, sonst
  `csdm`/`cs-demo-manager` im PATH, sonst neueste ausführbare `*.AppImage` mit „cs…demo…manager“/„csdm“ im Namen in
  `~/Applications`, `~/.local/bin`, `~/Downloads`, `~/AppImages`, `~`.
- `clip_record_csdm()`: liest die Demo zuerst mit `csdm analyze` in die Datenbank von CS Demo Manager ein
  (`csdm_analyze()`, idempotent, ~1 s bei bereits eingelesenen Demos). Ohne diesen Schritt kennt CS:DM die Spieler
  nicht und rendert die Abschnitte ohne feste Spielerperspektive (Übersicht/Free-Cam). Danach Auftrag als JSON
  (`csdm_config()`, Format `VideoCommandConfig` aus `src/cli/commands/video-command.ts`), Aufruf
  `csdm video --config-file <auftrag.json>`. Mit Config-Datei ignoriert die CLI alle anderen Optionen,
  `ffmpegSettings` ersetzt die App-Einstellungen komplett → alle Felder angeben.
  Abschnitte = `clip_segments()`, Kamera je Abschnitt `playerCameras: [{tick: Start, playerSteamId, playerName}]`,
  `recordingSystem "CS"` (startmovie), `encoderSoftware "FFmpeg"`, MP4, 1080p60, `trueView`, nur Killfeed, Spielton,
  `concatenateSequences`, `closeGameAfterRecording`.
- Ausgabe: CS Demo Manager legt einen Unterordner mit der Video-ID an; Einzelteile `sequence-N-tick-A-to-B.mp4`,
  zusammengefügt `<outputFileName>.mp4` (nur bei mehr als einem Abschnitt). Der Tracker arbeitet in
  `clips/.csdm-*` (Temp), nimmt das richtige MP4 und löscht den Rest. Fortschritt (`Recording …`, `Converting …`) geht
  in den Status, Fehler (letzte Zeilen, ANSI entfernt) zum Nutzer. Abbruch nach `CSDM_TIMEOUT_S` + 3 × Cliplänge.
- Vorabprüfung `csdm_requirements()`: CS Demo Manager, CS2, Steam (OBS und Tools nicht). `/api/clip-check` und
  `/api/clip` melden `backend`; das Dashboard passt Texte an (`clipBackend`, `clipRecorder()`, fehlende Namen in
  `.clipwarn`).
- Nebenwirkungen von CS Demo Manager (nicht vom Tracker): startet CS2 mit `-insecure -novid -allow_third_party_software`,
  legt `game/csgo/csdm/libserver.so` an und ändert `gameinfo.gi` vorübergehend. Das Plugin ist an CS2-Versionen
  gebunden (`CS2PluginVersion`, 3.21.1 bis 1.41.9.6) → nach einem CS2-Update evtl. erst ein CS-Demo-Manager-Update.
  Steam muss laufen (prüft CS Demo Manager selbst).
- OBS unter Linux (für den `vconsole`-Weg, falls er dort je geht): `obs_capture_input()` fragt `GetInputKindList`;
  X11 → `xcomposite_input`, Wayland oder ohne X11-Modul → PipeWire-**Bildschirm** (das Fenster ist bei jeder Aufnahme
  neu; die Auswahl im Desktop-Dialog merkt sich OBS als `RestoreToken` in der Szenensammlung, `SetInputSettings` mit
  `overlay` lässt es stehen). Desktop-Audio bleibt unter Linux an (keine Quelle nur für den Ton eines Programms).

### Erster echter Lauf (Nutzer, 03.12.2026: CS2 1.42.0.1, CS Demo Manager 3.21.1, KDE Wayland, dieser Weg)

- CS Demo Manager startet CS2 unter Linux direkt: `SteamLinuxRuntime_sniper/_v2-entry-point --verb=waitforexitandrun
  -- <Spiel>/game/cs2.sh <Startoptionen>`. So stürzte CS2 3/3 nach ~1 s ab (`Segmentation fault`,
  `Game process exited with code 139` in `~/.config/csdm/logs/csdm.log`), ohne Video.
- Über den Steam-Client lief es stabil (`steam -applaunch 730 -insecure -novid +playdemo … -width 1920 -height 1080
  -sw`): Clip 1920x1080, 60 fps, H.264 + AAC, 17,5 s, 33,6 MB, ~39 s insgesamt. Plugin danach wieder entfernt,
  `gameinfo.gi` unverändert (sha256). Das Plugin von 3.21.1 lädt also auch mit CS2 1.42.0.1.
- Der Nutzer hat dafür von Hand ein eigenes „CS2-Programm“ eingetragen (Wrapper in einem Schattenordner mit Symlinks,
  weil CS Demo Manager den Spielordner aus dessen Pfad ableitet). Ursache des Absturzes (CS2, Runtime, Startweg) ist
  nicht geklärt.

### Start über den Steam-Client (`csdm_steam_start`, Standard an)

- CS Demo Manager hat dafür eine eigene Einstellung (Quelle `src/node/counter-strike/launcher/start-counter-strike.ts`):
  `playback.customCs2SteamRuntimeScriptLocationEnabled` + `playback.cs2SteamRuntimeScriptPath` ersetzen die Steam
  Linux Runtime; der CS2-Pfad bleibt der echte (Plugin landet im echten Spielordner, kein Schattenordner nötig).
- `csdm_steam_start()` trägt für die Dauer der Aufnahme `DATA_DIR/csdm/cs2-ueber-steam.sh` (`CSDM_STEAM_SCRIPT`,
  bei jeder Aufnahme neu geschrieben) in `~/.config/csdm/settings.json` ein (`$XDG_CONFIG_HOME/csdm`, Windows/macOS
  `~/.csdm`) und setzt danach beide Werte zurück (fehlten sie, wieder entfernt; nur wenn noch unser Skript drinsteht).
  Ein eigenes Runtime-Skript des Nutzers bleibt unangetastet; ohne `settings.json` (nie geöffnet) passiert nichts.
  CS Demo Manager liest `settings.json` bei jedem Start von CS2 neu (`getSettings()`), auch der laufende Dienst.
- Das Skript überspringt alles bis `--` und den Pfad von `cs2.sh`, ruft `steam -applaunch 730 <Startoptionen>` auf,
  wartet bis `CSDM_STEAM_WAIT_S` auf einen Prozess `cs2` (über `/proc/*/comm`, `pgrep` fehlt in der Steam Runtime)
  und dann, bis er weg ist (CS Demo Manager räumt erst nach dem Ende des Startprozesses auf). Startet CS2 nicht:
  Code 1.
- Nebenwirkungen des Umwegs: Steam hängt die eigenen Startoptionen des Nutzers für CS2 an. Die Umgebungsvariablen
  von CS Demo Manager kommen nicht bei CS2 an: `CSDM_WS_PORT` (Plugin nimmt dann den Standard 4574, geht nur schief,
  wenn CS Demo Manager wegen belegtem Port ausgewichen ist) und die Vulkan-Ebene für die Ingame-Panels von CS Demo
  Manager (für die Aufnahme egal).
- `csdm_crash_hint()`: Bei Fehlern sucht der Tracker in den neuen Zeilen von `csdm.log` (ab Größe vor der Aufnahme)
  nach Code 139 / Segmentation fault und hängt einen Hinweis an (ohne Steam-Start: „csdm_steam_start einschalten“).
- Vorabprüfung: Steam muss laufen (`process_running("steam.exe", "steam")`), sonst bricht CS Demo Manager ab.

Offen: Lauf des Trackers mit `cs2-ueber-steam.sh` (der Nutzer hat den Umweg von Hand getestet, nicht dieses
Skript), mehrere Abschnitte (Alle Highlights) und weitere Demos, PipeWire-Dialog beim ersten Mal über die
Fernsteuerung.
