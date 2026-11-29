# Test-Attrappe für demoparser2: liest die von gen_demos.py erzeugten JSON-"Demos".
# Test-Attrappe: "Demos" sind JSON-Dateien mit fertigen Events.
import json, random, pandas as pd
from layout import point, RECTS
import math
class DemoParser:
    def __init__(self, path):
        self.d = json.load(open(path))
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
                rnd = random.Random(hash((s, t)) & 0xffffffff)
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
                rows.append({"tick": t, "steamid": int(s), "name": info["name"], "team_num": team,
                             "X": x, "Y": y, "Z": z, "health": 100, **extra})
        return pd.DataFrame(rows)
