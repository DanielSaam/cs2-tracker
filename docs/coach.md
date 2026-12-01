# KI-Coach, Gesamtbild und Ziele

## Coach pro Match (`coach_*`, Tabelle `coach` pro demo_key/steamid)

- `coach_facts()`: Fakten-Paket (Werte mit „Schnitt“ der `COACH_BASE_N` Matches davor und der Map,
  Tode/Utility/Wirtschaft, auffällige Runden 1-basiert, `highlights.r` 0-basiert).
- `coach_chat()` ruft `<coach_url>/chat/completions` (OpenAI-Format: Ollama/llama.cpp/LM Studio).
- `coach_unchecked()` prüft jede Zahl der Antwort gegen die Fakten (Komma/Punkt, Tausenderpunkt, Rundung, ganze
  Zahlen ≤ `COACH_SMALL` frei) → einmal nachfragen, Rest als `unchecked` speichern. Das Modell soll nie rechnen.
- `reasoning_effort: "none"` (`coach_reasoning`) ist Pflicht für Gemma 4: mit Denk-Modus > 5 min, ohne ~10 s pro
  Bericht (30.11.2026, gemma4-32k = Gemma 4 26B-A4B Q4_K_M, RTX 4080 Super 16 GB, 45 Token/s). Bei 400 wird ohne
  `reasoning_effort` wiederholt.
- Live: Thread `coach_run()`, automatisch für neue Matches (`coach_auto`), bei laufendem CS2 in `coach_wait` bis zum
  Schließen. Event `coach` (running/done/error). Dashboard `coachCard()`/`coachHtml()` (kleines Markdown,
  „Runde N“ → Replay). Konsole `--coach [Demo]`, `CS2_DEBUG=1` zeigt das Fakten-Paket.

## Gesamtbild und Ziele (`overview_*`, `METRICS`, Tabellen `coach_overview`, `goals`)

- Python wählt die Schwächen, nicht das Modell. `METRICS` = Kennzahl mit Richtwert, Mindestmenge, Richtung –
  einzige Quelle; `tips()` im Dashboard liest sie über `REF(k)`/`MIN(k)` (Regeln ohne Kennzahl wie Abend-Form,
  Distanz, Seiten stehen nur dort).
- `metric_values()` nimmt Werte/Mengen aus `coach_stats()` (rechnet wie `agg()`). Bewertung = relativer Abstand zum
  Richtwert × min(1, Menge/Mindestmenge).
- Zeitraum letzte `OVERVIEW_WINDOW` = 30, Trend gegen die 30 davor, sonst neuere gegen ältere Hälfte (ab
  2 × `OVERVIEW_TREND_MIN`), kleine Änderungen (`TREND_MIN`) = „gleich“.
- Ziel-Vorschlag = halber Weg zum Richtwert (Richtung Richtwert gerundet), Ziele zählen Matches mit `date` > `start`.
- Live: `overview_due()` nach `OVERVIEW_EVERY` neuen Matches, Auftrag `OVERVIEW_JOB` im Coach-Thread,
  POST `/api/overview`, `/api/goal` (anlegen, `{"delete": id}`). Dashboard `overviewCard()`/`bindOverview()` oben im
  Reiter Übersicht, unabhängig von Filtern. Mit Gemma: 25 s kalt, 6 s geladen.
