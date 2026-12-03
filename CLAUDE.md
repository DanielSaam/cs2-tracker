# CS2-Tracker – Hinweise für Claude Code

Lokales Tool: wertet CS2-Demos des Nutzers aus, erzeugt ein statisches Dashboard (plus Live-Server).
Sprache für Code-Kommentare, UI-Texte, Konsolenausgaben und Commits: **Deutsch**.
Windows: Python über `py` (kein MSYS2-Python). Muss auch unter Linux laufen: Windows-APIs nur mit `sys.platform`-Weiche,
Hinweistexte über `START_CMD`, jedes `.bat` hat ein `.sh` (LF, ausführbar per `git update-index --chmod=+x`).
Linux-Test über WSL: Projekt nach `~` kopieren (nicht `/mnt/d`, sonst kollidiert `.venv`), `./test.sh`.

## Detail-Doku – vor Arbeit am Thema lesen

| Thema | Datei |
|---|---|
| Stats, Events, Eigenheiten echter Demos, Schaden, Wirtschaft, Rating, Attrappe | `docs/demo-daten.md` |
| Spray, Granaten (auch im Replay) | `docs/spray-granaten.md` |
| Radar-Karten aus der VPK, 2D-Replay | `docs/radar-replay.md` |
| Steam-Download, Live-Server (`--serve`), Handy-Zugriff (LAN) | `docs/download-live.md` |
| Ingame-Daten aus CS2 (GSI), Reiter Ingame, Kauf-Tipp | `docs/gsi.md` |
| KI-Coach, Gesamtbild/Ziele, `METRICS` | `docs/coach.md` |
| Clips (CS2-VConsole + OBS) | `docs/clips.md` |
| Android-App: Plan, Schnittstelle `/api/v1`, Kopplung per Token | `docs/android.md` |
| Dashboard-Aufbau, Handy-Layout, Trophäen, Wochen-Rückblick | `docs/dashboard.md` |
| `diagnose*.py`, `cheat_check.py` | `docs/diagnose.md` |
| PyInstaller, Installer, Releases, `APP_VERSION` | `docs/release.md` |
| Testumfang | `tests/README.md` |

Neue gesicherte Erkenntnisse dort eintragen, nicht hier (hier nur Regeln, die immer gelten).

## Aufbau

- Programm- und Datenordner sind getrennt: Programm `BASE` (bzw. `RES_DIR` für die Vorlage, verpackt `sys._MEIPASS`),
  alles Geschriebene unter `DATA_DIR` (Windows `%LOCALAPPDATA%\CS2-Tracker`, Linux `~/.local/share/cs2-tracker`,
  überschreibbar mit `CS2_DATA_DIR`). Nie nach `BASE` schreiben. Alte Daten neben dem Skript zieht `migrate_legacy_data()` um.
- `cs2tracker.py` – alles Python. `analyze_demo()` liefert ein Dict pro Match (JSON in `matches.data`); Schlüssel mit
  `_` (`_walk`, `_replay`) nimmt `main()` heraus und speichert sie separat.
  `DATA_VERSION` bei neuen Stats erhöhen: ältere Einträge werden neu ausgewertet, solange die Demo existiert
  (`known_keys`). Matches ohne Demo behalten alte Daten → das Dashboard muss fehlende Felder immer abfangen.
- `dashboard_template.html` – Dashboard in Vanilla-JS/Canvas, keine Libraries. Python setzt `/*__CONST__*/null`
  (`page_consts()`, Richtwerte aus `METRICS` usw.) und `/*__DATA__*/null` ein → `dashboard.html`. **Diese Werte nie im
  JS eintragen.** Farben nur über CSS-Variablen in `:root` (`--t` Gold, `--ct` Blau, `--good/--meh/--bad`).
  Neue Karten in den passenden `<div class="tab" data-tab="…">` einhängen.
- Skripte: `start.bat/.sh` (venv + `demoparser2`, Linux `.venv-linux`), `build` (PyInstaller + Installer), `reset` (= `--reset`), `live` (= `--serve`),
  `backup`/`restore` (ZIP in `backups/`: DB über `con.backup()`, `replays/`, `info.json`; automatisch vor `--reset`,
  `--rebuild` und Überschreiben älterer Datenversionen, auf `BACKUP_KEEP` = 5 gekürzt, `_manuell` nie).
- Optionen: `--rebuild`, `--reset`, `--only-dashboard`, `--choose-player`, `--no-open`, `--serve`, `--no-download`,
  `--download-only`, `--data-dir`, `--version`, `--selftest`, `--coach [Demo]`, `--coach-overview`, `--backup`, `--restore [zip]`, Debug `CS2_DEBUG=1`.
- Verpackt (`FROZEN`, PyInstaller) und aus dem Quellcode muss alles gleich laufen. Programmversion `APP_VERSION`
  (Release-Tag `v<APP_VERSION>`), getrennt von `DATA_VERSION`. Neue Python-Abhängigkeiten auch in
  `packaging/cs2tracker.spec` prüfen (`--selftest`).
- `tests/` – Attrappe von `demoparser2`, Demo-Generator, `run_tests.py` (`test.bat`, ~100 s).

## Arbeitsweise

- Nach jeder Änderung `tests/run_tests.py` laufen lassen. Neue Stats dort mit Summen- oder Rohdaten-Prüfung absichern,
  neue Tick-Props/Events auch in der Attrappe (`tests/demoparser2.py`, `tests/gen_demos.py`) nachbilden.
- Danach mit echten Demos prüfen (`...\Counter-Strike Global Offensive\game\csgo\replays`), Zahlen unabhängig aus den
  Rohdaten nachrechnen (Kills, Treffer, Runden), nicht nur „läuft ohne Fehler“.
- Dashboard nach Änderungen im Browser ansehen und auf JS-Fehler prüfen (lokaler Server, nicht `file://`).
- Nie committen: `config.json`, `cs2stats.db`, `dashboard.html`, `replays/`, `maps/`, `clips/`, Diagnose-Ausgaben (`diagnose*.txt`, `cheat_check.txt`).

## Offen / Ideen

- Ungeprüft mit echten Demos: untere Radar-Ebenen (Nuke/Vertigo/Train), Datum aus `.dem.info` (Nutzer muss
  bestätigen), FACEIT-Erkennung, Clips unter Linux (Weg über CS Demo Manager, `docs/clips.md`), Handy-Zugriff unter Linux, GSI mit echtem CS2 (siehe `docs/gsi.md`).
- Ideen: Map-Pool für den Veto, Crosshair seitlich/vertikal, Todeszeitpunkt in der Runde, Spray nach Kugel-Nummer,
  Gegenstrafen, ungenutzte Granaten, Coach Stufe B (Fragen, Abendbericht), Handy Stufe 3 (Tippen statt Hover,
  schlankere Daten, Web-App-Manifest).
