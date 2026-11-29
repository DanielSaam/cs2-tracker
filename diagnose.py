"""
Diagnose für echte CS2-Demos
----------------------------
Prüft, ob die Felder, mit denen cs2tracker.py rechnet, in einer echten Demo wirklich so heißen
und gefüllt sind (siehe „Offene Punkte“ in CLAUDE.md). Fehlt ein Feld, zeigt das Dashboard an
der Stelle sonst stillschweigend Nullen.

Aufruf (Windows: diagnose.bat, Linux: ./diagnose.sh – beide nutzen die .venv):
    python diagnose.py                     # neueste Demo aus den konfigurierten Ordnern
    python diagnose.py <Pfad zur Demo>     # bestimmte Demo

Die Ausgabe landet zusätzlich in diagnose.txt (SteamIDs sind darin gekürzt).
"""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

import cs2tracker as t

OUT_PATH = t.BASE / "diagnose.txt"
_lines: list[str] = []


def out(s: str = "") -> None:
    print(s)
    _lines.append(s)


def head(s: str) -> None:
    out()
    out(f"=== {s} " + "=" * max(0, 70 - len(s)))


def filled(v) -> bool:
    if v is None:
        return False
    try:
        if v != v:  # NaN
            return False
    except Exception:
        pass
    return str(v) != ""


def mask(col: str, v):
    """SteamIDs kürzen, damit die Ausgabe ohne Bedenken weitergegeben werden kann."""
    if "steamid" in col and filled(v):
        s = t.sid(v)
        return f"…{s[-4:]}" if len(s) > 4 else s
    return v


def events(parser, name, **kw) -> tuple[list[dict], list[str], str | None]:
    """(Zeilen, Spalten, Fehler) – im Gegensatz zu t.ev() wird der Fehler nicht verschluckt."""
    try:
        df = parser.parse_event(name, **kw)
    except Exception as e:
        return [], [], f"{type(e).__name__}: {e}"
    if df is None or len(df) == 0:
        return [], [], None
    return df.to_dict("records"), list(df.columns), None


# Event -> (Zusatz-Props für parse_event, erwartete Felder, Hinweis)
EVENT_CHECKS = {
    "round_announce_match_start": ({}, [], "Warmup-Ende"),
    "round_freeze_end": ({}, [], "Rundenstart fürs Replay"),
    "round_end": ({}, ["winner", "reason"], "Rundenende/Sieger"),
    "round_officially_ended": ({}, [], "Rundengrenze"),
    "player_death": ({"player": ["X", "Y", "Z"]},
                     ["attacker_steamid", "user_steamid", "assister_steamid", "weapon", "headshot",
                      "assistedflash", "noscope", "penetrated", "thrusmoke", "attackerblind",
                      "attackerinair", "attacker_X", "attacker_Y", "attacker_Z",
                      "user_X", "user_Y", "user_Z"], "Kills, Highlights, Duell-Distanz"),
    "player_hurt": ({}, ["attacker_steamid", "user_steamid", "dmg_health", "weapon", "hitgroup"],
                    "ADR, Treffer"),
    "weapon_fire": ({"player": ["velocity_X", "velocity_Y"]},
                    ["user_steamid", "weapon", "user_velocity_X", "user_velocity_Y"],
                    "Genauigkeit, Schießen in Bewegung"),
    "smokegrenade_detonate": ({}, ["x", "y", "z", "entityid", "user_steamid"], "Replay"),
    "smokegrenade_expired": ({}, ["entityid"], "Replay (Ende der Smoke)"),
    "inferno_startburn": ({}, ["x", "y", "z", "entityid"], "Replay"),
    "inferno_expire": ({}, ["entityid"], "Replay (Ende des Feuers)"),
    "flashbang_detonate": ({}, ["x", "y", "z", "user_steamid"], "Replay"),
    "hegrenade_detonate": ({}, ["x", "y", "z", "user_steamid"], "Replay"),
    "decoy_started": ({}, ["x", "y", "z", "entityid"], "Replay"),
    "decoy_detonate": ({}, ["entityid"], "Replay (Ende des Decoys)"),
    "bomb_planted": ({"player": ["X", "Y", "Z"]}, ["user_steamid", "user_X", "user_Y", "user_Z", "site"],
                     "Replay"),
    "bomb_defused": ({"player": ["X", "Y", "Z"]}, ["user_steamid", "user_X", "user_Y"], "Replay"),
    "bomb_exploded": ({"player": ["X", "Y", "Z"]}, ["user_X", "user_Y"], "Replay"),
    "player_blind": ({}, ["user_steamid", "attacker_steamid", "blind_duration"], "für später: Flash-Wirkung"),
}

# Tick-Props: genutzt bzw. Kandidaten für geplante Features
TICK_PROPS = {
    "X": "genutzt", "Y": "genutzt", "Z": "genutzt", "health": "genutzt", "team_num": "genutzt",
    "yaw": "genutzt (Replay)", "pitch": "später: Crosshair Placement",
    "velocity_X": "später", "is_alive": "später", "armor_value": "später: Wirtschaft",
    "balance": "später: Wirtschaft", "current_equip_value": "später: Wirtschaft",
    "active_weapon_name": "später: Duelle nach Waffe",
}

FLAGS = ["headshot", "assistedflash", "noscope", "penetrated", "thrusmoke", "attackerblind", "attackerinair"]


def check_events(parser) -> dict[str, list[dict]]:
    head("Events")
    try:
        available = set(parser.list_game_events())
        out(f"Die Demo enthält {len(available)} Event-Typen.")
    except Exception:
        available = None
        out("list_game_events() nicht verfügbar – Event-Typen werden einzeln abgefragt.")

    found: dict[str, list[dict]] = {}
    for name, (kw, expected, note) in EVENT_CHECKS.items():
        rows, cols, err = events(parser, name, **kw)
        found[name] = rows
        out()
        if err:
            out(f"[FEHLER] {name}  ({note}): {err}")
            continue
        if not rows:
            missing = available is not None and name not in available
            out(f"[{'FEHLT' if missing else 'LEER '}] {name}  ({note}): keine Einträge")
            continue
        out(f"[ OK  ] {name}  ({note}): {len(rows)} Einträge")
        for f in expected:
            if f not in cols:
                out(f"          FEHLT   {f}")
                continue
            n = sum(filled(r.get(f)) for r in rows)
            ex = next((mask(f, r[f]) for r in rows if filled(r.get(f))), None)
            state = "OK     " if n else "LEER   "
            out(f"          {state} {f:<20} {n}/{len(rows)} gefüllt, z. B. {ex!r}")
        extra = [c for c in cols if c not in expected and c not in ("tick",)]
        if extra:
            out(f"          weitere Felder: {', '.join(extra)}")
    if available:
        unused = sorted(available - set(EVENT_CHECKS))
        head("Weitere Event-Typen in der Demo (bisher ungenutzt)")
        out(", ".join(unused) if unused else "keine")
    return found


def check_flags(deaths: list[dict]) -> None:
    head("Flags bei player_death")
    if not deaths:
        out("Keine Kills gefunden.")
        return
    for f in FLAGS:
        if f not in deaths[0]:
            out(f"  {f:<15} FEHLT")
            continue
        vals = Counter(str(d.get(f)) for d in deaths)
        hits = sum(bool(t.num(d.get(f)) or d.get(f) is True) for d in deaths)
        out(f"  {f:<15} {hits:>4} von {len(deaths)} Kills   Werte: {dict(vals.most_common(4))}")


def sample_ticks(found: dict[str, list[dict]], step: int = 2 * t.TICKRATE, limit: int = 300) -> list[int]:
    starts = sorted(int(e["tick"]) for e in found.get("round_freeze_end", []))
    ends = sorted(int(e["tick"]) for e in found.get("round_end", []))
    if not starts or not ends:
        return []
    ticks = []
    for s in starts:
        e = next((x for x in ends if x > s), None)
        if e:
            ticks += range(s, e, step)
    if len(ticks) > limit:
        ticks = ticks[:: len(ticks) // limit + 1]
    return ticks


def check_tick_props(parser, ticks: list[int]) -> list[dict]:
    head("Tick-Props (parse_ticks)")
    if not ticks:
        out("Keine Runden gefunden, Tick-Props werden übersprungen.")
        return []
    probe = ticks[len(ticks) // 2: len(ticks) // 2 + 3]
    for prop, note in TICK_PROPS.items():
        try:
            df = parser.parse_ticks([prop], ticks=probe)
        except Exception as e:
            out(f"  [FEHLER] {prop:<20} ({note}): {type(e).__name__}: {str(e)[:80]}")
            continue
        if df is None or prop not in df.columns:
            out(f"  [FEHLT ] {prop:<20} ({note})")
            continue
        vals = [v for v in df[prop].tolist() if filled(v)]
        ex = sorted({str(v)[:12] for v in vals})[:5]
        out(f"  [{' OK ' if vals else 'LEER'}  ] {prop:<20} ({note}): {len(vals)}/{len(df)} gefüllt, z. B. {ex}")
    try:
        return parser.parse_ticks(["Z"], ticks=ticks).to_dict("records")
    except Exception:
        return []


def check_levels(map_name: str, rows: list[dict]) -> None:
    head(f"Höhen (Z) auf {map_name}")
    zs = sorted(z for z in (t.num(r.get("Z")) for r in rows) if z is not None)
    if not zs:
        out("Keine Z-Werte gefunden.")
        return
    pct = lambda p: zs[min(len(zs) - 1, int(p / 100 * len(zs)))]
    out(f"{len(zs)} Positionen, min {zs[0]:.0f}, 10 % {pct(10):.0f}, Median {pct(50):.0f}, "
        f"90 % {pct(90):.0f}, max {zs[-1]:.0f}")
    lim = t.LEVELS.get(map_name)
    if lim is None:
        out("Map hat keine Ebenen-Grenze in LEVELS.")
        return
    lo, hi = min(zs[0], lim), max(zs[-1], lim)
    width = max(1.0, (hi - lo) / 20)
    buckets = Counter(int((z - lo) // width) for z in zs)
    peak = max(buckets.values())
    out(f"Grenze in LEVELS: {lim}. Verteilung (die Grenze sollte in einer Lücke liegen):")
    for b in range(int((hi - lo) // width) + 1, -1, -1):
        a = lo + b * width
        mark = "  <-- Grenze" if a <= lim < a + width else ""
        out(f"  {a:>8.0f} … {a + width:>8.0f}  {'#' * round(40 * buckets.get(b, 0) / peak):<40}{mark}")
    below = sum(z < lim for z in zs)
    out(f"Unter der Grenze: {below} ({below / len(zs):.0%}), darüber: {len(zs) - below}")


def check_gototick(deaths: list[dict], ticks: list[int], path: Path) -> None:
    head("Manuelle Prüfung: demo_gototick")
    start = min(ticks) if ticks else 0
    kill = next((d for d in sorted(deaths, key=lambda d: int(d["tick"]))
                 if int(d["tick"]) > start and filled(d.get("attacker_name"))), None)
    if not kill:
        out("Kein Kill mit Namen gefunden.")
        return
    cmd = t.playdemo_cmd(path) or f'playdemo "{path}"'
    out("In CS2 die Konsole öffnen und eingeben:")
    out(f"  {cmd}")
    out(f"  demo_gototick {int(kill['tick']) - 2 * t.TICKRATE}")
    out(f"Erwartet: etwa 2 Sekunden später tötet {kill.get('attacker_name')} "
        f"{kill.get('user_name')} mit {t.wname(kill.get('weapon'))}.")


def check_info(path: Path) -> None:
    head("Spieldatum (.dem.info)")
    mt = t.info_matchtime(path)
    date, src = t.match_date(path)
    if mt:
        out(f"matchtime aus Feld 2 gelesen: {date}  -> passt das zum tatsächlichen Spieltag?")
    else:
        info_exists = any(p.name.endswith(".info") for p in path.parent.glob(path.name.split(".dem")[0] + "*"))
        out(f"Kein matchtime gefunden (.info-Datei {'vorhanden' if info_exists else 'fehlt'}). "
            f"Dateidatum: {date}")


def pick_demo() -> Path:
    if len(sys.argv) > 1:
        p = Path(sys.argv[1])
        if not p.is_file():
            sys.exit(f"Datei nicht gefunden: {p}")
        return p
    demos = t.collect_demos(t.load_config())
    if not demos:
        sys.exit("Keine Demos gefunden. Pfad zur Demo als Argument angeben.")
    return demos[-1]


def main() -> None:
    from demoparser2 import DemoParser

    path = pick_demo()
    out(f"Demo: {path.name}  ({path.stat().st_size / 1e6:.1f} MB)")
    real, tmp = t.open_demo(path)
    try:
        parser = DemoParser(str(real))
        header = parser.parse_header()
        map_name = str(header.get("map_name", "unbekannt"))
        out(f"Map: {map_name}")
        out("Header-Felder: " + ", ".join(f"{k}={v}" for k, v in header.items()
                                          if k in ("map_name", "server_name", "demo_version_name",
                                                   "network_protocol", "game_directory")))
        found = check_events(parser)
        check_flags(found.get("player_death", []))
        ticks = sample_ticks(found)
        zrows = check_tick_props(parser, ticks)
        check_levels(map_name, zrows)
        check_gototick(found.get("player_death", []), ticks, path)
        check_info(path)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)
    OUT_PATH.write_text("\n".join(_lines) + "\n", encoding="utf-8")
    print(f"\nGespeichert in {OUT_PATH.name}")


if __name__ == "__main__":
    main()
