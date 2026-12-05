# Tests ohne echte Demos

`demoparser2.py` ist eine Attrappe des echten Parsers. Sie liest simulierte „Demos“ (JSON), die `gen_demos.py` erzeugt,
und erfindet die Tick-Daten (Positionen, Blickrichtung, Ausrüstung, Sichtkontakte) deterministisch.
Wie echte CS2-Demos enthalten sie doppelte `round_officially_ended`, einen Warmup-Kill und eine gepackte `.dem.gz`.

## Regressionstest

```powershell
.venv\Scripts\python.exe tests\run_tests.py
```

oder `test.bat` im Projektordner. Der Test erzeugt 8 Demos in einem Temp-Ordner, lässt den kompletten Tracker
darüber laufen und prüft u. a.:
- Kills, Tode, Runden und Flashes gegen die Rohdaten der Demo (fängt Fehler bei Warmup und Rundengrenzen)
- Summen, die immer aufgehen müssen: Duelle nach Distanz und nach Waffe = Kills und Tode, Kaufarten = alle Runden,
  T + CT = alle Runden
- einige Hilfsfunktionen direkt (`sid`, `weapon_group`, `buy_kind`, `duel_bucket`)
- die JavaScript-Syntax des erzeugten Dashboards (wenn `node` installiert ist), die Konstanten in der Seite gegen
  `page_consts()` und dass `tips()` keine Richtwerte mehr fest eingetragen hat; für das Handy-Layout nur, ob die Teile
  vorhanden sind (Reiterleiste, Startseite, Rundenkarte, Replay quer). Ob sie funktionieren, prüft nur der Browser.
- den Demo-Download mit einer Steam-Attrappe und einem lokalen Server: Entpacken, `.dem.info`, keine Doppelten,
  abgelaufene und abgebrochene Downloads, anderer Steam-Account
- die Live-Ansicht (`start_live()`): Seite und `/api/data` über HTTP, Radar und Replay erreichbar, keine Dateien
  außerhalb von `replays/`/`maps/`, fremder Host und POST ohne `X-CS2-Tracker` abgewiesen, Event-Stream, eine neue Demo
  im Ordner wird im Hintergrund ausgewertet und gemeldet, eine kaputte nur einmal versucht, Download nur auf Anfrage
  oder nach dem Schließen von CS2 (Steam-Download und `cs2_running()` als Attrappe)
- den Handy-Zugriff (`lan_tests()`): Host-Prüfung, QR-Code (Fingerabdruck), ohne `lan_access` gesperrt, ungekoppelt
  nur die Kopplungsseite, PIN-Fehlversuche und einmalige PIN, Cookie und gespeicherte Prüfsumme, am Handy alle
  POST-Aktionen abgewiesen, Entfernen beendet die offene Ereignis-Verbindung, Ausschalten sperrt sofort. Das „Handy“
  ist ein zweiter Server auf 127.0.0.1, dessen Handler eine LAN-Adresse als Absender meldet
- die Schnittstelle der Android-App (in `lan_tests()`, `app_summary_checks()`): Kopplung mit `"client": "app"` gibt
  das Token im JSON, `Authorization: Bearer` für Daten und Seite (setzt das Cookie für die WebView), falsches Token 401,
  Aktionen weiter 403; `/api/v1/summary` gegen die Rohdaten aus `/api/data` nachgerechnet (Zeilen, letztes Match,
  Rating-Schnitt davor, Highlights, Formkurve, Kennzahlen aus eigenen Summen mit Bewertung, Ziele), `/api/v1/match`,
  ETag der Zusammenfassung (gleiches `If-None-Match` → 304 ohne Inhalt, anderes → 200, ohne Token weiter 401)
- die Ingame-Daten (`gsi_tests()`): `GameState` über eine Rundenfolge (ADR nur aus abgeschlossenen Runden, Tod mit
  beobachtetem Spieler, neues Match), GSI-Datei, Einrichtung, Token, kaputte/zu große Pakete, LAN abgewiesen,
  SSE-Ereignis, Map-Hinweise gegen `metric_values()`. Der CS2-Ordner ist im ganzen Test eine künstliche Installation.
  Simulierte Pakete für den Browser: `tests/gsi_sim.py` (siehe `docs/gsi.md`)
- Clips unter Linux (`clip_linux_tests()`, Ende von `clip_tests()`): OBS-Quelle je nach X11/Wayland, Suche nach CS Demo Manager, Demo-Pfad aus `playdemo`; Aufnahme über eine Attrappe der CLI `csdm video --config-file` (Auftrag, Kamera, zusammengefügtes Video, Fehlermeldung, laufendes CS2), ohne OBS und VConsole zu berühren;
  Start über den Steam-Client (`csdm_steam_tests()`): `settings.json` von CS Demo Manager umgeschaltet und wieder wie
  vorher, eigenes Skript des Nutzers bleibt, Absturz-Hinweis nur für neue Log-Zeilen; unter Linux läuft das
  Startskript echt (Steam-Attrappe startet einen Prozess `cs2`, Startoptionen samt Leerzeichen, Code 1 ohne CS2)
- den KI-Coach mit einem Attrappen-KI-Server (OpenAI-Format): Fakten-Paket aus den Testdaten, Zahlenprüfung
  (Dezimalkomma, Tausenderpunkt, Rundung), Nachfrage bei erfundener Zahl, Speicherung und `dashboard_payload()`,
  Fehlertexte (Modell fehlt, kein Server, kein Modell), im Live-Server von Hand, nicht bei laufendem CS2 und
  automatisch für ein neues Match nach dem Schließen von CS2
- Gesamtbild und Ziele: Kennzahlen (`metric_values()`) gegen Rohsummen, Reihenfolge der Schwächen, Trend erst ab
  genug Matches, Ziel-Vorschlag und Rundung, Fortschritt (läuft/erreicht/verfehlt), ungültige Ziele, Gesamtbild mit
  Attrappen-KI-Server, `overview_due()`, Live-API für Ziele und Gesamtbild
- die Radar-Karten mit einer künstlichen CS2-Installation (VPK, Übersichtsdatei, LZ4- und ungepacktes Bild):
  Umrechnung, Ebenengrenze, sichtbarer Ausschnitt, Farben im PNG
- den Kontext deiner Tode gegen die Rohdaten: Nachsetzen nach eigenem Kill, keiner mehr am Leben, Trades
- das Spray: Originalmuster gegen den Rückstoß der Attrappe (inklusive Salven nach einer Pause, die nicht zählen),
  jede eigene Kugel gegen den erwarteten Abstand zum Kopf des Ziels und die Treffer, Runde, Ziel und Kugel-Zeiten der
  Salven, das Ergebnis (Kill/gestorben) und die Schusslinien im Replay (jede Kugel genau einmal)

Mit installiertem polars/pyarrow (wie im CI) prüft `self_test()` zusätzlich das, was das verpackte Programm braucht,
und `packaging/version.py` muss `APP_VERSION` liefern.

Updates (`update_tests()`): Versionsvergleich, Release-Text, Download mit richtiger/falscher/fehlender Prüfsumme,
Live-Ansicht mit erfundenem Release (Suche, Ereignis, Installation mit Sicherung, Start des Installers, Beenden,
kein Doppelstart, POST ohne Kopfzeile). `fetch_release` ist im ganzen Test abgeklemmt, GitHub wird nie gefragt.

Der echte Datenordner (`config.json`, `cs2stats.db`, `dashboard.html`, `replays/`) wird nicht angefasst: `run_tests.py`
setzt `CS2_DATA_DIR` auf einen Temp-Ordner. Der Umzug alter Daten aus dem Programmordner (`migrate_legacy_data()`)
wird mit eigenen Dateien geprüft: was verschoben wird, nichts überschreiben, kein zweiter Umzug, keiner bei umgebogenen Pfaden.
Mit `run_tests.py 30` laufen mehr Demos durch (dauert entsprechend länger).

## Manuell

```powershell
.venv\Scripts\python.exe tests\gen_demos.py C:\Temp\cs2-test\demos
```

Danach in einer eigenen `config.json` `"auto_detect_cs2_replays": false` und `"demo_folders": ["C:\\Temp\\cs2-test\\demos"]`
setzen und den Tracker mit `set PYTHONPATH=tests` starten. Achtung: Das schreibt in die Projekt-Datenbank.
