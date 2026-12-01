# Erzeugt 30 simulierte "Demos" (JSON) zum Testen ohne CS2. Aufruf: python tests/gen_demos.py [Zielordner]
import json, random, gzip, os, time, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from layout import point, HOT
ME = "76561198000000001"
maps = ["de_mirage","de_inferno","de_dust2","de_ancient","de_nuke","de_anubis"]
def make(seed, skill):
    rnd = random.Random(seed)
    d_map = rnd.choice(maps)
    players = {ME: {"name": "Dan", "team_first": 3}}
    for i in range(2, 11):
        players[str(76561198000000000 + i)] = {"name": ["Replix","Kiwi","Mo","Tobi","Ace","Nero","Juli","Fox","Sam"][i-2], "team_first": 3 if i <= 5 else 2}
    ev = {"round_announce_match_start": [{"tick": 1000}], "round_end": [], "round_officially_ended": [],
          "player_death": [], "player_hurt": [], "weapon_fire": [], "round_freeze_end": [], "smokegrenade_detonate": [], "smokegrenade_expired": [], "inferno_startburn": [], "inferno_expire": [], "flashbang_detonate": [], "hegrenade_detonate": [], "bomb_planted": [], "bomb_defused": [], "bomb_exploded": []}
    # Warmup-Kill, der ignoriert werden muss
    ev["player_death"].append({"tick": 500, "attacker_steamid": ME, "user_steamid": "76561198000000006", "headshot": True, "weapon": "ak47"})
    score = {2: 0, 3: 0}; tick = 1000; r = 0; half_tick = None
    while max(score.values()) < 13:
        if r == 12: half_tick = tick
        team = lambda s: players[s]["team_first"] if half_tick is None else 5 - players[s]["team_first"]
        alive = set(players); t = tick + 1500
        ev["round_freeze_end"].append({"tick": tick + 1000})
        ev.setdefault("buytime_ended", []).append({"tick": tick + 1000 + 1280})
        eid = (r % 4) * 10   # wie in echten Demos: entityids kommen in späteren Runden wieder
        for kind, end_kind, off, dur in (("smokegrenade_detonate", "smokegrenade_expired", 1700, 1152), ("smokegrenade_detonate", "smokegrenade_expired", 1900, 1152),
                                         ("inferno_startburn", "inferno_expire", 2100, 448), ("flashbang_detonate", None, 1600, 0), ("hegrenade_detonate", None, 2300, 0)):
            eid += 1; gx, gy = point(rnd)
            ev[kind].append({"tick": tick + off, "x": gx, "y": gy, "z": 0, "entityid": eid, "user_steamid": rnd.choice(list(players))})
            if end_kind: ev[end_kind].append({"tick": tick + off + dur, "entityid": eid})
            if ev[kind][-1]["user_steamid"] == ME and kind in ("hegrenade_detonate", "inferno_startburn"):
                # Schaden meiner HE (Detonation, manchmal Direkttreffer im Flug mit 1) und meines Molotovs (beim
                # Brennen), auch an Mitspielern. Eigener Zufall, damit sich die übrigen Daten nicht verändern.
                rh = random.Random(seed * 4242 + eid)
                he = kind == "hegrenade_detonate"
                for _ in range(rh.randint(0, 3)):
                    v = rh.choice(sorted(players))
                    ev["player_hurt"].append({"tick": tick + off + (1 if he else rh.randint(10, dur - 10)),
                                              "attacker_steamid": ME, "user_steamid": v, "dmg_health": rh.randint(5, 40),
                                              "weapon": "hegrenade" if he else "inferno", "hitgroup": "generic"})
                if he and rh.random() < 0.5:
                    ev["player_hurt"].append({"tick": tick + off - 40, "attacker_steamid": ME, "user_steamid": rh.choice(sorted(players)),
                                              "dmg_health": 1, "weapon": "hegrenade", "hitgroup": "generic"})
            if kind == "flashbang_detonate":
                # Blendungen wie in echten Demos: gleicher Tick und entityid wie die Flash, kurz oder lang.
                # Eigener Zufallsgenerator, damit sich die übrigen simulierten Daten nicht verändern.
                rb = random.Random(seed * 1000 + r)
                thrower = ev[kind][-1]["user_steamid"]
                for s in players:
                    if rb.random() < 0.45:
                        ev.setdefault("player_blind", []).append({
                            "tick": tick + off, "entityid": eid, "attacker_steamid": thrower, "user_steamid": s,
                            "blind_duration": rb.choice([rb.uniform(0.1, 0.8), rb.uniform(1.5, 4.5)])})
        while len({team(s) for s in alive}) == 2 and rnd.random() > 0.08:
            a = rnd.choice(sorted(alive))   # sortiert: Set-Reihenfolge von Strings ändert sich pro Prozess
            enemies = [s for s in sorted(alive) if team(s) != team(a)]
            if not enemies: break
            v = rnd.choice(enemies)
            if ME in (a, v) and rnd.random() < skill: a, v = (ME, v) if a == ME else (v, a) if team(v)!=team(a) else (a,v)
            if v not in alive or a not in alive or team(a)==team(v): continue
            t += rnd.randint(30, 600)
            w = rnd.choice(["ak47","m4a1","awp","deagle","usp_silencer","glock","hegrenade"])
            for dmg in (rnd.randint(20, 60), 150):
                ht = t - 5 if dmg < 100 else t
                ev["player_hurt"].append({"tick": ht, "attacker_steamid": a, "user_steamid": v, "dmg_health": dmg, "weapon": w,
                                          "hitgroup": "head" if dmg >= 100 and rnd.random() < 0.45 else "chest"})
                if w != "hegrenade":
                    sp = rnd.choice([0, 20, 60, 150, 220]) if a == ME else 0
                    ev["weapon_fire"].append({"tick": ht, "user_steamid": a, "weapon": "weapon_" + ("m4a1_silencer" if w == "m4a1" else w), "user_velocity_X": sp, "user_velocity_Y": 0})
                    for miss in range(rnd.randint(0, 4)):
                        ev["weapon_fire"].append({"tick": ht - 6 - miss * 6, "user_steamid": a, "weapon": "weapon_" + w,
                                                  "user_velocity_X": rnd.choice([0, 30, 180]), "user_velocity_Y": 0})
            mates = [s for s in sorted(alive) if team(s) == team(a) and s != a]
            ast = rnd.choice(mates) if mates and rnd.random() < 0.3 else None
            vx, vy = point(rnd, HOT if v == ME and rnd.random() < 0.5 else None)
            ax, ay = point(rnd)
            mapz = (lambda: rnd.choice([-300, -650])) if d_map == "de_nuke" else (lambda: 0)
            ev["player_death"].append({"tick": t, "user_X": vx, "user_Y": vy, "user_Z": mapz(), "attacker_X": ax, "attacker_Y": ay, "attacker_Z": mapz(), "attacker_steamid": a, "user_steamid": v, "assister_steamid": ast,
                                       "headshot": rnd.random() < 0.45, "weapon": w, "noscope": w == "awp" and rnd.random() < .2, "penetrated": int(rnd.random() < .1), "thrusmoke": rnd.random() < .08, "attackerblind": rnd.random() < .05, "attackerinair": rnd.random() < .05, "attacker_name": players[a]["name"], "user_name": players[v]["name"], "assistedflash": bool(ast) and rnd.random() < 0.3})
            alive.discard(v)
        # Salven (fire_bullets) vor dem ersten Kill, wenn noch alle leben. Eigener Zufall, damit sich die übrigen
        # simulierten Daten nicht verändern. Winkel und Position füllt die Attrappe (Blick + Rückstoß).
        rs = random.Random(seed * 31337 + r)
        fb = ev.setdefault("fire_bullets", [])
        start = tick + 1100
        enemies_me = [s for s in players if team(s) != team(ME)]
        shooters = [(ME, rs.choice(enemies_me))] + [(s, None) for s in rs.sample([p for p in players if p != ME], 2)]
        for k, (s, target) in enumerate(shooters):
            w = (7 if r % 2 else 60) if s == ME else rs.choice([7, 60, 16])
            n = rs.randint(4, 12) if s == ME else rs.randint(3, 15)
            t0 = start + k * 120
            off = 2.5 if s != ME and k == 2 and r % 3 == 0 else 0   # abgeklungener Rückstoß (Pause) -> nicht ins Muster
            for i in range(n):
                fb.append({"tick": t0 + i * 6, "user_steamid": s, "item_def_index": w, "recoil_index": float(i) + off,
                           **({"_target": target} if target else {})})
                if target and i % 3 == 1:
                    ev.setdefault("bullet_damage", []).append({"tick": t0 + i * 6, "attacker_steamid": ME,
                                                               "victim_steamid": target, "recoil_index": float(i)})
        teams_alive = {team(s) for s in alive}
        elim = len(teams_alive) == 1
        winner = teams_alive.pop() if elim else rnd.choice([2, 3])
        # Grund wie in echten Demos (Text), ohne zusätzlichen Zufall, damit die übrigen Testdaten gleich bleiben
        reason = ("ct_killed" if winner == 2 else "t_killed") if elim else ("bomb_exploded" if winner == 2 else "target_saved")
        score[winner] += 1
        end = t + 200
        if rnd.random() < 0.5:
            bx, by = point(rnd, HOT)
            ev["bomb_planted"].append({"tick": tick + 2600, "user_steamid": rnd.choice(list(players)), "user_X": bx, "user_Y": by, "user_Z": 0, "site": 1})
            ev["bomb_exploded" if rnd.random() < .5 else "bomb_defused"].append({"tick": tick + 2600 + 2560, "user_steamid": None})
        ev["round_end"].append({"tick": end, "winner": "CT" if winner == 3 else "T", "reason": reason})
        # Wie in echten CS2-Demos: round_officially_ended kommt doppelt mit gleichem Tick
        ev["round_officially_ended"] += [{"tick": end + 448}, {"tick": end + 448}]
        tick = end + 448; r += 1
    # Rang am Matchende (rank_update) wie in echten Demos: Premier (Typ 11) mit CS Rating, dein Rating schließt
    # über die Matches lückenlos an, ein Spieler ohne Rating (0/0); Seed 3 ist Competitive (Typ 12, Rang 1–18).
    # Seed 5 ist ein FACEIT-Match: anderer Servername, kein rank_update
    rb = random.Random(seed * 7919 + 1)
    premier = seed % 8 != 3
    faceit = seed % 8 == 5
    server = "FACEIT.com | CS2 Server (Test)" if faceit else "Valve Counter-Strike 2 eu_west Server (Test)"
    end_team = {s: (p["team_first"] if half_tick is None else 5 - p["team_first"]) for s, p in players.items()}
    won_team = 2 if score[2] > score[3] else 3
    ev["rank_update"] = []
    for i, s in enumerate(players if not faceit else []):
        delta = rb.randint(60, 520) * (1 if end_team[s] == won_team else -1)
        if not premier:
            old = rb.randint(5, 15); new = max(1, min(18, old + (1 if delta > 0 else -1)))
        elif s == ME:
            old = RATING["me"]; new = old + delta; RATING["me"] = new
        elif i == 4:
            old = new = 0
        else:
            old = rb.randint(8000, 31000); new = old + delta
        ev["rank_update"].append({"tick": tick, "user_steamid": s, "rank_type_id": 11 if premier else 12, "rank_old": old,
                                  "rank_new": new, "rank_change": float(new - old), "num_wins": rb.randint(5, 200)})
    ev["server_cvar"] = [{"tick": 10, "name": "mp_maxrounds", "value": "24"}]
    # player_hurt.health = Rest-Leben nach dem Treffer. Wie in echten Demos ist dmg_health manchmal um 1 zu klein
    # (abgerundet), health stimmt -> hier bei jedem vierten Tick. Ohne Zufall, damit die Testdaten gleich bleiben.
    bounds = sorted({e["tick"] for e in ev["round_officially_ended"]})
    hp = {}
    for h in sorted(ev["player_hurt"], key=lambda h: h["tick"]):
        k = (sum(b < h["tick"] for b in bounds), h["user_steamid"])
        left = hp.get(k, 100)
        h["health"] = hp[k] = max(0, left - h["dmg_health"] - (1 if h["tick"] % 4 == 0 and 0 < h["dmg_health"] < left else 0))
    return {"map": d_map, "server": server, "players": players, "half_tick": half_tick or 10**9, "events": ev}


RATING = {"me": 14700}   # dein CS Rating, wird von Match zu Match fortgeschrieben
# Aufruf: gen_demos.py [Zielordner] [Anzahl, Standard 30]. Die letzte Demo wird als .dem.gz gespeichert.
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "demos")
COUNT = int(sys.argv[2]) if len(sys.argv) > 2 else 30
os.makedirs(OUT, exist_ok=True)
now = time.time()
for i in range(COUNT):
    d = make(i, 0.35 + i * 0.01)
    name = os.path.join(OUT, f"match_{i:03d}.dem" + (".gz" if i == COUNT - 1 else ""))
    data = json.dumps(d).encode()
    with (gzip.open if name.endswith(".gz") else open)(name, "wb") as f:
        f.write(data)
    os.utime(name, (now - (COUNT - i) * 86400, now - (COUNT - i) * 86400))
