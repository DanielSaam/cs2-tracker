# Dashboard (`dashboard_template.html`)

- `render_page()` ersetzt `/*__CONST__*/null` durch `page_consts()` (Richtwerte/Mindestmengen aus `METRICS`,
  `ALONE_M`, `OVERPEEK_S`, `SESSION_GAP_H`, `LATE_FROM`, `RANK_PREMIER`, `OVERVIEW_MIN`, z. B. für `WEEK_METRICS`) und
  statisch `/*__DATA__*/null` durch die Daten → `dashboard.html`.
- Reiter (`TABS`, `curTab`, Hash in der URL): alle gerendert, inaktive per CSS versteckt (Handler bleiben).
  Reiterwechsel ruft `render()` neu (Canvas misst Breite nur sichtbar).
- Stil „Taktik-HUD“: Überschriften, Reiter, Kachel-Zahlen in `--hud` (Bahnschrift, Linux Ersatzschriften). Kacheln
  mit METRICS-Schlüssel über `quality()` eingefärbt (`QUAL_MEH`), `formStrip()` = letzte 10 Matches, Highlights farbig
  nach Art. Farbe pro Reiter `--sec`, Icons `ICONS`/`ico()`, Kartentitel über `H2_ICONS`/`decorateTitles()`.
  `#bgArt` = Radar der gewählten/meistgespielten Map (`setBgArt()`). `sparkSvg()` (letzte 10 aus `perMatch`),
  CS Rating mit `csNextTier()`, Stufen-Bänder im Verlauf. `MAP_COLORS`/`mapColor()`, `mapThumb()`, `mapCard()`
  (Klick = Map-Filter).
- Trophäen (über alle Matches, filterunabhängig): `TROPHIES` (`TROPHY_GROUPS`, `f(m)`, `sum`+`goal`, `streak`),
  `RECORDS`, `trophyScan()` zeitlich (Trophäe gehört dem ersten Match). Schwellen vergleichen den gerundeten
  Anzeigewert. Clutches/Spezial-Kills aus Highlights. Live: `trophyState()` vor/nach `liveLoad()`, `trophyNews()`.
  Geprüft 30.11.2026 mit 10 Matches gegen Python.
- Match-Fenster: Kopf `.mhead`, Runden-Zeitstrahl (Ausgang `o`, Bombe `pl`), Highlight-Runden Klasse `rhl` (nicht
  `hl` – die gehört der Highlight-Liste). `profileHtml()` (über alle Matches), Spielstil aus `STYLE_RULES` ab 100 Runden.
- Bewegung: `animNext` ("data"/"tab"/keine), `playAnim()`, `countUp()`; aus bei `prefers-reduced-motion`.
- „Form am Abend“ nur im Dashboard (`sessionAgg`, < 3 h = gleicher Abend).
- Wochen-Rückblick (`weekReview`/`weekBlock`, `WEEK_METRICS`): ISO-Woche gegen 4 Wochen davor (sonst bis 20
  Matches), hervorgehoben ab `WEEK_MIN` = 3. Funktionstest in `run_tests.py` fehlt (nur Syntaxprüfung mit node).
