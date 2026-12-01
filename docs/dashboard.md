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

## Handy-Layout (bis 700 px Breite)

- Eine Vorlage für alle Größen: Handy-Regeln im CSS-Block `@media(max-width:700px)` am Ende von `<style>`, im JS
  `narrow()` mit derselben Grenze (Test prüft beides).
- **Ursache der Überbreite (behoben 01.12.2026):** `main`, `.tab.on` und `.modal` sind Grids; ohne
  `grid-template-columns:minmax(0,1fr)` zog die Mindestbreite der Matches-Tabelle (818 px) die Spalte und damit
  Kacheln, Reiter und Formleiste auf 876 px. Neue Grid-Container immer mit `minmax(0,1fr)`.
- `wrapTables()` (nach `render()` und `openMatch()`) legt Tabellen außerhalb von `.scroll`/`.split > *` in `.tw`
  (eigener seitlicher Scroll). Auf dem Handy bleibt die erste Spalte stehen (`position:sticky`).
- Reiter: `TABS_MAIN` (Übersicht, Matches, Aim, Clips) in der Leiste unten, Kurznamen aus `TAB_SHORT`, die übrigen
  (`.sec`) im Menü „Mehr“ (`tabsOpen`, `setTabsOpen()`, Tipp daneben schließt). Reiterwechsel springt nach oben.
- `#app` bekommt `t-<Reiter>`: Kennzahlen-Kacheln und Formleiste nur in der Übersicht. Filter hinter „⚙ Filter“
  (`header.fopen`), Profil-Chips und Formleiste seitlich wischbar.
- Matches-Tabelle als Karten (CSS-Grid pro `tr`, Beschriftung aus `data-l` der Zellen). Sortieren per Spaltenkopf
  gibt es dort nicht (Kopf ausgeblendet).
- Match-Fenster und Dialoge über den ganzen Bildschirm (`.mhead`-Ränder passend zum kleineren Innenabstand).
- Highlights (`.hl`): auf dem Handy zwei Spalten (Punkte, Text), Knöpfe in eigener Zeile darunter; vorher
  quetschten drei Knöpfe den Text auf wenige Pixel. Konsolen-Knöpfe („1. Demo laden“/„2. Zur Stelle“) nur am PC
  (`!REMOTE`), auch bei den Salven im Spray-Reiter.
- `window.onresize` nur über `onWidth()`: Handy-Browser lösen beim Scrollen `resize` aus (Adressleiste), das komplette
  Neuzeichnen setzte sonst Animationen und offene Menüs zurück.
- Geprüft in 375 × 812 (alle Reiter ohne Überbreite, Canvas mit doppelter Auflösung, Match-Fenster, Replay) und
  1400 px (unverändert). Ungeprüft: echte iOS-Safari-Eigenheiten (Safe Area, Adressleiste).
