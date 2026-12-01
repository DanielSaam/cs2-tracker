# Diagnose-Werkzeuge (Ausgaben `*.txt` nicht committen)

- `diagnose.py` / `.bat [demo]`: prüft an einer echten Demo alle erwarteten Event-Felder und Tick-Props, zeigt die
  Z-Verteilung für `LEVELS`, gibt `server_name` und einen `demo_gototick`-Befehl aus.
- `diagnose_download.py` / `.bat` / `.sh [--raw]`: fragt die letzten Matches bei Steam ab, prüft Links ohne Download,
  `--raw` zeigt die GC-Antwort als Feldbaum.
- `cheat_check.py [Anzahl|Demos]` (Prototyp, nicht im Dashboard): Verfolgen durch Wände, Reaktion, Kills ohne Sicht,
  Vergleich per Perzentil, Momente mit `demo_gototick`. Erkenntnisse (30.11.2026, 10 Demos):
  - `approximate_spotted_by` ist einseitig und lückenhaft (~20 % aller Kills ohne vorherige Sichtbarkeit) →
    Sichtkontakt in beide Richtungen plus Treffer ±1 s werten.
  - Verfolgung in Metern am Ziel messen (bei 70 m sind 3° schon 3,5 m), beim Tod beenden, stehende Gegner nicht werten.
  - Vorzielen: erklärt ein fester Punkt auf dem Weg des Gegners (bis `PREAIM_AFTER_S` danach) den Blick bis auf
    `PREAIM_MARGIN` so gut wie der Gegner selbst → Vorzielen. Kalibriert am Fall wEEEEEzY → Mike-C (Anubis, 1,0° /
    1,6°), vom Nutzer als Vorzielen bestätigt. Danach 0 Verfolgungen in 100 Spieler-Matches. Echte Wallhacks ungeprüft.
