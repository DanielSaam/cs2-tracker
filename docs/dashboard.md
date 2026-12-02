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
- Direkt-Link `#m=<Datei>&r=<Runde>&t=<Tick>` (`openDeepLink()`, für die Android-App): `docs/android.md`.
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
- **Startseite (Stufe 2):** `render()` verzweigt mit `N = narrow()` (läuft bei jeder Breitenänderung neu). Oben
  `lastCard()` = letztes Match des Filters groß (Ergebnis, K/D/A, ADR, HS %, Rating mit Abstand zum Schnitt der 10
  davor, beste 3 Highlights `.lch`, CS Rating), darunter die Formkurve (Rating der letzten 10, Punkte = Ergebnis, Tippen
  öffnet das Match; ersetzt die Formleiste). Dann CS-Rating-Kachel, Gesamtbild des Coaches gekürzt (`ovRead`,
  „Weiterlesen“ nur bei abgeschnittenem Text) und Ziele. Übrige Kacheln und der Rest der Übersicht hinter „Mehr
  Details“ (`ovMore`, `.ovmore`); beim Aufklappen `drawTrend()` neu, weil das Canvas versteckt keine Breite hat.
- Match-Fenster: Tippen auf eine Runde wählt sie für die Rundenkarte `#rsel` (`rselShow()`, Fakten aus `facts(i)`,
  dieselben wie im Tooltip am PC), seitlich wischen (`SWIPE_PX`, Touch-Ereignisse, `touch-action:pan-y`) oder ‹ ›
  wechselt die Runde, „▶ Replay ab Runde“ und „★ Zum Highlight“ starten das Replay. Am PC startet der Klick weiter
  direkt das Replay.
- Replay mit Touch: zwei Finger zoomen (`RP.pinch`), ein Finger wischt bei ganzer Karte die Runde weiter (`RP_SWIPE` =
  Anteil der Kartenbreite), vergrößert verschiebt er. `setPointerCapture` in try (wirft bei schon beendetem Zeiger).
  Hinweise per `@media(pointer:coarse)` (`.rp-touch` statt Tastenkürzel), hochkant Tipp „quer halten“ (`.rp-rot`).
- Quer (`@media(orientation:landscape) and (max-height:520px)`, z. B. 812 × 375): Fenster ohne Rand; im Replay
  (`.modal.rpm`) Grid mit Karte links über die volle Höhe (`#rpBody`/`.rp-wrap` als `display:contents`, Zeilen
  `repeat(5,auto) minmax(0,1fr)`, die Spieler-Spalte scrollt), Rundenleiste einzeilig mit seitlichem Scroll (aktuelle
  Runde wird hineingescrollt). Quer gilt `narrow()` nicht (über 700 px): Übersicht und Match-Fenster wie am PC.
  `closeMatch()` rendert neu, wenn sich die Breite seit dem letzten `render()` geändert hat (`renderWidth`).
- `window.onresize` nur über `onWidth()`: Handy-Browser lösen beim Scrollen `resize` aus (Adressleiste), das komplette
  Neuzeichnen setzte sonst Animationen und offene Menüs zurück.
- Geprüft in 375 × 812 (alle Reiter ohne Überbreite, Canvas mit doppelter Auflösung, Match-Fenster, Replay),
  812 × 375 (Replay quer ohne Seiten-Scroll) und 1400 px (unverändert). Am 01.12.2026 vom Nutzer auf dem echten Handy
  durchgetestet (Startseite, Reiterleiste, Rundenkarte mit Wischen, Replay hochkant/quer mit Wischen und
  Zwei-Finger-Zoom, Live-Verbindung): alles in Ordnung.
