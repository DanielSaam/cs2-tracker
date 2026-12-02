# Verpackung und Releases

## Aufbau

- `packaging/cs2tracker.spec` – PyInstaller, Ordner-Variante (`dist/CS2-Tracker/`), Konsole an, kein UPX.
  `dashboard_template.html` liegt im Paket (`RES_DIR` = `sys._MEIPASS`).
- `demoparser2` importiert `pyarrow`, `polars` und `pandas` erst zur Laufzeit aus Rust (Arrow-Array →
  `polars.from_arrow` → `to_pandas`, gefunden über die Zeichenketten in der `.so`). PyInstaller sieht das nicht →
  `hiddenimports`. Fehlte pandas, lief der Build trotzdem durch; erst `--selftest` zeigte es.
- Größe (Linux, 12/2026): ~380 MB entpackt, 126 MB als `tar.gz`. Davon 164 MB `_polars_runtime_32` (eine Datei,
  nicht teilbar) und ~110 MB pyarrow. Bei pyarrow hängen libarrow, compute, acero, dataset, parquet und substrait
  fest aneinander (`readelf -d`), entfernen lassen sich nur Flight, S3, ORC, Gandiva, deren Python-Module und
  Header/Quellen (`DROP_FILE` in der Spec). Nach jeder Änderung daran `--selftest` laufen lassen.
- `packaging/installer.iss` – Inno Setup 6, ohne Adminrechte nach `%LOCALAPPDATA%\Programs\CS2-Tracker`.
  Feste `AppId` (nie ändern, daran hängen Updates und Deinstallation). `CloseApplications=force` schließt einen
  laufenden Tracker vor dem Update, `[InstallDelete]` räumt `_internal` vorher ab.
- `packaging/version.py` liest `APP_VERSION` aus `cs2tracker.py` (ohne Import) für Build-Skripte und CI.

## Verhalten des verpackten Programms (`FROZEN`)

- Ohne Argumente → `--serve` (Doppelklick = Live-Ansicht). `START_CMD` nennt dann die Exe statt `start.bat`.
- `run()` fängt Fehler und `sys.exit` ab; hat das Programm eine eigene Konsole (Doppelklick, `GetConsoleProcessList`
  = 1 und stdin ist ein Terminal), wartet es vor dem Schließen auf Enter – wie `pause` in `start.bat`.
- `--download-only` startet sich selbst über `sys.executable` (ohne Skriptpfad).
- `--selftest` (versteckt): Importe, Arrow → polars → pandas, Vorlage. Läuft im CI nach dem Build und in `run_tests.py`
  (dort nur, wenn polars/pyarrow installiert sind).

## Release veröffentlichen

1. `APP_VERSION` in `cs2tracker.py` erhöhen (`MAJOR.MINOR.PATCH`), committen, nach `main`.
2. Tag mit Nachricht setzen und pushen: `git tag -a v1.2.0 -m "Neu: …"` und `git push origin v1.2.0`.
   Die Nachricht wird zum Release-Text und steht im Update-Dialog der Nutzer.
3. `.github/workflows/release.yml` prüft Tag = `APP_VERSION`, testet und baut auf `windows-2022` und `ubuntu-22.04`
   (ältere glibc), legt das Release mit Installer, portabler ZIP, `tar.gz` und `SHA256SUMS.txt` an.

Von Hand gestartet (Actions → Release → Run workflow) baut der Workflow nur und hängt die Dateien als Artefakte an.
Lokal: `build.bat` / `./build.sh` (nutzen die `.venv` von `start`; Installer nur, wenn Inno Setup 6 installiert ist).

## Updates (`--serve`)

- `Live.update_run()` fragt `UPDATE_FIRST_S` nach dem Start und dann alle `UPDATE_CHECK_S` (6 h)
  `api.github.com/repos/DanielSaam/cs2-tracker/releases/latest` ab (ohne Token, ohne Vorabversionen; User-Agent nur
  `CS2-Tracker/<Version>`). Abschaltbar mit `update_check: false`; „Nach Updates suchen“ im Dialog fragt trotzdem.
- `install_kind()`: `installer` (Windows, `unins*.exe` neben der Exe), `portable`, `linux`, `source`. Nur `installer`
  aktualisiert sich selbst (`can_install`, braucht `CS2-Tracker-Setup-<v>.exe` und `SHA256SUMS.txt` im Release),
  die anderen bekommen den Link zum Release.
- Ablauf „Jetzt aktualisieren“ (`update_install()`, eigener Thread, abgelehnt während Auswertung/Clip):
  Sicherung `_update` → Download nach `updates/` im Datenordner (`.part`, SHA-256 gegen `SHA256SUMS.txt`) →
  Setup mit `/SILENT /SUPPRESSMSGBOXES /CLOSEAPPLICATIONS /relaunch=1` losgelöst starten → nach 1,5 s `os._exit`.
  `installer.iss` startet bei `/relaunch=1` im stillen Modus `--serve --no-open` neu; der offene Tab sieht im Status
  eine andere `app_version` und lädt neu.
- API: `GET /api/update` (nur am PC), `POST /api/update` `{"check": true}` / `{"install": true}` (409 mit `msg`).
  Ereignis `update` an alle Tabs. Schlüssel mit `_` (Download-Adressen) gehen nie an den Browser.
- Release-Text = Nachricht des Tags (über `git/ref/tags` + `git/tags` der API, `--notes-from-tag` geht nicht mit
  `--repo`), im Dialog als schlichter Text (`release_notes()`). Fehlt das Release nach einem Fehler im letzten Schritt:
  Actions → Release → Run workflow mit `tag` = `v1.0.0` (baut den Stand des Tags, Tag bleibt).

## Ungeprüft

- Installer-Build und Installation unter Windows: geprüft vom Nutzer (02.12.2026, Daten gefunden, Steam-Download lief).
- Update aus dem Dashboard mit echtem Release (stilles Setup, Neustart, Neuladen der Seite) – erst ab dem zweiten Release
  testbar. Auswertung echter Demos mit dem verpackten Programm (hier nur `--selftest` und Live-Server auf
  vorhandenen Daten unter Linux geprüft).
