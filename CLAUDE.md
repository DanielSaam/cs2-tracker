# CS2-Tracker – Hinweise für Claude Code

Lokales Tool, das CS2-Demos des Nutzers auswertet und ein statisches Dashboard erzeugt.
Sprache für Code-Kommentare, UI-Texte, Konsolenausgaben und Commits: **Deutsch**.
Plattform des Nutzers: Windows (Python von python.org über `py`, kein MSYS2-Python verwenden).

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
  - Heatmap-Grundriss: Raster der Laufwege aller Spieler (Tabelle `walk`), keine Radar-Bilder.
  - 2D-Replay: `replays/<sha1>.js` (JSONP, lädt auch über `file://`), 4 Bilder/s.
- `dashboard_template.html` – komplettes Dashboard (HTML/CSS/Vanilla-JS, Canvas, keine Libraries).
  Python ersetzt `/*__DATA__*/null` durch die Daten → `dashboard.html`.
- `start.bat` – legt `.venv` über den `py`-Starter an, installiert `demoparser2`, startet den Tracker.
- `reset.bat` → `start.bat --reset` (Rückfrage, leert DB und `replays/`).
- `tests/` – Attrappe von `demoparser2` + Generator für simulierte Demos (siehe `tests/README.md`).

Optionen: `--rebuild`, `--reset`, `--only-dashboard`, `--choose-player`, `--no-open`, Debug mit `CS2_DEBUG=1`.

## Arbeitsweise

- Änderungen erst mit der Attrappe testen (`tests/`), dann mit echten Demos des Nutzers
  (CS2-Ordner `...\Counter-Strike Global Offensive\game\csgo\replays`).
- Zahlen gegen Rohdaten gegenprüfen (Kills, Treffer, Runden), nicht nur „läuft ohne Fehler“.
- Dashboard nach Änderungen im Browser ansehen und auf JS-Fehler prüfen.
- Persönliches nie committen: `config.json`, `cs2stats.db`, `dashboard.html`, `replays/` (siehe `.gitignore`).

## Offene Punkte (mit echten Demos noch nicht geprüft)

Bisher wurde nur mit der Attrappe getestet. Annahmen, die mit echten Demos verifiziert werden sollten:
- Feldnamen der Event-Props: `user_velocity_X/Y` bei `weapon_fire` (Fallback: Positionsdifferenz),
  `attacker_X/Y/Z`, `user_X/Y/Z` bei `player_death`, `yaw` und `health` in `parse_ticks`.
- Flags bei `player_death`: `noscope`, `penetrated`, `thrusmoke`, `attackerblind`, `attackerinair`.
- Granaten-Events (`smokegrenade_detonate` usw., Felder `x/y/z`, `entityid`) und `bomb_planted` mit Position.
- Ebenen-Grenzen in `LEVELS` (Nuke −495, Vertigo 11700).
- Ob `demo_gototick <tick>` in CS2 genau an der Parser-Tick-Position landet.
- `.dem.info`: ob CS2 matchtime weiterhin in Feld 2 speichert.

Bereits mit echten Demos bestätigt: Grund-Stats, Spielerauswahl, Heatmap-Grundriss, Treffer-Zuordnung
(Treffer werden unabhängig vom Waffennamen dem Schuss zugeordnet, weil CS2 Waffen beim Schuss und
Treffer unterschiedlich benennt).

## Ideen für später

Crosshair Placement, Reaktionszeit, Duelle nach Distanz/Waffe, Granaten-Karte mit Flugbahnen,
Wirtschaft, Tilt-Erkennung, Ziele, KI-Coach über lokales Ollama, Hintergrunddienst (FastAPI) mit Zugriff vom Handy.
