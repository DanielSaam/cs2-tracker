# CS2 Tracker

Wertet deine CS2-Demos lokal aus und zeigt deine Entwicklung in einem Dashboard.
Es braucht keinen Account und keine API. Alles bleibt auf deinem PC. Läuft unter Windows und Linux.

## Installation (empfohlen)

Fertige Programme gibt es unter [Releases](https://github.com/DanielSaam/cs2-tracker/releases). Python ist dabei
schon enthalten, du musst nichts weiter installieren.

- **Windows:** `CS2-Tracker-Setup-<Version>.exe` herunterladen und ausführen. Es braucht keine Adminrechte, das Programm
  landet in `%LOCALAPPDATA%\Programs\CS2-Tracker`. Danach im Startmenü **CS2-Tracker** starten. Ohne Installation geht es
  auch: `…-windows-x64-portable.zip` entpacken und `CS2-Tracker.exe` starten.
  Windows SmartScreen warnt beim ersten Start, weil das Programm nicht signiert ist: **Weitere Informationen** →
  **Trotzdem ausführen**.
- **Linux:** `CS2-Tracker-<Version>-linux-x64.tar.gz` entpacken und `./CS2-Tracker/CS2-Tracker` starten.

Das Programm macht beim Start dasselbe wie `live.bat` unten: Matches laden, auswerten und die Live-Ansicht im Browser
öffnen. Das Konsolenfenster ist der Server, schließen beendet ihn. Alle Optionen gehen auch hier, z. B.
`CS2-Tracker.exe --rebuild`. Im Startmenü gibt es zusätzlich Einträge für Datenordner, Sicherung und Wiederherstellung.
Deine Daten liegen im [Datenordner](#datenordner) und bleiben bei Updates und bei der Deinstallation erhalten.

**Updates:** Oben in der Leiste steht die installierte Version. Gibt es eine neue, wird daraus **⬆ Update x.y.z**. Ein
Klick zeigt, was neu ist. Mit der Windows-Installation genügt **Jetzt aktualisieren**: Der Tracker sichert deine Daten,
lädt das Setup, prüft es gegen die Prüfsumme im Release, installiert es und startet neu. Die Seite lädt von selbst neu.
Die ZIP-, Linux- und Quellcode-Variante bekommen einen Link zur Download-Seite.

Wer am Tracker selbst arbeiten will, nimmt den Quellcode (unten).

## Einrichtung aus dem Quellcode unter Windows (einmalig)

1. **Python von python.org** installieren (am besten 3.13). Beim Setup „Add python.exe to PATH“ und den „py launcher“ anhaken.
   Ein Python aus MSYS2, Cygwin oder ähnlichen Umgebungen funktioniert nicht. `start.bat` ignoriert es.
2. Diesen Ordner irgendwo ablegen, z. B. `Dokumente\cs2-tracker`.
3. `start.bat` doppelklicken. Beim ersten Start wird im Ordner eine eigene Python-Umgebung (`.venv`) angelegt
   und `demoparser2` dort installiert. An deinem System-Python ändert sich nichts.

## Einrichtung aus dem Quellcode unter Linux (einmalig)

1. Python ab 3.10 mit venv-Modul. Unter Debian/Ubuntu: `sudo apt update && sudo apt install python3-venv`
   (Fedora, Arch und openSUSE haben es meist schon dabei).
2. Ordner ablegen, im Terminal hineinwechseln und `./start.sh` starten. Beim ersten Start wird `.venv` angelegt
   und `demoparser2` installiert (ca. 150 MB).

Für alle `.bat`-Befehle unten gibt es gleichnamige `.sh`-Skripte: `./start.sh`, `./live.sh`, `./reset.sh`, `./backup.sh`, `./restore.sh`, `./diagnose.sh`, `./test.sh`.
Optionen funktionieren genauso, z. B. `./start.sh --rebuild`. Der CS2-Ordner wird in den üblichen Steam-Installationen
gefunden (`~/.local/share/Steam`, `~/.steam/steam`, Flatpak und Snap) samt weiterer Steam-Bibliotheken.
Liegt der Ordner bei Dual-Boot auf einer gemeinsamen Partition, legt Linux eine eigene Umgebung `.venv-linux` an.

## Benutzung

1. Steam starten (CS2 geschlossen lassen).
2. `start.bat` starten. Der Tracker lädt deine neuen Matches von Steam herunter, liest sie ein und öffnet das Dashboard im Browser.

Die Stats landen in `cs2stats.db`. Du kannst Demos danach löschen, die Werte bleiben gespeichert.

### Datenordner

Alles, was der Tracker speichert, liegt getrennt vom Programm in einem eigenen Datenordner:
`config.json`, `cs2stats.db`, `dashboard.html` und die Ordner `replays`, `maps`, `backups`, `clips` und `demos`.

- Windows: `%LOCALAPPDATA%\CS2-Tracker` (z. B. `C:\Users\<Name>\AppData\Local\CS2-Tracker`)
- Linux: `~/.local/share/cs2-tracker` (bzw. `$XDG_DATA_HOME/cs2-tracker`)

`start.bat --data-dir` zeigt den Ordner an und öffnet ihn. Mit der Umgebungsvariable `CS2_DATA_DIR` lässt sich ein
anderer Ordner nutzen. Ältere Versionen haben alles neben `cs2tracker.py` abgelegt: Beim ersten Start zieht der
Tracker diese Daten automatisch um und hinterlässt dort `DATEN_UMGEZOGEN.txt` mit dem neuen Ort.

### Live-Ansicht

`live.bat` (oder `start.bat --serve`) macht zuerst dasselbe wie `start.bat` und läuft danach als kleiner Server weiter.
Das Dashboard öffnet sich unter `http://127.0.0.1:8730/` und aktualisiert sich von selbst:

- Neue Demos im CS2-Ordner (oder in `demo_folders`) werden alle 10 Sekunden gesucht und sofort ausgewertet. Das gilt auch
  für Demos, die du im Spiel herunterlädst. Ein Hinweis unten im Dashboard zeigt das neue Match.
- Ist `auto_download` an, fragt der Tracker kurz nach dem Schließen von CS2 und noch einmal 5 Minuten später bei Steam
  nach neuen Matches, sonst alle 20 Minuten. Während CS2 läuft, lässt Steam keinen Download zu.
- Oben im Dashboard: Status, **Jetzt prüfen** (Steam fragen und neue Demos auswerten), **Sichern**, **Neu auswerten**
  und der Schalter für den automatischen Download.
- Das Konsolenfenster muss offen bleiben. Beenden mit Strg+C. Der Server ist nur auf diesem PC erreichbar, außer du
  gibst ihn fürs Handy frei (siehe unten).
- `dashboard.html` wird weiterhin bei jeder Änderung neu geschrieben und funktioniert auch ohne Server.

**Auf dem Handy ansehen:** Oben im Dashboard auf **📱 Handy** klicken, „Dashboard im WLAN freigeben“ anhaken und
**Neues Gerät koppeln**. Den QR-Code mit der Handy-Kamera scannen (oder die angezeigte Adresse öffnen und die PIN
eintippen). Die PIN gilt 5 Minuten für ein Gerät. Danach bleibt das Handy gekoppelt, bis du es in derselben Liste
entfernst. Auf dem Handy kannst du alles ansehen, aber nichts auslösen (keine Clips, kein Coach, keine Ziele, kein
Download). Handy und PC müssen im selben WLAN sein. Fragt Windows nach der Firewall, nur „Private Netzwerke“
erlauben. Von unterwegs geht es z. B. mit Tailscale auf PC und Handy, ohne Portfreigabe im Router.

### KI-Coach (optional, lokal)

Ein lokales Sprachmodell schreibt zu einem Match eine kurze Analyse: bis zu drei Schwerpunkte mit konkreter Übung und
was gut lief. Die Zahlen rechnet der Tracker selbst. Das Modell bekommt nur ein fertiges Fakten-Paket (deine Werte,
Schnitt der Matches davor, auffällige Runden) und formuliert daraus den Text. Danach prüft der Tracker jede Zahl der
Antwort. Steht eine nicht in den Fakten, fragt er einmal nach. Bleibt sie stehen, zeigt das Dashboard einen Hinweis.

- Nötig ist ein lokaler Server mit OpenAI-kompatibler Schnittstelle: [Ollama](https://ollama.com), der Server von
  llama.cpp oder LM Studio. Nichts verlässt deinen PC.
- In `config.json` das Modell eintragen, z. B. `"coach_model": "gemma4-32k"`, bei Bedarf auch `coach_url`.
- In der Live-Ansicht entsteht der Bericht automatisch für jedes neue Match, aber nur bei geschlossenem CS2,
  damit das Modell dem Spiel keinen Grafikspeicher wegnimmt. In der Match-Ansicht gibt es **Coach fragen** bzw.
  **Neu erzeugen**. Ein Klick auf „Runde N“ im Text startet das 2D-Replay dieser Runde.
- Ohne Live-Ansicht: `start.bat --coach` (neuestes Match) oder `start.bat --coach <Demo-Datei>`.
- **Gesamtbild** (Übersicht, ab 10 Matches): Der Tracker bewertet deine letzten 30 Matches anhand fester Richtwerte
  (dieselben wie bei „Woran du arbeiten kannst“) und der Datenmenge und sortiert die größten Schwächen und Stärken.
  Der Coach erklärt daraus einen Hauptschwerpunkt, wie die Schwächen zusammenhängen, den Trend und schlägt ein
  messbares Ziel vor. In der Live-Ansicht entsteht es neu, sobald 5 neue Matches dazugekommen sind, oder per
  **Neu erzeugen**. Ohne Live-Ansicht: `start.bat --coach-overview`.
- **Ziele**: Den Vorschlag des Coaches übernimmst du mit einem Klick, eigene Ziele legst du darunter an (Kennzahl,
  Zielwert, Anzahl Matches). Gezählt werden die Matches nach dem Anlegen. Der Fortschritt aktualisiert sich mit jedem
  neuen Match („auf Kurs“, am Ende „erreicht“ oder „verfehlt“). Ziele anlegen und löschen geht nur in der Live-Ansicht.
- Denk-Modelle (Gemma 4, Qwen 3 …) schreiben sonst erst seitenweise Überlegungen. Der Tracker schaltet das mit
  `"coach_reasoning": "none"` ab. Mit Gemma 4 26B auf einer RTX 4080 Super dauert ein Bericht rund 10 s.

### Automatischer Download

Beim ersten Start fragt der Tracker einmal, ob er neue Matches automatisch von Steam laden soll. Die Antwort steht danach
in `config.json` (`auto_download`). Der Tracker nutzt dafür deinen laufenden Steam-Client: kein Passwort, kein API-Key,
keine zusätzliche Software. Er meldet sich kurz als CS2 an (Steam zeigt dich ein paar Sekunden als „spielt CS2“)
und fragt deine letzten 8 Matches ab (Premier, Competitive, Wingman). Fehlende Demos landen wie ein Download im
Spiel im CS2-Ordner `replays`, inklusive `.dem.info`. CS2 zeigt sie also auch unter **Deine Matches** als heruntergeladen.

- Während CS2 läuft, geht der Download nicht (Steam erlaubt nur eine Sitzung als CS2). Der Tracker meldet das
  und arbeitet mit den vorhandenen Demos weiter.
- Valve löscht Demos nach etwa 4 Wochen, und Steam liefert nur die letzten 8 Matches. Wer mehr spielt, sollte den
  Tracker zwischendurch starten.
- Von Hand geht es weiterhin: In CS2 oben auf das TV-Symbol, **Deine Matches**, **Demo herunterladen**.
  Doppelt geladen wird nichts.
- FACEIT-Demos werden nicht automatisch geladen.

## config.json

Liegt im [Datenordner](#datenordner).

| Feld | Bedeutung |
|---|---|
| `steamid64` | Deine SteamID64. Beim ersten Lauf wählst du dich aus einer Liste der Spieler aus deinen Demos aus. Neu wählen mit `start.bat --choose-player`. |
| `auto_detect_cs2_replays` | Sucht den CS2-Replay-Ordner automatisch in deinen Steam-Bibliotheken. |
| `demo_folders` | Weitere Ordner mit Demos, z. B. FACEIT-Downloads (`.dem.gz` geht auch). Unter Windows mit doppeltem Backslash schreiben: `"D:\\Demos"` |
| `open_dashboard` | Dashboard nach dem Lauf automatisch öffnen. |
| `update_check` | Die Live-Ansicht fragt alle 6 Stunden bei GitHub nach einer neuen Version (Standard: an). Übertragen wird dabei nichts außer der Programmversion. |
| `auto_download` | Neue Matches beim Start von Steam laden (`true`/`false`). `null` = beim nächsten Start einmal fragen. |
| `download_folder` | Ziel für Downloads. Leer = CS2-Ordner `replays`. |
| `live_port` | Port der Live-Ansicht (Standard 8730). Ist er belegt, nimmt der Tracker den nächsten freien. |
| `lan_access` | Live-Ansicht im WLAN freigeben (Standard `false`, im Dashboard unter **📱 Handy** schaltbar). |
| `lan_devices` | Gekoppelte Geräte. Wird vom Tracker gepflegt, nicht von Hand ändern. |
| `coach_model` | Modell für den KI-Coach, z. B. `gemma4-32k`. Leer = Coach aus. |
| `coach_url` | Adresse des KI-Servers, Standard `http://127.0.0.1:11434/v1` (Ollama). llama.cpp: meist `http://127.0.0.1:8080/v1`. |
| `coach_auto` | Live-Ansicht: Bericht für neue Matches automatisch erzeugen (Standard `true`). |
| `coach_reasoning` | Wird als `reasoning_effort` mitgeschickt, Standard `"none"` (Denk-Modus aus). `""` = nicht mitschicken. |
| `coach_timeout` | Sekunden, die der Tracker auf eine Antwort wartet (Standard 300). |
| `csdm_steam_start` | Nur Linux-Clips: CS Demo Manager startet CS2 über den Steam-Client statt direkt (Standard `true`, verhindert einen Absturz beim Start, siehe `docs/clips.md`). |

## Befehle

Unter Linux jeweils das `.sh`-Skript statt der `.bat`-Datei verwenden.

- `start.bat` liest neue Demos ein und baut das Dashboard.
- `live.bat` (oder `start.bat --serve`) startet die Live-Ansicht (siehe oben).
- `start.bat --coach [Demo]` lässt den KI-Coach das neueste (oder das angegebene) Match analysieren.
- `start.bat --coach-overview` erzeugt das Gesamtbild über die letzten Matches.
- `start.bat --rebuild` wertet alle noch vorhandenen Demos neu aus (z. B. nach einem Update des Trackers). Matches, deren Demo du gelöscht hast, bleiben dabei unverändert gespeichert.
- `start.bat --only-dashboard` baut nur das Dashboard neu.
- `start.bat --choose-player` wählt neu aus, welcher Spieler du bist.
- `start.bat --no-download` lädt diesmal keine neuen Matches von Steam.
- `diagnose_download.bat` zeigt, welche Matches Steam gerade anbietet und ob die Links noch gehen, ohne etwas herunterzuladen.
  Das Ergebnis steht auch in `diagnose_download.txt`.
- `reset.bat` (oder `start.bat --reset`) leert die Datenbank komplett und liest alle vorhandenen Demos neu ein.
  Vorher kommt eine Rückfrage, danach wird automatisch eine Sicherung angelegt (siehe unten).
- `backup.bat` (oder `start.bat --backup`) sichert Datenbank und Replays als ZIP-Datei in den Ordner `backups` im Datenordner.
  Automatisch gesichert wird außerdem vor `--reset`, vor `--rebuild` und bevor ein Tracker-Update alte Auswertungen
  überschreibt. Von den automatischen Sicherungen bleiben die letzten 5, deine eigenen werden nie gelöscht.
- `restore.bat` (oder `start.bat --restore`) zeigt die Sicherungen zur Auswahl und spielt eine davon nach Rückfrage
  zurück. Eine ZIP-Datei kannst du auch per Drag & Drop auf `restore.bat` ziehen. Der aktuelle Stand wird vorher gesichert.
- `diagnose.bat` prüft an deiner neuesten Demo, ob alle Daten, die der Tracker braucht, darin vorhanden sind.
  Eine bestimmte Demo kannst du per Drag & Drop auf `diagnose.bat` ziehen. Das Ergebnis steht auch in `diagnose.txt`.
- `test.bat` lässt den Tracker über simulierte Demos laufen und prüft die Ergebnisse (für Entwicklung, ca. 100 s).
  Deine eigenen Daten werden dabei nicht angefasst.

Nach einem Update des Trackers werden ältere Einträge automatisch neu ausgewertet, solange die Demo noch existiert.
Dafür ist kein Reset nötig.

## Was ausgewertet wird

Kills, Tode und Assists, K/D, Headshot-Quote, ADR (Schaden pro Runde, pro Gegner auf 100 HP gedeckelt),
KAST, Opening-Duelle, Clutches (1vX), Multikills, Utility-Schaden, Flash-Assists, T-/CT-Seite, Waffen,
Winrate pro Map und ein Rating nach der HLTV-1.0-Formel (1,00 = Durchschnitt).

Das Dashboard ist in Reiter aufgeteilt: Übersicht, Aim, Duelle, Utility & Wirtschaft, Heatmap und Matches & Mitspieler.
Dazu kommen:
- **Aim:** Treffergenauigkeit, erster Schuss gegen Spray, Kopftreffer, Genauigkeit pro Waffe
- **Crosshair Placement:** Wie weit dein Fadenkreuz vom Kopf eines Gegners entfernt ist, wenn er für dich sichtbar wird,
  seitlich und in der Höhe, auch nach Distanz. Dazu die Zeit vom Sichtkontakt bis zu deinem ersten Treffer.
  Sichtkontakt heißt: Das Spiel selbst markiert den Gegner als für dich sichtbar.
- **Bewegung:** Anteil der Schüsse, die du mit mehr als 100 Units/s abfeuerst (fehlendes Counter-Strafing)
- **Duelle:** Siegquote nach Distanz, nach deiner Waffe (auch je Distanz) und nach der Waffe des Gegners.
- **Wochen-Rückblick** (oben in der Übersicht): eine Kalenderwoche im Vergleich zu den 4 Wochen davor, mit Bilanz,
  CS-Rating-Verlauf, bestem Match, was besser und was schlechter geworden ist, und einem Schwerpunkt für die nächste
  Woche. Mit den Pfeilen blätterst du durch frühere Wochen. Veränderungen werden erst hervorgehoben, wenn die Woche
  und die Zeit davor je mindestens 3 Matches haben. Modus- und Map-Filter gelten, „letzte N Matches“ nicht.
- **Spray:** pro Automatikwaffe (AK-47, M4A4, M4A1-S, Galil, FAMAS, SMGs …) oben eine Bewertung in Klartext, wie gut du
  den Rückstoß nach oben und zur Seite ausgleichst. Links „So ziehst du die Maus“: das Rückstoßmuster gespiegelt (so
  wäre es richtig) gegen deinen durchschnittlichen Mausweg, rote Linien zeigen die Abweichung pro Kugel. Das Muster ist
  aus den Salven aller Spieler in deinen Demos gemessen. Rechts „Wo deine Kugeln landen“: Durchschnitt pro Kugel am Kopf
  des Gegners, auf den du sprayst (er bewegt sich mit, Mitziehen ist kein Fehler), mit Kopf und Körper in der Größe
  auf deiner typischen Distanz, einzelne Kugeln zuschaltbar. Die Länge richtet sich nach deinen üblichen Salven.
  Darunter Treffer pro Salven-Abschnitt und Hinweise wie „Kugel 7–9 wandern nach links, du müsstest dort nach rechts ziehen“.
  In der Liste „Deine Salven“ steht jede Salve einzeln mit Runde, Gegner, Treffern und Ergebnis (Kill, gestorben).
  Ein Klick zeigt ihren Mausweg und wo die Kugeln gelandet sind, „Im 2D-Replay ansehen“ springt 3 Sekunden davor ins
  Replay. Dort sind alle Schüsse als kurze Linien zu sehen, dein Ziel ist markiert, und neben der Karte baut sich dein
  Spray Kugel für Kugel mit auf.
- **Wie du stirbst:** Wie oft du mehr als 15 m vom nächsten lebenden Mitspieler entfernt stirbst (und wie oft du dann
  getradet wirst), wie oft als Letzter deines Teams und wie oft bis 3 s nach deinem eigenen Kill (nachgesetzt statt
  zurückgezogen).
- **Form am Abend:** Rating nach Position des Matches am Abend (Matches mit weniger als 3 Stunden Abstand) und nach
  einem Sieg oder einer Niederlage. Fällt die Form spät am Abend oder nach Niederlagen deutlich ab, kommt ein Tipp.
  Rundensiege nach eigenem Opening-Kill bzw. -Tod, wie oft deine Tode getradet werden und deine Trade-Kills.
- **Flashbangs:** Geworfene und wirksame Flashes (Gegner mindestens 1 s geblendet), geblendete Gegner pro Flash,
  Blenddauer, Kills an Geblendeten und wie oft du Teamkollegen oder dich selbst blendest
- **Wirtschaft:** Jede Runde wird nach dem Ausrüstungswert deines Teams am Ende der Kaufzeit eingeordnet
  (Pistole, Eco, Halb-/Force-Buy, voller Kauf), jeweils mit Siegquote und deinen Werten. Dazu Anti-Eco-Runden,
  Siege mit schwächerer Ausrüstung und wie oft du anders kaufst als dein Team.
- **Art des Matches:** Premier, Competitive, Wingman, FACEIT, Valve-Matchmaking oder Community-Server, als farbiges
  Etikett in der Match-Liste und in jedem Match. Oben lässt sich danach filtern, z. B. nur FACEIT-Matches auswerten.
  FACEIT wird am Servernamen oder an „faceit“ im Ordnernamen erkannt (z. B. `demo_folders` mit einem Ordner `FACEIT`).
- **CS Rating (Premier):** Dein Rating vor und nach jedem Match mit Plus/Minus, in den Farben der Rating-Stufen.
  Oben als Kachel (aktuelles Rating und Summe der Änderungen im Filter), im Verlauf als eigene Kurve, in der
  Match-Liste und in jedem Match für alle Spieler im Scoreboard. Bei Competitive- oder Wingman-Matches steht der Rang als Zahl.
- **Mitspieler:** Winrate und Rating mit und ohne die Leute, mit denen du oft spielst
- **Match-Details:** Klick auf ein Match zeigt Rundenverlauf und das Scoreboard beider Teams
- **Heatmap:** Wo du stirbst, wo deine Killer stehen, wo du Kills machst und wo deine Opfer stehen, getrennt nach Map,
  Seite und bei Nuke, Vertigo und Train nach Ebene.
- **Karten:** Heatmap und 2D-Replay zeigen die echten Radar-Karten. Der Tracker holt sie einmalig aus deiner
  CS2-Installation (nichts wird heruntergeladen) und legt sie im Ordner `maps` ab. Nach einem CS2-Update werden sie
  automatisch neu geholt. Für Karten ohne Radar (Workshop, Community) zeichnet der Tracker den Grundriss aus den
  Laufwegen aller Spieler in deinen Demos.
- **2D-Replay:** Jede Runde als animierte Draufsicht mit allen Spielern, Blickrichtung, Leben, Kills, Granaten und Bombe.
  Öffnen über ein Match in der Liste: „2D-Replay“ oder direkt auf eine Runde klicken. Steuerung: Leertaste, Pfeiltasten.
  Die Replays liegen im Ordner `replays` (ca. 1 MB pro Match) und bleiben erhalten, auch wenn du die Demo löschst.
  Den Ordner `replays` beim Verschieben des Trackers also mitnehmen.
- **Highlights:** Deine besten Runden mit Punktzahl: 3K, 4K, Ace (Bonus, wenn schnell hintereinander), gewonnene Clutches
  und besondere Kills (Noscope, Wallbang, durch Smoke, geblendet, im Sprung, Messer, Zeus). Pro Highlight:
  „2D-Replay“ springt direkt an die Stelle. „1. Demo laden“ und „2. Zur Stelle“ kopieren die Konsolenbefehle für CS2
  (`playdemo …` und `demo_gototick …`). Gepackte Demos (.gz/.bz2) kann CS2 nicht direkt abspielen.

**Datum:** Das Spieldatum kommt aus der `.dem.info`-Datei, die CS2 neben jede heruntergeladene Demo legt.
Lass die Info-Datei also beim Verschieben von Demos dabei. Fehlt sie (z. B. bei FACEIT-Demos), nimmt der Tracker
das Dateidatum. Solche Matches sind im Dashboard mit „≈“ markiert.

Bei Fehlern hilft `set CS2_DEBUG=1` (Windows) bzw. `CS2_DEBUG=1 ./start.sh` (Linux), dann wird der komplette
Fehlertext angezeigt.
