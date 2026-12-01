"""
Prüf-Skript „Cheat-Detektor“ (Prototyp, noch nicht im Dashboard)
----------------------------------------------------------------
Wertet ALLE Spieler der Demos aus und prüft, ob sich einzelne Spieler bei diesen Anzeichen von den anderen abheben:

  A  Verfolgen durch Wände: Fadenkreuz bleibt auf dem Kopf eines Gegners, den das ganze Team gerade nicht sieht
     (approximate_spotted_by), während sich Gegner und Blick bewegen. „leise“ = Gegner geht/duckt (nicht hörbar).
     Gegner, die ein Mitspieler sieht, zählen nicht (die stehen auf dem Radar).
  B  Reaktion: Zeit vom Sichtkontakt bis das Fadenkreuz auf dem Kopf ist (nur echte Blicksprünge ab FLICK_MIN_DEG)
     und bis zum ersten Schuss.
  C  Kills ohne Sicht: Kills, bei denen das Opfer davor nicht sichtbar war, Wallbangs, durch Smoke.

Das Ergebnis ist KEINE Wahrscheinlichkeit: Jeder Wert wird mit allen Spieler-Matches verglichen (Perzentil).

Aufruf (Windows: .venv\\Scripts\\python.exe cheat_check.py, Linux: .venv-linux/bin/python cheat_check.py):
    python cheat_check.py                  # alle Demos aus den konfigurierten Ordnern
    python cheat_check.py 5                # nur die neuesten 5
    python cheat_check.py <Demo> [...]     # bestimmte Demos
Ausgabe zusätzlich in cheat_check.txt (nicht committen, enthält Spielernamen).
"""
from __future__ import annotations

import bisect
import math
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

import cs2tracker as t

OUT_PATH = t.BASE / "cheat_check.txt"

STEP = 2                 # Ticks zwischen Messpunkten (2 = 32 pro Sekunde)
HIDE_MIN_S = 0.5         # so lange muss der Gegner für das ganze Team unsichtbar sein, bevor wir zählen
ON_DEG = 3.0             # Fadenkreuz „auf dem Gegner“ (zusätzlich ≤ TRACK_M am Ziel)
TRACK_DEG = 4.0          # Fadenkreuz folgt dem Gegner (Winkelfehler bleibt darunter) …
TRACK_M = 0.6            # … und der Abstand am Ziel ebenfalls (etwa eine Körperbreite; bei 70 m sind 3° schon 3,5 m)
TRACK_MIN_S = 0.75       # Mindestdauer einer Verfolgung
TRACK_MOVE_DEG = 8.0     # Richtung zum Gegner UND eigener Blick müssen sich mindestens so weit drehen
SILENT_SPEED = 140       # Units/s: darunter ist der Gegner nicht zu hören (Gehen ≈ 130, Rennen ≈ 215–250)
PREAIM_AFTER_S = 2.0     # Vorzielen: fester Punkt auf dem Weg des Gegners bis so lange nach der Verfolgung (z. B. Ecke,
PREAIM_MARGIN = 1.0      # an der er auftaucht). Erklärt er den Blick bis auf so viele Grad wie der Gegner selbst → Vorzielen
MOVE_SPEED = 40          # Units/s: langsamer = steht (bekannte Position vorzielen ist normal, z. B. Gegner hinter Kiste)
MIN_DIST_M = 3           # sehr nahe Gegner nicht werten (Winkel springen)
REACT_GAP_S = 2          # so lange unsichtbar für mich = neue Begegnung
FLICK_MIN_DEG = 8        # Begegnungen mit kleinerem Winkelfehler sind kein Blicksprung
FLICK_ON_DEG = 2.5       # Ziel erreicht
REACT_MAX_S = 1.0        # Reaktionen nur bis dahin werten
CONTACT_S = 1.0          # Treffer zwischen zwei Spielern gilt so lange als Sichtkontakt (davor und danach)
UNSEEN_KILL_S = 1.0      # Kill „ohne Sicht“: Opfer war so lange vor dem Kill für den Schützen unsichtbar

_lines: list[str] = []


def out(s: str = "") -> None:
    print(s)
    _lines.append(s)


def ang_err(px, py, pz, yaw, pitch, ex, ey, ez):
    """Winkelfehler (Grad) zwischen Blick und Gegnerkopf, dazu die Richtung zum Gegner (Yaw) und die Distanz."""
    dx, dy, dz = ex - px, ey - py, ez - pz
    flat = math.hypot(dx, dy)
    bearing = math.degrees(math.atan2(dy, dx))
    h = (bearing - yaw + 180) % 360 - 180
    v = pitch + math.degrees(math.atan2(dz, flat))
    return math.hypot(h, v), bearing, flat


def wrap(a: float) -> float:
    return (a + 180) % 360 - 180


def spotted_set(v) -> frozenset:
    try:
        return frozenset(t.sid(x) for x in v) if v is not None and len(v) else frozenset()
    except TypeError:
        return frozenset()


def round_windows(parser):
    starts = [int(e["tick"]) for e in t.ev(parser, "round_announce_match_start")]
    start_tick = max(starts) if starts else 0
    ends = sorted({int(e["tick"]) for e in t.ev(parser, "round_end") if int(e["tick"]) >= start_tick})
    freezes = sorted({int(e["tick"]) for e in t.ev(parser, "round_freeze_end") if int(e["tick"]) >= start_tick})
    out_w = []
    for f in freezes:
        e = next((x for x in ends if x > f), None)
        if e is not None and (not out_w or out_w[-1][1] != e):
            out_w.append((f, e))
    return out_w


def new_stats():
    return {"hid_ticks": 0, "hid_on": 0, "tracks": 0, "tracks_silent": 0, "track_s": 0.0,
            "flicks": [], "shots": [], "kills": 0, "hs": 0, "unseen": 0, "wall": 0, "smoke": 0, "alive_s": 0.0}


def analyze(path: Path, moments: list, sanity: list):
    from demoparser2 import DemoParser

    real, tmp = t.open_demo(path)
    try:
        parser = DemoParser(str(real))
        header = parser.parse_header()
        mapn = str(header.get("map_name", "?"))
        wins = round_windows(parser)
        if not wins:
            return None
        ticks = [tk for f, e in wins for tk in range(f, e + 1, STEP)]
        round_at = {}
        for i, (f, e) in enumerate(wins):
            for tk in range(f, e + 1, STEP):
                round_at[tk] = i + 1
        props = ["X", "Y", "Z", "yaw", "pitch", "duck_amount", "health", "team_num", "approximate_spotted_by"]
        df = parser.parse_ticks(props, ticks=ticks)
        df = df.sort_values("tick", kind="stable")
        cols = {c: df[c].tolist() for c in props}
        tick_col = df["tick"].tolist()
        sid_col = [t.sid(v) for v in df["steamid"].tolist()]
        name_col = df["name"].tolist() if "name" in df.columns else [""] * len(df)

        shots = defaultdict(list)    # Spieler -> Schuss-Ticks
        for e in t.ev(parser, "fire_bullets"):
            shots[t.sid(e.get("user_steamid"))].append(int(e["tick"]))
        for v in shots.values():
            v.sort()
        contact = defaultdict(list)  # (Spieler, Spieler) -> Ticks, an denen einer den anderen getroffen hat
        for h in t.ev(parser, "player_hurt"):
            a, v = t.sid(h.get("attacker_steamid")), t.sid(h.get("user_steamid"))
            if a and v and a != v:
                contact[(a, v)].append(int(h["tick"]))
                contact[(v, a)].append(int(h["tick"]))
        for v in contact.values():
            v.sort()
        deaths = defaultdict(list)   # Tick -> Kill-Events
        for d in t.ev(parser, "player_death"):
            deaths[int(d["tick"])].append(d)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)

    names, stats = {}, defaultdict(new_stats)
    # Zustand pro Paar (Beobachter, Gegner)
    team_hidden_since = {}       # (p, e) -> erster Tick, ab dem kein Mitspieler von p den Gegner sieht
    me_seen_last = {}            # (p, e) -> letzter Tick, an dem p den Gegner gesehen hat
    track = {}                   # (p, e) -> [Start-Tick, Bearing-Start, Yaw-Start, min/max Bearing, min/max Yaw,
                                 #            Speed-Summe, n, letzter Tick, ungesehen s, Blick-Messpunkte]
    cands = []                   # mögliche Verfolgungen, erst nach dem Durchlauf geprüft (brauchen den Weg danach)
    pos_hist = defaultdict(dict)  # Spieler -> Tick -> (x, y, Augenhöhe)
    flick = {}                   # (p, e) -> [Start-Tick, Fehler am Anfang, Yaw am Anfang]
    last_pos = {}                # Spieler -> (Tick, x, y)
    spotted_hist = defaultdict(dict)   # Gegner -> Tick -> Menge der Spieler mit Sichtkontakt (für Kills ohne Sicht)

    def recent_contact(a, b, tk) -> bool:
        ts = contact.get((a, b))
        if not ts:
            return False
        k = bisect.bisect_right(ts, tk + CONTACT_S * t.TICKRATE)
        return k > 0 and ts[k - 1] >= tk - CONTACT_S * t.TICKRATE

    def end_track(key):
        """Verfolgung abschließen. Dauer bis zum letzten Messpunkt, an dem sie noch galt
        (sonst läuft sie nach dem Tod eines der beiden bis zum Rundenende weiter)."""
        st = track.pop(key, None)
        if not st:
            return
        dur = (st[9] - st[0] + STEP) / t.TICKRATE
        bmove = st[4] - st[3]
        ymove = st[6] - st[5]
        speed = st[7] / st[8] if st[8] else 0
        if dur >= TRACK_MIN_S and bmove >= TRACK_MOVE_DEG and ymove >= TRACK_MOVE_DEG and speed >= MOVE_SPEED:
            p, e = key
            cands.append({"demo": path.name, "map": mapn, "round": round_at.get(st[0], 0), "tick": st[0],
                          "end": st[9], "p": p, "e": e, "dur": dur, "move": bmove, "speed": speed,
                          "silent": speed < SILENT_SPEED, "hidden": st[10], "samples": st[11]})

    sample_ticks = sorted(round_at)
    need = {}                    # Messpunkt direkt vor einem Headshot-Kill -> [(Schütze, Opfer)]
    for tk, ds in deaths.items():
        k = bisect.bisect_left(sample_ticks, tk) - 1
        for d in ds:
            if d.get("headshot") and not (t.num(d.get("penetrated")) or 0) and k >= 0 and tk - sample_ticks[k] <= STEP:
                need.setdefault(sample_ticks[k], []).append((t.sid(d.get("attacker_steamid")), t.sid(d.get("user_steamid"))))

    i, n = 0, len(tick_col)
    prev_tk = None
    while i < n:
        tk = tick_col[i]
        j = i
        rows = {}
        while j < n and tick_col[j] == tk:
            s = sid_col[j]
            if name_col[j]:
                names[s] = name_col[j]
            hp = t.num(cols["health"][j]) or 0
            vals = [t.num(cols[c][j]) for c in ("X", "Y", "Z", "yaw", "pitch")]
            team = t.norm_team(cols["team_num"][j])
            if hp > 0 and team in (2, 3) and None not in vals:
                x, y, z, yaw, pitch = vals
                spd = 0.0
                lp = last_pos.get(s)
                if lp and 0 < tk - lp[0] <= 4 * STEP:
                    spd = math.hypot(x - lp[1], y - lp[2]) / ((tk - lp[0]) / t.TICKRATE)
                last_pos[s] = (tk, x, y)
                rows[s] = (team, x, y, t._eye(z, cols["duck_amount"][j]), yaw, pitch,
                           spotted_set(cols["approximate_spotted_by"][j]), spd)
            j += 1
        i = j
        new_round = prev_tk is None or round_at.get(prev_tk) != round_at.get(tk)
        if new_round:
            for key in list(track):
                end_track(key)
            team_hidden_since.clear(); me_seen_last.clear(); flick.clear(); last_pos.clear()
        prev_tk = tk

        by_team = defaultdict(set)
        for s, r in rows.items():
            by_team[r[0]].add(s)
            stats[s]["alive_s"] += STEP / t.TICKRATE
        for key in [k for k in track if k[0] not in rows or k[1] not in rows]:
            end_track(key)   # einer von beiden ist tot
        # Sichtkontakt in beide Richtungen: approximate_spotted_by ist einseitig und verpasst Gegner,
        # die selbst sehen und treffen (geprüft: Gegner trifft 3x, ist aber für ihn „unsichtbar“).
        # Für „verborgen“ zählen auch Treffer (±CONTACT_S), für Reaktion und Kills ohne Sicht nur die Sichtbarkeit,
        # weil der Treffer selbst sonst schon als Sichtkontakt vor dem Schuss gilt.
        spot, vis = {}, {}
        for e, re_ in rows.items():
            pos_hist[e][tk] = (re_[1], re_[2], re_[3])
            spot[e] = set(re_[6]) | {q for q, rq in rows.items() if e in rq[6]}
            vis[e] = spot[e] | {q for q in rows if recent_contact(q, e, tk)}
            spotted_hist[e][tk] = spot[e]
        for a, v in need.get(tk, ()):
            if a in rows and v in rows:
                ra, rv = rows[a], rows[v]
                sanity.append(ang_err(ra[1], ra[2], ra[3], ra[4], ra[5], rv[1], rv[2], rv[3])[0])

        for p, rp in rows.items():
            mates = by_team[rp[0]]
            for e, re_ in rows.items():
                if re_[0] == rp[0]:
                    continue
                key = (p, e)
                err, bearing, flat = ang_err(rp[1], rp[2], rp[3], rp[4], rp[5], re_[1], re_[2], re_[3])
                far = flat * t.UNIT_M >= MIN_DIST_M
                seen_team = bool(vis[e] & mates)
                seen_me = p in spot[e]

                # --- A: verborgen für das ganze Team
                if seen_team:
                    team_hidden_since.pop(key, None)
                    end_track(key)
                else:
                    since = team_hidden_since.setdefault(key, tk)
                    if far and tk - since >= HIDE_MIN_S * t.TICKRATE:
                        st = stats[p]
                        st["hid_ticks"] += 1
                        off_m = flat * t.UNIT_M * math.tan(math.radians(min(err, 89)))
                        if err < ON_DEG and off_m <= TRACK_M:
                            st["hid_on"] += 1
                        if err < TRACK_DEG and off_m <= TRACK_M:
                            tr = track.get(key)
                            yaw_u = rp[4]
                            if tr is None:
                                track[key] = [tk, bearing, yaw_u, 0.0, 0.0, 0.0, 0.0, re_[7], 1, tk,
                                              (tk - since) / t.TICKRATE, [(tk,) + rp[1:6]]]
                            else:
                                db, dyw = wrap(bearing - tr[1]), wrap(yaw_u - tr[2])
                                tr[3], tr[4] = min(tr[3], db), max(tr[4], db)
                                tr[5], tr[6] = min(tr[5], dyw), max(tr[6], dyw)
                                tr[7] += re_[7]; tr[8] += 1; tr[9] = tk
                                tr[11].append((tk,) + rp[1:6])
                        else:
                            end_track(key)
                    else:
                        end_track(key)

                # --- B: Reaktion bei neuer Begegnung
                if seen_me:
                    last = me_seen_last.get(key)
                    if (last is None or tk - last > REACT_GAP_S * t.TICKRATE) and far:
                        flick[key] = [tk, err, rp[4], rp[5], None]
                        sh = shots.get(p, [])
                        first = next((x for x in sh if tk <= x <= tk + REACT_MAX_S * t.TICKRATE), None)
                        if first is not None:
                            stats[p]["shots"].append((first - tk) / t.TICKRATE)
                    me_seen_last[key] = tk
                fl = flick.get(key)
                if fl:
                    if tk - fl[0] > REACT_MAX_S * t.TICKRATE:
                        flick.pop(key)
                    elif err <= FLICK_ON_DEG:
                        turned = math.hypot(wrap(rp[4] - fl[2]), rp[5] - fl[3])
                        if fl[1] >= FLICK_MIN_DEG and turned >= 0.7 * fl[1]:
                            stats[p]["flicks"].append(((tk - fl[0]) / t.TICKRATE, fl[1]))
                        flick.pop(key)

    for key in list(track):
        end_track(key)

    # --- Vorzielen aussortieren: Erklärt ein fester Punkt auf dem Weg des Gegners den Blick genauso gut wie der
    # Gegner selbst, hat der Spieler auf eine Ecke/einen Durchgang gezielt und der Gegner lief zufällig hinein.
    for m in cands:
        ph = pos_hist[m["e"]]
        smp = [s for s in m["samples"] if s[0] in ph]
        if not smp:
            continue
        follow = statistics.mean(ang_err(*s[1:6], *ph[s[0]])[0] for s in smp)
        qs = [ph[tk] for tk in range(m["tick"], m["end"] + int(PREAIM_AFTER_S * t.TICKRATE) + 1, 2 * STEP) if tk in ph]
        fixed = min(statistics.mean(ang_err(*s[1:6], *q)[0] for s in smp) for q in qs)
        m["follow"], m["fixed"] = follow, fixed
        m["preaim"] = fixed <= follow + PREAIM_MARGIN
        del m["samples"]
        moments.append(m)
        if not m["preaim"]:
            s = stats[m["p"]]
            s["tracks"] += 1
            s["tracks_silent"] += m["silent"]
            s["track_s"] += m["dur"]

    # --- C: Kills
    for tk, ds in deaths.items():
        for d in ds:
            a, v = t.sid(d.get("attacker_steamid")), t.sid(d.get("user_steamid"))
            if not a or a == v or not t.is_gun(t.wname(d.get("weapon"))):
                continue
            hist = spotted_hist.get(v, {})
            k = bisect.bisect_right(sample_ticks, tk)
            before = sample_ticks[max(0, k - int(UNSEEN_KILL_S * t.TICKRATE / STEP)):k]
            if not before or not any(tb in hist for tb in before):
                continue   # Opfer nicht im Messfenster (z. B. Teamkill nach Rundenende)
            s = stats[a]
            s["kills"] += 1
            s["hs"] += bool(d.get("headshot"))
            s["wall"] += (t.num(d.get("penetrated")) or 0) > 0
            s["smoke"] += bool(d.get("thrusmoke"))
            if not any(a in hist.get(tb, ()) for tb in before):
                s["unseen"] += 1
    return mapn, names, stats


def pct(vals: list, x) -> float:
    if x is None or not vals:
        return None
    below = sum(1 for v in vals if v < x) + 0.5 * sum(1 for v in vals if v == x)
    return 100 * below / len(vals)


def metrics(s: dict) -> dict:
    """Kennzahlen eines Spieler-Matches. Höher = auffälliger (Reaktionszeiten deshalb negativ)."""
    fl = [x for x, _ in s["flicks"]]
    hid_min = s["hid_ticks"] * STEP / t.TICKRATE / 60
    return {
        "on_hidden": 100 * s["hid_on"] / s["hid_ticks"] if s["hid_ticks"] >= 300 else None,
        "tracks": s["tracks"] / hid_min * 10 if hid_min >= 2 else None,        # pro 10 min verborgener Gegner
        "tracks_silent": s["tracks_silent"] / hid_min * 10 if hid_min >= 2 else None,
        "flick_ms": -1000 * statistics.median(fl) if len(fl) >= 4 else None,
        "fast_flick": 100 * sum(1 for x in fl if x <= 0.1) / len(fl) if len(fl) >= 4 else None,
        "shot_ms": -1000 * statistics.median(s["shots"]) if len(s["shots"]) >= 4 else None,
        "unseen_kill": 100 * s["unseen"] / s["kills"] if s["kills"] >= 5 else None,
        "hs": 100 * s["hs"] / s["kills"] if s["kills"] >= 5 else None,
    }


LABELS = {
    "on_hidden": ("Auf verborg. %", "Anteil der Zeit, in der das Fadenkreuz (< 3°) auf einem für das Team unsichtbaren Gegner liegt"),
    "tracks": ("Verfolg./10min", "Verfolgungen durch Wände pro 10 min mit verborgenen Gegnern"),
    "tracks_silent": ("davon leise", "… davon Gegner, der geht/duckt (nicht hörbar)"),
    "flick_ms": ("Flick ms", "Median Zeit vom Sichtkontakt bis Fadenkreuz auf dem Kopf (Blicksprung ≥ 8°)"),
    "fast_flick": ("Flick ≤100ms %", "Anteil der Blicksprünge in höchstens 100 ms"),
    "shot_ms": ("Schuss ms", "Median Zeit vom Sichtkontakt bis zum ersten Schuss"),
    "unseen_kill": ("Kill o. Sicht %", "Kills, bei denen das Opfer 1 s davor nicht sichtbar war"),
    "hs": ("HS %", "Headshot-Quote"),
}


def fmt(k, v):
    if v is None:
        return "–"
    return f"{-v:.0f}" if k.endswith("_ms") else f"{v:.1f}"


def main() -> None:
    args = sys.argv[1:]
    cfg = t.load_config()
    if args and not args[0].isdigit():
        demos = [Path(a) for a in args]
    else:
        demos = t.collect_demos(cfg)
        if args:
            demos = demos[-int(args[0]):]
    if not demos:
        out("Keine Demos gefunden.")
        return
    me = t.sid(cfg.get("steamid64"))
    out(f"Cheat-Prüfung: {len(demos)} Demos, Messpunkte alle {STEP} Ticks")
    rows, moments, all_names, sanity = [], [], {}, []
    for path in demos:
        t0 = time.time()
        try:
            res = analyze(path, moments, sanity)
        except Exception as ex:
            out(f"  ! {path.name}: {type(ex).__name__}: {ex}")
            continue
        if not res:
            out(f"  ! {path.name}: keine Runden")
            continue
        mapn, names, stats = res
        all_names.update(names)
        out(f"  {path.name} ({mapn}): {len(stats)} Spieler, {time.time() - t0:.0f} s")
        for s, st in stats.items():
            rows.append({"demo": path.name, "map": mapn, "sid": s, "m": metrics(st), "st": st})

    if sanity:
        sanity.sort()
        out(f"Kontrolle: Winkel Schütze → Opferkopf 1 Messpunkt vor {len(sanity)} Headshot-Kills: "
            f"Median {statistics.median(sanity):.1f}°, 90 % unter {sanity[int(0.9 * len(sanity))]:.1f}°")
    keys = list(LABELS)
    pool = {k: [r["m"][k] for r in rows if r["m"][k] is not None] for k in keys}
    for r in rows:
        r["p"] = {k: pct(pool[k], r["m"][k]) for k in keys}
        r["flags"] = [k for k in keys if k != "hs" and r["p"][k] is not None and r["p"][k] >= 90]
        ps = [r["p"][k] for k in keys if k != "hs" and r["p"][k] is not None]
        r["score"] = statistics.mean(ps) if ps else 0

    out()
    out("Kennzahlen:")
    for k in keys:
        lab, desc = LABELS[k]
        vals = pool[k]
        med = fmt(k, statistics.median(vals)) if vals else "–"
        out(f"  {lab:<16} {desc} (Median aller: {med})")

    head = f"{'Spieler':<20}" + "".join(f"{LABELS[k][0]:>16}" for k in keys) + f"{'Kills':>7}{'Score':>7}  auffällig (≥ 90. Perzentil)"
    for demo in dict.fromkeys(r["demo"] for r in rows):
        mr = sorted((r for r in rows if r["demo"] == demo), key=lambda r: -r["score"])
        out()
        out(f"=== {demo} ({mr[0]['map']})")
        out(head)
        for r in mr:
            nm = ("* " if r["sid"] == me else "") + all_names.get(r["sid"], r["sid"][-4:])
            out(f"{nm[:19]:<20}" + "".join(f"{fmt(k, r['m'][k]):>16}" for k in keys)
                + f"{r['st']['kills']:>7}{r['score']:>7.0f}  " + ", ".join(LABELS[k][0] for k in r["flags"]))

    out()
    out("=== Auffälligste Spieler-Matches (Score = Ø Perzentil der Anzeichen ohne HS %)")
    for r in sorted(rows, key=lambda r: -r["score"])[:10]:
        out(f"  {r['score']:5.0f}  {all_names.get(r['sid'], '?')[:20]:<20} {r['demo'][:40]:<40} {', '.join(LABELS[k][0] for k in r['flags'])}")

    # Gleiche Spieler in mehreren Matches
    by_sid = defaultdict(list)
    for r in rows:
        by_sid[r["sid"]].append(r["score"])
    multi = [(s, v) for s, v in by_sid.items() if len(v) >= 2]
    if multi:
        out()
        out("=== Spieler in mehreren Matches (Ø Score)")
        for s, v in sorted(multi, key=lambda x: -statistics.mean(x[1]))[:15]:
            out(f"  {statistics.mean(v):5.0f}  {all_names.get(s, '?')[:20]:<20} {len(v)} Matches")

    out()
    out("=== Längste Verfolgungen durch Wände (zum Nachsehen: demo_gototick im Spiel, Ansicht des Spielers)")
    real = [m for m in moments if not m["preaim"]]
    out(f"  {len(real)} Verfolgungen, {len(moments) - len(real)} weitere als Vorzielen aussortiert "
        f"(Spalten: Ø Abstand des Blicks zum Gegner / zum besten festen Punkt)")
    for m in sorted(moments, key=lambda m: (m["preaim"], -(m["dur"] * (2 if m["silent"] else 1))))[:20]:
        out(f"  {'Vorzielen ' if m['preaim'] else 'VERFOLGT  '}{m['follow']:3.1f}°/{m['fixed']:4.1f}°  {m['dur']:4.1f} s  Drehung {m['move']:4.0f}°  {'leise ' if m['silent'] else 'hörbar'} "
            f"({m['speed']:3.0f} u/s, {m['hidden']:4.1f} s ungesehen)  {all_names.get(m['p'], '?')[:16]:<16} → {all_names.get(m['e'], '?')[:16]:<16} "
            f"{m['map']} R{m['round']}  demo_gototick {m['tick']}  [{m['demo'][:30]}]")
    OUT_PATH.write_text("\n".join(_lines) + "\n", encoding="utf-8")
    print(f"\nGespeichert in {OUT_PATH.name}")


if __name__ == "__main__":
    main()
