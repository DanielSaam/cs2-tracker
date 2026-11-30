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


# Spray: Rückstoß pro Waffe und Kugel-Nummer als (Pitch, Yaw) in Grad, wie aim_punch (Pitch negativ = nach oben).
# Schussrichtung in fire_bullets = Blickwinkel + Rückstoß. Mein Blick (ME) zielt bei Salven auf den Kopf des Ziels
# und gleicht SPRAY_COMP des Rückstoßes aus -> jede Kugel liegt (1 - SPRAY_COMP) * Rückstoß neben dem Kopf.
SPRAY_COMP = 0.6
EYE_STAND, EYE_DUCK = 64, 46


def punch(weapon: int, i: float) -> tuple[float, float]:
    side = {7: 0.9, 60: 0.5, 16: -0.6}.get(weapon, 0.7)
    return -1.1 * min(i, 9) - 0.05 * i, side * math.sin(i / 2.5) if i >= 4 else 0.0


# Granaten-Flugbahnen: Event -> (Projektil-Klasse, Flugzeit in Ticks, Ticks liegen danach, entityid-Versatz)
GRENADE_SIM = {"smokegrenade_detonate": ("CSmokeGrenadeProjectile", 120, 600, 0),
               "flashbang_detonate": ("CFlashbangProjectile", 70, 0, 0),
               "hegrenade_detonate": ("CHEGrenadeProjectile", 100, 300, 0),
               "inferno_startburn": ("CMolotovProjectile", 60, -1, 5000)}


def eye_z(z, duck):
    return z + EYE_STAND - (EYE_STAND - EYE_DUCK) * duck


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

        # Meine Salven: Tick -> (Ziel, Kugel-Nummer, Waffe), damit mein Blick dort auf das Ziel zeigt
        mine = [e for e in self.d["events"].get("fire_bullets", []) if e.get("_target")]
        self.me = str(mine[0]["user_steamid"]) if mine else None
        self._aim = {e["tick"]: (str(e["_target"]), e["recoil_index"], e["item_def_index"]) for e in mine}

    def _alive(self, s: str, t: int) -> bool:
        return not any(d <= t < end for d, end in self._dead.get(s, ()))

    def _state(self, n: int, t: int, motion: bool) -> dict:
        """Position und Blick eines Spielers zu einem Tick, unabhängig davon, welche Felder abgefragt werden
        (außer motion = Replay-Bewegung, die es nur gibt, wenn yaw abgefragt wird)."""
        rnd = Rnd(n * 1000003 + t)
        x, y = point(rnd)
        yaw = 0.0
        if motion:   # Replay: gleichmäßige Bewegung
            x0, y0, x1, y1 = RECTS[n % len(RECTS)]
            ph = (n % 97) / 97 * 6.28
            cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) * .4, (y1 - y0) * .4
            x, y = cx + rx * math.cos(t / 400 + ph), cy + ry * math.sin(t / 530 + ph)
            yaw = math.degrees(math.atan2(ry * math.cos(t / 530 + ph) / 530, -rx * math.sin(t / 400 + ph) / 400))
        z = rnd.choice([-300, -650]) if self.d["map"] == "de_nuke" else 0
        side = Rnd(n * 7919 + t * 31 + 1)
        return {"x": x, "y": y, "z": z, "yaw": yaw, "pitch": side.uniform(-4, 6),
                "duck": Rnd(n * 7919 + t * 31 + 2).choice([0.0, 0.0, 0.0, 1.0])}

    def _eye(self, s: str, n: int, t: int, motion: bool) -> tuple[float, float]:
        """Blickwinkel (Pitch, Yaw). Bei meinen Salven: auf den Kopf des Ziels minus SPRAY_COMP * Rückstoß."""
        st = self._state(n, t, motion)
        aim = self._aim.get(t) if s == self.me else None
        if not aim:
            return st["pitch"], st["yaw"]
        target, i, w = aim
        tg = self._state(int(target), t, motion)
        dx, dy, dz = tg["x"] - st["x"], tg["y"] - st["y"], eye_z(tg["z"], tg["duck"]) - eye_z(st["z"], st["duck"])
        p, yw = -math.degrees(math.atan2(dz, math.hypot(dx, dy))), math.degrees(math.atan2(dy, dx))
        pp, py = punch(w, i)
        return p - SPRAY_COMP * pp, yw - SPRAY_COMP * py

    def _fire_bullets(self) -> list[dict]:
        rows = []
        for e in self.d["events"].get("fire_bullets", []):
            s, t = str(e["user_steamid"]), e["tick"]
            st = self._state(int(s), t, True)
            p, yw = self._eye(s, int(s), t, True)
            pp, py = punch(e["item_def_index"], e["recoil_index"])
            rows.append({k: v for k, v in e.items() if k != "_target"} | {
                "angles_x": p + pp, "angles_y": yw + py, "origin_x": st["x"], "origin_y": st["y"],
                "origin_z": eye_z(st["z"], st["duck"])})
        return rows

    def _kills(self):
        if self._k is None:
            self._k = {(e["tick"], str(e["attacker_steamid"])): e["weapon"]
                       for e in self.d["events"].get("player_death", []) if e.get("attacker_steamid")}
        return self._k

    def parse_grenades(self):
        """Flugbahnen wie in echten Demos: eine Zeile pro Tick und Projektil, Klasse "...Projectile". Start an der
        Replay-Position des Werfers (wie parse_ticks mit yaw), über einen Abpraller zum Detonationspunkt.
        Smoke und HE bleiben danach noch liegen, das Molotov-Projektil verschwindet einen Tick vor dem Feuer
        (das Feuer hat eine andere entityid)."""
        kinds = GRENADE_SIM
        cols = {k: [] for k in ("grenade_type", "grenade_entity_id", "x", "y", "z", "tick", "steamid", "name")}
        names = {s: info["name"] for s, info in self.d["players"].items()}
        for evn, (cls, flight, after, id_off) in kinds.items():
            for e in self.d["events"].get(evn, []):
                s, te = str(e["user_steamid"]), e["tick"]
                t0 = te - flight
                st = self._state(int(s), t0 - 1, True)
                ax, ay, az = st["x"], st["y"], st["z"] + 60
                bx, by, bz = e["x"], e["y"], e.get("z", 0)
                # Abpraller bei 70 % des Wegs, 80 Units seitlich versetzt
                dx, dy = bx - ax, by - ay
                ln = math.hypot(dx, dy) or 1
                mx, my = ax + 0.7 * dx - 80 * dy / ln, ay + 0.7 * dy + 80 * dx / ln
                k1 = int(flight * 0.7)
                for t in range(t0, te + after + 1):
                    i = t - t0
                    if i <= k1:
                        f = i / k1
                        x, y, z = ax + (mx - ax) * f, ay + (my - ay) * f, az + (bz - az) * f + 200 * f * (1 - f)
                    elif i <= flight:
                        f = (i - k1) / (flight - k1)
                        x, y, z = mx + (bx - mx) * f, my + (by - my) * f, bz + 40 * f * (1 - f)
                    else:
                        x, y, z = bx, by, bz
                    cols["grenade_type"].append(cls)
                    cols["grenade_entity_id"].append(e["entityid"] + id_off)
                    cols["x"].append(x); cols["y"].append(y); cols["z"].append(z)
                    cols["tick"].append(t); cols["steamid"].append(int(s)); cols["name"].append(names.get(s, ""))
        # Wie in echten Demos auch die gehaltenen Granaten (ohne Position), die herausgefiltert werden müssen
        cols["grenade_type"].append("CSmokeGrenade"); cols["grenade_entity_id"].append(1)
        for k, v in (("x", float("nan")), ("y", float("nan")), ("z", float("nan")), ("tick", 1200)):
            cols[k].append(v)
        cols["steamid"].append(int(self.me or 0)); cols["name"].append("")
        return pd.DataFrame(cols)

    def parse_header(self):
        return {"map_name": self.d["map"], "server_name": self.d.get("server", "Valve Counter-Strike 2 (Test)")}

    def parse_event(self, name, player=None, other=None):
        if name == "fire_bullets":
            return pd.DataFrame(self._fire_bullets())
        return pd.DataFrame(self.d["events"].get(name, []))

    def parse_ticks(self, props, ticks=None):
        ht, nuke = self.d["half_tick"], self.d["map"] == "de_nuke"
        want = set(props)
        cols = {k: [] for k in ("tick", "steamid", "name", "team_num", "X", "Y", "Z", "health")}
        extra = [p for p in ("yaw", "pitch", "duck_amount", "current_equip_value", "active_weapon_name",
                             "approximate_spotted_by", "is_airborne") if p in want]
        for p in extra:
            cols[p] = []
        kills = self._kills() if "active_weapon_name" in want else {}
        for t in ticks:
            teams = {n: (info["team_first"] if t < ht else 5 - info["team_first"]) for _, n, info in self._ids}
            pistol = t < 3500 or ht < t < ht + 2500
            for s, n, info in self._ids:
                team = teams[n]
                rnd = Rnd(n * 1000003 + t + 17)      # für Ausrüstung und Waffe
                st = self._state(n, t, "yaw" in want)
                if "yaw" in want or "pitch" in want:
                    p, yw = self._eye(s, n, t, "yaw" in want)
                if "yaw" in want:
                    cols["yaw"].append(yw)
                cols["tick"].append(t)
                cols["steamid"].append(n)
                cols["name"].append(info["name"])
                cols["team_num"].append(team)
                cols["X"].append(st["x"])
                cols["Y"].append(st["y"])
                cols["Z"].append(st["z"])
                cols["health"].append(100 if self._alive(s, t) else 0)
                if "pitch" in want:
                    cols["pitch"].append(p)
                if "duck_amount" in want:
                    cols["duck_amount"].append(st["duck"])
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
                if "is_airborne" in want:
                    cols["is_airborne"].append((n + t // 16) % 7 == 0)
                if "approximate_spotted_by" in want:
                    # Gegner sehen diesen Spieler in festen Zeitfenstern (alle paar Sekunden für ~1 s)
                    cols["approximate_spotted_by"].append(
                        [o for o, ot in teams.items() if ot != team and (t // 64 + n + o) % 6 == 0])
        return pd.DataFrame(cols)
