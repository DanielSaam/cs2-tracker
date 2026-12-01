# Spray und Granaten

## Spray (`spray_stats()`, Felder `spray`/`recoil_ref`, ab Datenversion 17)

- `fire_bullets` kommt pro Kugel (alle Spieler): `angles_x/y` = Schussrichtung inkl. Rückstoß, `origin_x/y/z` =
  Augenposition, `recoil_index` (= Kugel-Nummer, Nachkommastellen = abgeklungen nach Pause), `item_def_index`
  (7 AK, 60 M4A1-S, 16 M4A4, 10 FAMAS, 13 Galil, 34 MP9, 17 MAC-10 …), `inaccuracy`, `seed`.
  `bullet_damage` (nur Kugeln mit Schaden) hat dieselbe Richtung (`shoot_ang_x/y`) plus `aim_punch_x/y`.
- Schussrichtung = Blick-Tick-Prop + `aim_punch` (Faktor 1, Median 0,10°). Tick-Prop `aim_punch_angle` ist leer.
  Originalmuster = Ø (Schussrichtung − Blick) über durchgehende Salven aller Spieler (AK: ~10° hoch, dann links,
  dann rechts).
- Ziel einer Salve = Gegner, dessen Kopf (`_eye`) der ersten Kugel am nächsten liegt (≤ 8°), Ende bei Tod oder
  > 15°. Treffer = `bullet_damage` mit gleichem Tick ±1 und `recoil_index`.
- Echte Werte (10 Matches, AK): 94 Salven, Rückstoß nach oben 97 % ausgeglichen, zur Seite 40 %.
- Attrappe: `fire_bullets` aus Blick + `punch()`, mein Blick kompensiert mit `SPRAY_COMP` = 0,6.
- Ab Datenversion 18 (`spray_context()`): Salve = [Waffe, Distanz, Kugeln [dx, dy, Treffer, Ticks seit erster],
  Runde, Start-Tick, Ziel-ID, Ziel-Name, Ergebnis "k"/"d"/"kd"/""] (bis `SPRAY_RESULT_S` nach letzter Kugel).
  Replay-Runden haben `shots` = [Tick, Spieler, Yaw] (alle Spieler) für Schusslinien.
- Ab Datenversion 19: Kill zählt nur bis `SPRAY_KILL_TICKS` nach der letzten Kugel, eigener Tod nur bis zur nächsten
  eigenen Salve. Die tödliche Kugel gehört zur Salve (im Todes-Tick hat das Ziel schon 0 HP, `died_at` aus
  `player_death`). Geprüft: alle 57 Kill-Salven enden mit Treffer; 158 Salven gegen `player_death` 0 Abweichungen;
  Schusslinien-Richtung = seitlicher Fehler auf ~0,5°.
- Dashboard: `renderSprayList`, `drawSprayOne`, im Replay Panel `#rpSpray` und Zielmarkierung.

## Granaten (`grenade_paths()`, Feld `nades`, ab Datenversion 20)

- `parser.parse_grenades()`: pro Tick jede Granate (`grenade_type`, `grenade_entity_id`, `x/y/z`, `steamid`),
  ~1,5 Mio. Zeilen, ~3 s pro Match. Nur Klassen `…Projectile` fliegen (Rest = gehalten, ohne Position).
- entityids werden über Runden wiederverwendet → Tick-Lücke = neuer Wurf (`nade_segments()`). Smoke/HE-Projektil
  bleibt nach Detonation liegen → am Detonations-Tick abschneiden. Zuordnung über entityid und Tick; Feuer
  (`inferno_startburn`) hat eigene entityid → über Werfer und Tick (Projektil endet 0–8 Ticks davor).
- Wurfposition/Blick einen Tick vor dem ersten Projektil-Tick (≤ 35 Units zum ersten Flugpunkt), `is_airborne` für
  Sprungwürfe. Von oben gerade Abschnitte → Ramer-Douglas-Peucker (`NADE_PATH_EPS`), Ø 3 Punkte pro Wurf.
- Geprüft mit 10 Demos: alle eigenen Detonationen 1:1, Flash-Wirkung = `flash_stats`, HE/Molotov-Schaden =
  `util_damage` (HE-Direkttreffer im Flug = 1 Schaden → Fenster ab Wurf). Offen: ob `setpos`/`setang` aus `o` im
  Spiel die Wurfposition trifft (Z = Füße).
- Dashboard: Reiter „Granaten“ (`setupNades`, `drawNades`, Stammgranaten `nadeClusters`, Umkreis `NADE_CLUSTER`).
- Ab Datenversion 22: `parse_grenades()` nur einmal pro Demo (`nade_throws()` = alle Würfe mit Detonation über
  `nade_end()`), daraus `grenade_paths()` (eigene) und Replay-`fly` pro Runde (`nade_flights()`): k, p, t = Wurf-Tick,
  l, q = [dTick, x, y, …], vereinfacht mit `simplify_timed()` (≤ `NADE_FLY_EPS`), letzter Punkt = Detonation.
  Geprüft mit 3 Demos: alle 735 Detonationen haben eine Flugbahn, die dort endet.
- Wirkungsdauer im Replay (`nades` t…e): Smoke bis `smokegrenade_expired` = 22,06 s (Ersatz 22 s), Molotov
  `inferno_expire` (5–7 s), Decoy `decoy_detonate` (~15 s). Ende-Events über entityid UND erstes Ende danach
  zuordnen (IDs kommen wieder). Der Generator vergibt entityids deshalb mehrfach (`r % 4`).
- Replay: `drawReplay()` zeichnet Spur + fliegende Granate (Farbe `NADE_COL`, Rand = Team), nach Landung
  `NADE_TRAIL_S` ausblenden; Smoke/Molotov mit Restzeit-Ring (`timerRing`), Smoke blasst in den letzten
  `SMOKE_FADE_S` aus, Seitenleiste `#rpUtil`.
