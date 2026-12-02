# Ingame-Daten (Game State Integration, GSI)

Während eines Matches schickt CS2 den Spielstand per HTTP-POST an den Live-Server. Der Reiter „Ingame“ zeigt ihn live,
vor allem fürs Handy neben der Tastatur. GSI ist von Valve für solche Tools vorgesehen (kein Eingriff ins Spiel); als
Spieler bekommt man nur die eigenen Daten, nichts über Gegner (`allplayers*` nur für Zuschauer, darum nicht abgefragt).

## Einrichtung (`gsi_install()`, `gsi_sync()`)

- Datei `game/csgo/cfg/gamestate_integration_cs2tracker.cfg` in jedem CS2-Ordner aus `cs2_game_dirs()` (gleiche Suche
  wie die Demo-Ordner, `find_cs2_replay_folders()` baut darauf auf). Inhalt aus `gsi_config_text()`: `uri`
  `http://127.0.0.1:<Port>/api/gsi`, `timeout`/`buffer`/`throttle`/`heartbeat` (`GSI_*`), `auth.token`, Datenblöcke
  `GSI_DATA`. CS2 liest die Datei nur beim Start → Hinweis „CS2 neu starten“.
- Knopf im Reiter Ingame (nur am PC): `POST /api/gsi-setup` (mit `X-CS2-Tracker` wie alle Aktionen). Token
  `gsi_token` (zufällig, `secrets.token_urlsafe`) einmal erzeugt und in `config.json` gespeichert.
- Start der Live-Ansicht: `gsi_sync()` schreibt eine schon vorhandene Datei neu, wenn Port oder Inhalt nicht mehr passen
  (anderer `live_port` oder belegter Port), und meldet das in der Konsole. Ohne Token oder Datei passiert nichts.
- `parse_kv()` behandelt `//` nur außerhalb von Anführungszeichen als Kommentar (sonst zerfiel `"http://…"`).

## Empfang (`LiveHandler._gsi()`, `GameState`)

- **Ausnahme von den POST-Regeln:** CS2 schickt weder `X-CS2-Tracker` noch Cookies. Angenommen wird ein Paket nur von
  `127.0.0.1`/`::1` und mit dem richtigen `auth.token` (Vergleich mit `hmac.compare_digest`); aus dem LAN immer 403. Den
  Host prüft `_gsi()` nicht: welchen CS2 schickt, legt Valve fest, und eine fremde Webseite (auch per DNS-Rebinding)
  kennt das Token nicht. Höchstens `GSI_MAX_BYTES` (64 KB, sonst 413), kein JSON-Objekt = 400.
- `GameState.update()` hält den letzten Stand. Eigene Werte nur, wenn `player.steamid` = `provider.steamid`: tot zeigt
  CS2 den beobachteten Spieler (`spec`), der eigene letzte Stand (`me`) bleibt.
- **Namen kommen HTML-kodiert** (vom Nutzer im echten Spiel gesehen 01.12.2026: „->danzn<-“ als „-&gt;danzn&lt;-“,
  die Seite zeigte „-&GT;DANZN&LT;-“). `gsi_name()` dekodiert (`html.unescape`), die Seite kodiert wie überall mit `esc()`.
- Schaden/Kills/HS gibt CS2 nur für die laufende Runde (`round_totaldmg`, `round_kills`, `round_killhs`). Der Tracker
  zählt pro Runde mit (Maximum), nur in den Runden-Phasen `live`/`over` (zu Beginn der Kaufzeit könnten noch Werte der
  letzten Runde stehen) und nie im Aufwärmen. Rundennummer = `map.round + 1` aus `freezetime`/`live`; in `over` bleibt sie,
  egal wann CS2 den Zähler erhöht. ADR/HS % nur über abgeschlossene, mitbekommene Runden (`adr_n`).
- Bombentimer: Sobald `round.bomb` = `planted`, merkt sich `GameState` die Empfangszeit (`planted_at`); kommt in
  `phase_countdowns` die Phase `bomb` mit Restzeit, gilt die (aus dem Spiel statt aus dem Empfang). Snapshot
  `round.planted` = Sekunden seit dem Legen bezogen auf das Paket, daraus `bomb_timer` = `gsi_bomb()`: `{"left",
  "timer", "kit", "nokit"}` (Restzeit beim Paket, `BOMB_TIMER_S` = 40, `DEFUSE_S` Kit 5 s/ohne 10 s). Seite und
  Android-App zählen mit eigener Uhr weiter (`igBombLeft()`, alle 100 ms `igBombTick()`), so muss die Uhr des Handys
  nicht zum PC passen. Ohne Countdown von CS2 liegt der Timer um die Verzögerung von `buffer`/`throttle`
  (bis ~0,6 s) zu hoch.
- **Fertig gerechnet im Snapshot** (seit Phase 2 der App, `docs/android.md`): `clock` (`gsi_clock()`), `bomb_timer`
  (`gsi_bomb()`), `buy` (`buy_tip()`). Dashboard und App lesen nur diese Werte; Zeiten, Preise und Regeln stehen
  nur noch in Python (`page_consts()` liefert nur noch `BUY.half` für die Halbzeit-Lücke im Rundenverlauf).
- Rundenuhr: Bei jedem Wechsel der Runden-Phase merkt sich `GameState` den Beginn (`phase_at`), aber nur, wenn der
  Wechsel selbst zu sehen war (beim ersten Paket unbekannt → keine Uhr). Snapshot `round.since` wie `planted`;
  `round.left` = Restzeit aus `phase_countdowns`, falls CS2 sie für dieselbe Phase schickt (hat Vorrang). Die Kaufzeit
  misst der Tracker selbst (`freeze_len`, Wechsel Kaufzeit → Runde, nur 3–60 s), sonst `FREEZE_S`; Rundenzeit
  `ROUND_TIME_S` (beide pro Modus, Standardwerte von Valve, **ungeprüft**), über `page_consts()` als `CONST.ROUND`.
  Modi ohne Eintrag (Deathmatch, Arms Race) haben keine Uhr. Mit gelegter Bombe ist die Uhr aus (wie im Spiel), dann
  läuft der Bombentimer. `gsi_clock()` liefert `{"left", "phase"}` (Restzeit beim Paket) oder `null`. Ein gemeinsamer
  100-ms-Takt (`igTick100()`) zählt Uhr und Bombe weiter.
- Neues Match: andere Map, Aufwärmen nach gezählten Runden oder Rundenzähler springt zurück (`match` zählt hoch).
- `GET /api/gsi` = `{"state", "age", "setup"}` (`setup` mit Pfaden nur am PC). Jedes Paket geht als SSE-Ereignis `gsi`
  an alle Browser. Konsole: „CS2 sendet Ingame-Daten.“ und „Ingame: Match auf … erkannt.“
- Hinweise `here` = `gsi_tips()`: Map-Bilanz und die schwächsten `METRICS` (Abstand zum Richtwert, `metric_score()`) mit
  kurzen Texten aus `GSI_TIP_TEXT`, höchstens `GSI_TIPS`. Reicht die Menge auf der Map nicht (Mindestmenge aus `METRICS`),
  zählt der Wert über alle Maps („insgesamt“). Rating und K/D bewusst nicht. Pro Map zwischengespeichert, nach
  `Live.refresh()` neu.

## Anzeige (Reiter „Ingame“, nur Live-Ansicht)

- `TABS`/`TABS_MAIN` enthalten `ingame` nur bei `LIVE`; Handy-Leiste mit 5 Hauptreitern (`--nt`). `/ingame` leitet auf
  `/#ingame`. Kacheln, Formleiste und Karte „Letztes Match“ sind im Reiter ausgeblendet.
- `igHtml()`: Kopf (Map, Modus, Stand CT/T mit eigener Seite, Runde, Phase oder bei gelegter Bombe der Bombentimer
  oben mittig mit Balken: grün = ohne Kit entschärfbar, gelb = nur mit Kit, rot = zu spät; darüber die Rundenuhr
  m:ss, in der Kaufzeit grün, ab 10 s rot, Rundenverlauf mit Lücke
  zur Halbzeit), „Du“ (Geld, Ausrüstungswert, HP/Weste/Helm/Kit, Waffen mit Munition, Runde: Kills/Schaden, tot mit
  beobachtetem Spieler), Kaufen (in der Kaufzeit vor „Du“ und hervorgehoben), „Dieses Match“ (K/A/D, ADR, HS %, MVPs,
  Schaden pro Runde), Tipps für die Map. Ohne frische Daten (`GSI_STALE_S` = 30 s, Heartbeat 10 s) Erklärung,
  Zustand und Einrichtung (`igTick()` prüft alle 3 s).
- Neu gezeichnet wird nur `#ig` (`igDraw()`), nicht das ganze Dashboard. Beim Zurückkehren eines Hintergrund-Tabs
  holt `igLoad()` den Stand nach.
- Handy: Beginnt ein Match (`match` neu, Daten frisch), springt `igAutoTab()` einmal in den Reiter; wechselt man
  danach selbst, bleibt es dabei. Nicht bei offenem Match-Fenster.
- Kauf-Tipp `buy_tip()` (Snapshot `buy` = `{"k", "h", "t"}`, die Seite zeigt ihn mit `buyTip()` nur an) nur in Kaufzeit
  und Rundenende (dann für die nächste Runde), nur in `BUY_RULES["modes"]`. Regeln und Preise nur in Python (`BUY_RULES`): Pistolenrunde, letzte Runde vor dem
  Geld-Reset (Halbzeit, Ende der regulären Zeit, Verlängerung alle `ot_half`) → alles ausgeben, Geld ≥ voller Kauf →
  voll, Geld + Verlustbonus (`loss_base` + `loss_step` × `consecutive_round_losses`, höchstens `loss_max`) ≥ voller
  Kauf → sparen, sonst ab `force_min` Force-Buy oder sparen, darunter sparen. Teamgeld kennt man als Spieler nicht.

## Rating live und Ziele (Karte „Dieses Match“)

- `GameState._rating()`: `hltv_rating()` wie bei den Demos. Kills/Tode aus `match_stats` (ganzes Match, auch Runden vor
  dem Start des Trackers), Mehrfach-Kills aus den mitgezählten Runden (`rounds`), übrige Kills zählen als einzelne.
  Runden = beendete (`round_wins`, im Rundenende/Spielende die laufende mit), während `live` zählt die laufende mit
  (wie ein Live-Scoreboard: bis zum Tod gilt sie als überlebt). Snapshot `rating`, `rating_n`, `rating_full` (alle
  Runden mitgezählt). Nicht im Aufwärmen.
- Vergleich: Ø auf der Map (`here.map.rating`), ohne Matches dort Ø über alle (`here.all`, aus `gsi_tips()`).
- Ziele: `gsi_tips()` liefert laufende Ziele aus `goals_list()` (`status` „läuft“) als `here.goals`. Die Seite zeigt
  höchstens 2: Ziel, Wert in diesem Match (nur ADR, HS %, Rating, K/D live messbar, grün/rot gegen das Ziel) und den
  Stand seit Zielbeginn.
- Karte als 3 × 2-Raster (`.ig-st`): K/A/D, Rating ≈, K/D, ADR, HS %, MVPs.

## Kurzbilanz bei Spielende (`igEnd()`)

- Bei `map.phase` = `gameover` zeigt der Reiter Kopf, „Match vorbei“, „Dieses Match“ und Tipps (kein Kaufen/Gegner/Du).
  Ergebnis aus Stand und eigener Seite, K/A/D, MVPs, Rating ≈ gegen den Schnitt (Map, sonst insgesamt), ADR nur wenn
  > 0 (sonst nur HS %, siehe ADR-Frage unten), ungenutzte Granaten, die 3 besten Runden (nach Kills, dann Schaden),
  Hinweis auf die Demo (automatischer Download an/aus aus `#liveAuto`). Rein JS aus dem Snapshot; `done` enthält bei
  `gameover` alle Runden.
- `gsi_sim.py` beendet das Match bei 13 Siegen mit einem `gameover`-Paket. Geprüft 01.12.2026 (19 Runden, ADR/HS %/
  Granaten nachgerechnet, 375 × 812).

## Ungenutzte Granaten

- `GameState.update()`: im ersten eigenen Paket des Rundenendes (`over`) `rounds[n]["nade"]` = `gsi_nades()` (Granaten
  im Inventar, `ammo_reserve`, Flash bis 2), tot = `None` (dann zählt auch ein späteres Paket nicht). Zuschauen
  (fremder Spieler) setzt nichts.
- Snapshot `nades`: `rounds` (überlebte, mitgezählte Runden), `left` (Summe), `with` (Runden mit Rest), `now`
  (Inventar im laufenden Rundenende). Anzeige: in „Du“ im Rundenende „3 Granaten nicht geworfen: Flash ×2, Smoke“, in
  „Dieses Match“ die Summe.
- Geprüft 01.12.2026 mit `gsi_sim.py` (zwei Siege lebend mit Flash ×2 + Smoke = 6, Niederlage tot zählt nicht).
  **Ungeprüft im echten Spiel.** Die gleiche Kennzahl aus den Demos ist ein eigenes Thema (Idee in `CLAUDE.md`).

## Todesorte (Karte „Hier stirbst du als …“)

- `death_spots()` in `gsi_tips()`: eigene Tode (`positions.d`) aus den letzten `GSI_DEATHS_MATCHES` (20) Matches auf
  der Map, pro Seite zu Zellen von `GSI_DEATH_CELL` (128 Einheiten) verdichtet → `here.deaths = {"matches", "T": {"n",
  "cells": [[x, y, Ebene, Anzahl], …]}, "CT": …}`, häufigste zuerst. Unter 1 KB pro Map, das Handy braucht dafür nicht
  das ganze Payload.
- `igDeaths()`/`igDeathsDraw()`: Seite = `me.team`, Radarbild und Umrechnung wie die Heatmap (`radarFor()`,
  `radarBounds()`, `drawRadar()`), ohne Radarbild keine Karte. Punktgröße nach absoluter Anzahl (1 Tod klein, 4 doppelt
  so groß), häufigste Stelle weiß umrandet. Maps mit zwei Ebenen: je Ebene eine Karte (ungeprüft wie die Heatmap).
- Kaufzeit: Karte vor „Du“ (Zeit zum Ansehen), sonst am Ende des Reiters. Neu gezeichnet mit jedem `igDraw()`.

## Gegner-Wirtschaft (`enemy_econ()`, Karte „Gegner“)

- Als Spieler sieht man kein Geld der Gegner. `enemy_econ()` rechnet es pro Spieler nach: ab dem letzten Geld-Reset
  (`econ_segment()`: Halbzeit, Ende der regulären Zeit, Verlängerung alle `ot_half`, Startgeld `ECON.start` bzw.
  `ot_start`) Runde für Runde aus `map.round_wins` (Ergebnis mit Art: `_bomb`/`_defuse` = Bombenprämie, T verlieren mit
  `ct_win_defuse` = Bombenbonus `plant`). Verlustzähler selbst geführt: Start `start_losses` (1 → Verlierer der
  Pistolenrunde bekommen 1900), Niederlage +1 (Deckel `loss_max`), Sieg −`win_lowers` (CS2: um 1 statt auf 0).
  Kill-Prämien geschätzt (`kills_win`/`kills_loss`), Ausgaben aus der angenommenen Kaufart jeder Runde.
- Kaufart: Pistolenrunde; letzte Runde vor dem Reset oder eigener Matchpunkt → alles; letzte Runde gewonnen mit vollem
  Kauf → voll (Waffen behalten, `refill`); Geld ≥ `ECON.rifle` (Gewehr + Weste, ohne Kit/Granaten) → voll; nach
  gewonnener Pistolenrunde → Force; Geld + nächster Verlustbonus ≥ `rifle` → Eco; ab `force_min` → „Eco oder Force“
  (weitergerechnet wird mit Eco); sonst Eco.
- Snapshot `enemy` (`GameState._enemy()`): laufende Runde, im Rundenende und zur Halbzeit die nächste. Fehlt die gerade
  beendete Runde noch in `round_wins`, wird sie aus `round.win_team` + `round.bomb` ergänzt. Fehlt eine ältere Runde
  (Tracker zu spät gestartet), `level` = `unknown` → keine Karte. Nur in `BUY_RULES.modes`.
- `loss_gsi` = `consecutive_round_losses` der Gegner von CS2, nur zum Vergleich mit dem eigenen Zähler `loss` (steht
  klein in der Karte). **Ungeprüft:** ob CS2 dort die Serie oder die Bonusstufe meldet und ab wann `round_wins` die
  letzte Runde enthält; Einkommenswerte aus `ECON` (Valve-Standard). Beim ersten echten Match vergleichen.
- Karte „Gegner · Schätzung“ (`igEnemy()`) hinter „Kaufen“; Farbe aus eigener Sicht (Eco grün, Force gelb, voll rot).
  Bei Eco/„Eco oder Force“ und Schwäche Anti-Eco (`here.anti_eco` = [Runden, gewonnen] über alle Matches aus
  `econ.anti_eco`, Grenzen `ANTI_ECO_MIN` als `CONST.ANTI_ECO`, dieselbe Prüfung `antiEcoWeak()` wie in `tips()`)
  zusätzlich „nicht einzeln peeken“. Für die App liefert `gsi_tips()` dieselbe Prüfung fertig als `here.anti_eco_weak`.

## Testen

- `run_tests.py` → `gsi_tests()`: `GameState` mit Rundenfolge (Aufwärmen, Kaufzeit mit alten Werten, Tod mit
  beobachtetem Spieler, neues Match, Mapwechsel, Menü, Unsinn), Konfigdatei über `parse_kv()`, Einrichtung per HTTP,
  falsches/fehlendes Token, kaputtes JSON, zu groß, Paket und Einrichtung aus dem LAN abgewiesen, SSE-Ereignis, Zustand
  über HTTP, Map-Bilanz und Hinweise gegen `metric_values()`, Anpassung an neuen Port. `main()` biegt `cs2_game_dirs()`
  für alle Tests auf eine künstliche Installation um (nie den echten CS2-Ordner anfassen).
- Browser: Startkonfiguration `live-gsi` (Port 8745, `config.json` als Kopie in `%TEMP%/cs2tracker-gsi`, künstlicher
  CS2-Ordner dort, ohne LAN) → im Reiter Ingame „Einrichten“, dann `tests/gsi_sim.py 8745 <Temp>/cs2tracker-gsi/config.json
  de_anubis 2` schickt ein simuliertes Match (Kaufzeit, Bombe, Tod mit Zuschauen, Rundenende). Geprüft 01.12.2026 am
  Desktop und in 375 × 812 (automatischer Wechsel in den Reiter, Kauf-Karte, nach 30 s ohne Pakete „wartet“), ohne
  JS-Fehler; ADR und HS % gegen die gesendeten Werte nachgerechnet.
- Bombentimer geprüft 01.12.2026 mit `gsi_sim.py` (zählt pro Sekunde 1,0 herunter, Farben/Texte der drei Stufen in
  375 × 812).
- Vom Nutzer im echten Spiel geprüft (01.12.2026): Empfang und Anzeige funktionieren, `round.bomb` kommt auch als
  Spieler (Foto: „Bombe entschärft“ am Rundenende). Auf demselben Foto fehlte „noch … s“: Spieler bekommen
  `phase_countdowns` vermutlich nicht, der Bombentimer läuft dann über die eigene Zeitmessung.
- Handy-Kopf (Foto 01.12.2026): „Bombe entschärft · Runde verloren“ in einer Zeile ohne Umbruch drückte die Spalten
  CT/T auf wenige Pixel. Jetzt feste Spalten (`minmax(64px,1fr) minmax(0,1.5fr) minmax(64px,1fr)`), Ergebnis als
  Plakette, das Rundenende klein darunter.
- Rundenuhr geprüft 01.12.2026 mit `gsi_sim.py` (sendet wie das echte Spiel kein `phase_countdowns`): Kaufzeit 0:15
  grün, Runde ab 1:55 zählt sekundengenau herunter.
- Echtes Match (Bild vom Nutzer 01.12.2026, Mirage 8:1, Runde 10): `consecutive_round_losses` der CT = 8 nach Sieg in
  Runde 1 und 8 Niederlagen → CS2 meldet die Zahl **ohne Deckel** (eigener Zähler 5 = Höchstbonus, gekappt gleich).
  **ADR-Frage:** In 2 mitgezählten Runden mit Kills (HS % 67) stand ADR 0 → CS2 schickt `round_totaldmg` als Spieler
  vermutlich nicht oder immer 0. Noch nicht mit mitgeschriebenen Paketen bestätigt; bis dahin zeigt die Kurzbilanz ADR
  nur, wenn > 0.
- **Ungeprüft mit echtem CS2:** Rundenzeit/Kaufzeit-Werte pro Modus (`ROUND_TIME_S`, `FREEZE_S`), Bombentimer gegen
  die Explosion, Host-Zeile der Pakete, ob `round_totaldmg` gedeckelt
  ist, wann `map.round` hochzählt. Beim ersten echten Match die Pakete mitschreiben und hier
  nachtragen.
