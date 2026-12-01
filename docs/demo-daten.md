# Demo-Daten: Auswertung und Eigenheiten echter Demos

Nachschlagen bei Arbeit an `analyze_demo()` und den Stats. Granaten/Spray: `docs/spray-granaten.md`.

## Grundlagen

- Rundenzuordnung über `round_officially_ended` (Fallback `round_end`), Warmup über `round_announce_match_start`.
  Teams pro Runde aus `parse_ticks(["team_num"])` am Rundenende (Seitenwechsel!).
- `round_officially_ended` kommt pro Runde doppelt mit gleichem Tick → Grenzen immer deduplizieren.
- Spieldatum aus `.dem.info` (Protobuf, Feld 2 = matchtime), sonst Dateidatum (`date_src`).
- `.dem.gz`/`.bz2`: Temp-Datei aus `mkstemp()` muss geschlossen werden, sonst bleibt sie unter Windows gesperrt.
- `demo_gototick <tick>` landet in CS2 an der Parser-Tick-Position (vom Nutzer bestätigt 01.12.2026).
- Vorhanden, noch ungenutzt: Tick-Props `balance`, `armor_value`, `is_alive`. `velocity_X` ist unbrauchbar (riesige
  Werte, oft leer).

Mit echten Demos bestätigt (29.11.2026, de_mirage): Grund-Stats, Spielerauswahl, Heatmap-Grundriss,
Treffer-Zuordnung (unabhängig vom Waffennamen, CS2 benennt Waffen bei Schuss und Treffer unterschiedlich), alle
genutzten Event-Felder (`user_velocity_X/Y` = Positionsdifferenz, `attacker_/user_X/Y/Z`, alle Kill-Flags, Granaten
mit `x/y/z`/`entityid`, Bomben-Events mit Position), Tick-Props `yaw`, `health`, `team_num`.

## Events und Props

- `player_death` liefert zusätzlich `distance` (Meter, deckt sich mit `duel_bucket()`), `attacker_name`,
  `user_name`, `assister_X/Y/Z`.
- `active_weapon_name` (Anzeigename „AK-47“) ist am Todes-Tick des Opfers schon leer → einen Tick vorher lesen.
  Messer heißen uneinheitlich (`knife_t`, Skin-Namen) → `weapon_group()` fasst Messer und Granaten zusammen.
- `player_blind`: gleicher Tick und gleiche `entityid` wie `flashbang_detonate`. `entityid` wird über Runden
  wiederverwendet → über (Tick, entityid) zuordnen. Tote (Zuschauer) werden auch „geblendet“ → über `health`
  filtern. Dauer zweigeteilt (unter 0,8 s / 2–5 s), wirksam ab 1 s (`FLASH_MIN_S`). `assistedflash` zählt auch
  Kills kurz nach Ablauf von `blind_duration`.

## Schaden (`hurt_damage()`, ab Datenversion 24)

`player_hurt.dmg_health` ist bei ~25 % der Treffer um 1 zu klein (abgerundet), `health` (Rest-Leben danach) stimmt
mit der Tick-Prop. Geprüft 01.12.2026 mit 11 Demos: Leben aus `health`-Differenzen = Tick-Prop in allen 416.189
Replay-Bildern (mit `dmg_health` nur 91 %). Aller Schaden (ADR, Utility, Scoreboard, Replay) = Rest-Leben vorher −
`health`; unabhängig nachgerechnet (Teams über `team_num`): gleich. Eigener Schaden ändert sich um −10 bis +9 pro
Match. `hitgroup` kommt als Text (`head`, `chest`, `stomach`, `generic`, …).

## Wirtschaft

`current_equip_value` bei `buytime_ended` (20 s nach `round_freeze_end`) ist stabil und enthält behaltene Waffen.
Messpunkt über den Rundenstart zuordnen, nicht über `round_of(buytime_ended)`. Schwellen pro Team-Schnitt:
Eco < 2000, Halb < 4000, sonst voll; Pistole = erste Runde einer Hälfte ≤ 1200.

## Crosshair Placement

Sichtbarkeit aus Tick-Prop `approximate_spotted_by` (SteamIDs, die den Spieler sehen). Augen-/Kopfhöhe 64 Units
stehend, 46 geduckt (`duck_amount`); mit One-Tap-Headshots geprüft (Median −0,1°). `pitch` positiv = nach unten.
Spray-Headshots liegen ~7 Units tiefer (Rückstoß) → nie mit allen Headshots kalibrieren. ~20 % der Kills ohne
Sichtkontakt davor (Smoke, Wallbang, teilweise sichtbar) – gewollt. Abfrage alle 2 Ticks im Rundenfenster ~2 s pro
Match (Attrappe deutlich langsamer).

## Rundenausgang (`round_outcome()`, Felder `o`/`pl` in `rounds_detail`, ab Datenversion 21)

`round_end.reason` kommt als Text: `bomb_exploded`, `bomb_defused`, `t_killed`, `ct_killed`, `time_ran_out`
(`target_saved` und Zahlencodes als Rückfall) → explode/defuse/elim/time. `pl` = `bomb_planted` in der Runde.
Geprüft 30.11.2026 mit 10 Demos: alle 211 Runden und Bomben stimmen, Runden pro Seite = `t_won`/`ct_won`.

## Tode im Kontext (`death_context()`, Feld `death_ctx`, ab Datenversion 16)

Pro eigenem Tod: Runde, Sekunden seit eigenem Kill (≤ `OVERPEEK_S`, gleicher Tick zählt nicht), Abstand zum
nächsten lebenden Mitspieler (−1 = keiner), getradet. Mit 4 Demos nachgerechnet (`is_alive` statt `health`): 61/61.
Echte Werte (10 Matches): 50 % allein (> 15 m), davon 6 % getradet; 13 % bis 3 s nach eigenem Kill.
Die Attrappe setzt `health` toter Spieler bis Rundenende auf 0.

## Highlights (`find_highlights()`, `SPECIAL_KILLS`)

Ab Datenversion 25 zählt jeder Deagle/R8-Headshot als Spezial-Kill (20 Punkte, mehrere → „2× Deagle-Headshot“).
Echte Demos: 11 Deagle-Headshots in 11 Matches, alle in den Highlights.

## CS Rating und Match-Art

- Event `rank_update` am Matchende, pro Spieler (`rank_old`, `rank_new`, `rank_change`, `rank_type_id` 11 = Premier,
  12 = Competitive, 7 = Wingman, `num_wins`). 0 = kein sichtbares Rating; nach Platzierung ist nur `rank_old` 0.
  Premier: `rank_new` = `rank_old` des nächsten Matches (Lücken = fehlende Demos). Farbstufen `CS_TIERS` im Dashboard.
- `match_mode()`: Premier mit 9 Demos bestätigt (Servername „Valve Counter-Strike 2 …“, `rank_type_id` 11).
  FACEIT (über „faceit“ in `server_name` oder Pfad) ungeprüft, Competitive/Wingman nur mit der Attrappe.

## Attrappe (`tests/demoparser2.py`, `tests/gen_demos.py`)

- Nie über Sets von Strings iterieren, wenn davon Zufall abhängt (`sorted()` davor), sonst ändern sich Testdaten pro
  Prozess. Zufall nur mit int-Seeds (`hash()` von Strings ändert sich pro Prozess).
