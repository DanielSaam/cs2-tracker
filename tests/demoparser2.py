# Test-Attrappe für demoparser2: liest die von gen_demos.py erzeugten JSON-"Demos" mit fertigen Events
# und erfindet Tick-Daten (Positionen, Blickrichtung, Ausrüstung, Sichtkontakte) deterministisch.
import json, math
import pandas as pd
from layout import point, RECTS

DISPLAY = {"ak47": "AK-47", "m4a1": "M4A4", "awp": "AWP", "deagle": "Desert Eagle", "usp_silencer": "USP-S",
           "glock": "Glock-18", "hegrenade": "HE Grenade"}
HELD = ["AK-47", "M4A1-S", "AWP", "Desert Eagle", "USP-S", "Glock-18", "Flashbang", "knife_t", "Butterfly Knife"]
BUY_LEVELS = [900, 1600, 3300, 4700, 5600]


class Rnd:
    """Schneller, deterministischer Zufall (xorshift32). random.Random pro Zeile zu erzeugen war der größte
    Zeitfresser der Attrappe. Gleiche Schnittstelle wie random.Random, soweit layout.point() sie braucht."""
    __slots__ = ("x",)

    def __init__(self, seed: int):
        self.x = ((seed * 2654435761) ^ 0x9E3779B9) & 0xFFFFFFFF or 1

    def random(self) -> float:
        x = self.x
        x ^= (x << 13) & 0xFFFFFFFF
        x ^= x >> 17
        x ^= (x << 5) & 0xFFFFFFFF
        self.x = x
        return x / 4294967296

    def uniform(self, a, b):
        return a + (b - a) * self.random()

    def choice(self, seq):
        return seq[int(self.random() * len(seq))]

    def randint(self, a, b):
        return a + int(self.random() * (b - a + 1))


class DemoParser:
    def __init__(self, path):
        with open(path) as f:
            self.d = json.load(f)
        self._k = None
        self._ids = [(s, int(s), info) for s, info in self.d["players"].items()]
        # Wie in echten Demos: Wer in der laufenden Runde gestorben ist, hat bis zum Rundenende 0 HP
        ends = sorted({e["tick"] for e in self.d["events"].get("round_officially_ended", [])})
        self._dead: dict[str, list[tuple[int, int]]] = {}
        for e in self.d["events"].get("player_death", []):
            t = e["tick"]
            end = next((b for b in ends if b > t), 10 ** 9)
            self._dead.setdefault(str(e["user_steamid"]), []).append((t, end))

    def _alive(self, s: str, t: int) -> bool:
        return not any(d <= t < end for d, end in self._dead.get(s, ()))

    def _kills(self):
        if self._k is None:
            self._k = {(e["tick"], str(e["attacker_steamid"])): e["weapon"]
                       for e in self.d["events"].get("player_death", []) if e.get("attacker_steamid")}
        return self._k

    def parse_header(self):
        return {"map_name": self.d["map"], "server_name": self.d.get("server", "Valve Counter-Strike 2 (Test)")}

    def parse_event(self, name, player=None, other=None):
        return pd.DataFrame(self.d["events"].get(name, []))

    def parse_ticks(self, props, ticks=None):
        ht, nuke = self.d["half_tick"], self.d["map"] == "de_nuke"
        want = set(props)
        cols = {k: [] for k in ("tick", "steamid", "name", "team_num", "X", "Y", "Z", "health")}
        extra = [p for p in ("yaw", "pitch", "duck_amount", "current_equip_value", "active_weapon_name",
                             "approximate_spotted_by") if p in want]
        for p in extra:
            cols[p] = []
        kills = self._kills() if "active_weapon_name" in want else {}
        for t in ticks:
            teams = {n: (info["team_first"] if t < ht else 5 - info["team_first"]) for _, n, info in self._ids}
            pistol = t < 3500 or ht < t < ht + 2500
            for s, n, info in self._ids:
                team = teams[n]
                rnd = Rnd(n * 1000003 + t)
                x, y = point(rnd)
                if "yaw" in want:   # Replay: gleichmäßige Bewegung
                    x0, y0, x1, y1 = RECTS[n % len(RECTS)]
                    ph = (n % 97) / 97 * 6.28
                    cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) * .4, (y1 - y0) * .4
                    x, y = cx + rx * math.cos(t / 400 + ph), cy + ry * math.sin(t / 530 + ph)
                    cols["yaw"].append(math.degrees(math.atan2(ry * math.cos(t / 530 + ph) / 530,
                                                               -rx * math.sin(t / 400 + ph) / 400)))
                cols["tick"].append(t)
                cols["steamid"].append(n)
                cols["name"].append(info["name"])
                cols["team_num"].append(team)
                cols["X"].append(x)
                cols["Y"].append(y)
                cols["Z"].append(rnd.choice([-300, -650]) if nuke else 0)
                cols["health"].append(100 if self._alive(s, t) else 0)
                if "pitch" in want:
                    cols["pitch"].append(rnd.uniform(-4, 6))
                if "duck_amount" in want:
                    cols["duck_amount"].append(rnd.choice([0.0, 0.0, 0.0, 1.0]))
                if "current_equip_value" in want:
                    # Kaufart pro Team und Runde mit Streuung pro Spieler; Pistolenrunden zu Beginn jeder Hälfte
                    if pistol:
                        cols["current_equip_value"].append(800)
                    else:
                        level = Rnd(team * 1000003 + t // 100).choice(BUY_LEVELS)
                        cols["current_equip_value"].append(max(200, level + rnd.randint(-400, 400)))
                if "active_weapon_name" in want:
                    # Angreifer hält einen Tick vor dem Kill die Kill-Waffe, alle anderen eine zufällige
                    kill = kills.get((t + 1, s))
                    cols["active_weapon_name"].append(DISPLAY.get(kill, kill) if kill else rnd.choice(HELD))
                if "approximate_spotted_by" in want:
                    # Gegner sehen diesen Spieler in festen Zeitfenstern (alle paar Sekunden für ~1 s)
                    cols["approximate_spotted_by"].append(
                        [o for o, ot in teams.items() if ot != team and (t // 64 + n + o) % 6 == 0])
        return pd.DataFrame(cols)
