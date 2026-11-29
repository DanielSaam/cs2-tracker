# Test-Attrappe für demoparser2: liest die von gen_demos.py erzeugten JSON-"Demos".
# Test-Attrappe: "Demos" sind JSON-Dateien mit fertigen Events.
import json, random, pandas as pd
from layout import point, RECTS
import math
DISPLAY = {"ak47": "AK-47", "m4a1": "M4A4", "awp": "AWP", "deagle": "Desert Eagle", "usp_silencer": "USP-S",
           "glock": "Glock-18", "hegrenade": "HE Grenade"}
HELD = ["AK-47", "M4A1-S", "AWP", "Desert Eagle", "USP-S", "Glock-18", "Flashbang", "knife_t", "Butterfly Knife"]


class DemoParser:
    def __init__(self, path):
        with open(path) as f:
            self.d = json.load(f)
        self._k = None

    def _kills(self):
        if self._k is None:
            self._k = {(e["tick"], str(e["attacker_steamid"])): e["weapon"]
                       for e in self.d["events"].get("player_death", []) if e.get("attacker_steamid")}
        return self._k
    def parse_header(self):
        return {"map_name": self.d["map"]}
    def parse_event(self, name, player=None, other=None):
        rows = self.d["events"].get(name, [])
        return pd.DataFrame(rows)
    def parse_ticks(self, props, ticks=None):
        rows = []
        for t in ticks:
            for s, info in self.d["players"].items():
                team = info["team_first"] if t < self.d["half_tick"] else 5 - info["team_first"]
                rnd = random.Random(hash((int(s), t)) & 0xffffffff)   # int statt str: String-Hashes ändern sich pro Prozess
                x, y = point(rnd)
                yaw = None
                if "yaw" in props:   # Replay: gleichmäßige Bewegung
                    x0, y0, x1, y1 = RECTS[int(s) % len(RECTS)]
                    ph = (int(s) % 97) / 97 * 6.28
                    cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) * .4, (y1 - y0) * .4
                    x, y = cx + rx * math.cos(t / 400 + ph), cy + ry * math.sin(t / 530 + ph)
                    yaw = math.degrees(math.atan2(ry * math.cos(t / 530 + ph) / 530, -rx * math.sin(t / 400 + ph) / 400))
                z = rnd.choice([-300, -650]) if self.d["map"] == "de_nuke" else 0
                extra = {"yaw": yaw} if yaw is not None else {}
                if "current_equip_value" in props:
                    # Kaufart pro Team und Runde, dazu etwas Streuung pro Spieler; Pistolenrunden zu Beginn jeder Hälfte
                    ht = self.d["half_tick"]
                    if t < 3500 or ht < t < ht + 2500:
                        extra["current_equip_value"] = 800
                    else:
                        level = random.Random(hash((team, t // 100)) & 0xffffffff).choice([900, 1600, 3300, 4700, 5600])
                        extra["current_equip_value"] = max(200, level + rnd.randint(-400, 400))
                if "active_weapon_name" in props:
                    # Angreifer hält einen Tick vor dem Kill die Kill-Waffe, alle anderen eine zufällige
                    kill = self._kills().get((t + 1, s))
                    extra["active_weapon_name"] = DISPLAY.get(kill, kill) if kill else rnd.choice(HELD)
                if "pitch" in props:
                    extra["pitch"] = rnd.uniform(-4, 6)
                if "duck_amount" in props:
                    extra["duck_amount"] = rnd.choice([0.0, 0.0, 0.0, 1.0])
                if "approximate_spotted_by" in props:
                    # Gegner sehen diesen Spieler in festen Zeitfenstern (alle paar Sekunden für ~1 s)
                    enemies = [o for o, oi in self.d["players"].items()
                               if (oi["team_first"] if t < self.d["half_tick"] else 5 - oi["team_first"]) != team]
                    extra["approximate_spotted_by"] = [int(o) for o in enemies if (t // 64 + int(s) + int(o)) % 6 == 0]
                rows.append({"tick": t, "steamid": int(s), "name": info["name"], "team_num": team,
                             "X": x, "Y": y, "Z": z, "health": 100, **extra})
        return pd.DataFrame(rows)
