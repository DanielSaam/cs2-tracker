# Radar-Karten und 2D-Replay

## Radar (`Vpk`, `radar_infos()`, `ensure_levels()`)

- Echte Radar-Karten aus `game/csgo/pak01_dir.vpk`, einmalig als PNG nach `maps/` (Valves Bilder, nicht committen),
  gemerkt in `maps/radar.json` (auch Maps ohne Radar, neu bei geänderter VPK).
- Übersicht `resource/overviews/<map>.txt` (KeyValues, `parse_kv`): `pos_x`, `pos_y`, `scale`, `verticalsections`
  → `split` (Ebenengrenze, `ensure_levels()` überschreibt `LEVELS`).
- Bild `panorama/images/overheadmaps/<map>[_lower]_radar_psd.vtex_c`: Defuse-Radare Format 28 (BGRA8888), 1024²,
  eine Stufe, LZ4-Block hinter dem Ressourcen-Teil (`vtex_decode`). DXT5 (cs_italy u. a.) wird nicht gelesen.
- `box` = deckende Pixel (Alpha ≥ 100); die `inset_*`-Werte der Übersicht passen nicht (Nuke 0,33).
- Dashboard: `radarFor()`/`drawRadar()`, Bildpixel = ((x − pos_x)/scale, (pos_y − y)/scale). Ohne Bild Grundriss
  aus den Laufwegen (Tabelle `walk`).
- Geprüft 29.11.2026 mit 10 Demos: Positionen auf deckenden Pixeln (Mirage, Dust2, Inferno, Anubis, Cache 100 %,
  Ancient 99 %, Cobblestone 86 %). Browser-Prüfung über `python -m http.server` (`file://` geht im Browser-Bereich nicht).
- Offen: untere Ebenen (Nuke −495, Vertigo 11700, Train −50) noch nicht mit echter Demo angesehen.

## 2D-Replay (`replays/<sha1>.js`)

- JSONP (lädt auch über `file://`), 4 Bilder/s.
- Ab Datenversion 23 pro Runde `hits` = [Tick, Opfer, Angreifer, Schaden, Kopf] (Schaden aus `hurt_damage()`) und
  `blind` = [Tick, Spieler, Dauer in Ticks] (nur Lebende). Granaten `fly`/`nades` und `shots`: `docs/spray-granaten.md`.
- Dashboard: Leben aus `hits`, HP-Ring, Schadenszahlen, Treffer-Blitz, Blend-Schein, Laufspur (`RP_TRAIL_S`),
  Zeitlupe um eigene Kills/Tode (`rpSlowNow()`), Marker über dem Slider (`rpMarks()`, Klick = `RP_JUMP_LEAD_S`
  davor), Tasten N/P = Kill vor/zurück. Optionen in `localStorage` (`cs2_rp_opts`).
- Zoom/Verschieben: `RP.view` = {z, fx, fy} (Mittelpunkt als Anteil der Kartenfläche, am Rand begrenzt). `drawReplay()`
  baut daraus ein gezoomtes `V` (sx/sy/unit); Punkte, Linien und Schrift bleiben gleich groß, Smoke-/Feuerradien
  wachsen mit. Gezoomt wird die Radar-Karte direkt gezeichnet (schärfer), ohne Radar das gecachte Bild skaliert.
  „Folgen“ (`opt.follow`, Taste F) zentriert auf den eigenen Spieler (nach dem Tod Todesort) und wechselt die Ebene
  mit; Ziehen schaltet es aus. Mausrad, +/−, Doppelklick, 0 = ganze Karte.
- Rundenleiste (`rpRoundStrip()`) ersetzt die Rundenauswahl: aus `m.rounds_detail`, wenn die Rundenzahl passt, sonst
  aus den Replay-Daten. Geprüft 01.12.2026 (Mirage, 30 Runden): Kills/Tod/Sieg pro Runde aus beiden Quellen gleich,
  Summe Kills = Match-Kills (31).
