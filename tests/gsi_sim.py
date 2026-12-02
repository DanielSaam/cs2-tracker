"""
GSI-Attrappe: schickt Pakete wie CS2 (Game State Integration) an die Live-Ansicht, zum Ansehen des Reiters Ingame
ohne Spiel. Ein Match auf einer Map: Kaufzeit, Runde mit Schaden und Kills, Bombe, Rundenende, Tod mit Zuschauen.

Aufruf:  python tests/gsi_sim.py [Port] [config.json] [Map] [Sekunden pro Schritt]
Token aus der config.json (vorher im Reiter Ingame „Ingame-Daten einrichten“ klicken).
"""
from __future__ import annotations

import json
import sys
import time
import urllib.request
from pathlib import Path

ME = "76561198000000001"


def packet(token: str, map_name: str, r: int, phase: str, ct: int, t: int, money: int, dmg: int, kills: int,
           health: int, wins: dict, bomb: str = "", win: str = "", loss: tuple = (1, 1), mine: bool = True, map_phase: str = "live") -> dict:
    return {
        "provider": {"name": "Counter-Strike: Global Offensive", "appid": 730, "version": 14070, "steamid": ME,
                     "timestamp": int(time.time())},
        "map": {"mode": "competitive", "name": map_name, "phase": map_phase, "round": r,
                "team_ct": {"score": ct, "consecutive_round_losses": loss[0]},
                "team_t": {"score": t, "consecutive_round_losses": loss[1]},
                "round_wins": wins},
        "round": {"phase": phase, **({"bomb": bomb} if bomb else {}), **({"win_team": win} if win else {})},
        "player": {"steamid": ME if mine else "76561198000000002", "name": "Ich" if mine else "Mitspieler", "team": "T",
                   "activity": "playing",
                   "match_stats": {"kills": 9 + kills, "assists": 3, "deaths": 6, "mvps": 2, "score": 24},
                   "state": {"health": health, "armor": 100 if health else 0, "helmet": True, "flashed": 0, "money": money,
                             "round_kills": kills, "round_killhs": min(kills, 1), "round_totaldmg": dmg, "equip_value": 4600},
                   "weapons": {"weapon_0": {"name": "weapon_knife_t", "type": "Knife", "state": "holstered"},
                               "weapon_1": {"name": "weapon_glock", "type": "Pistol", "ammo_clip": 20, "ammo_clip_max": 20,
                                            "ammo_reserve": 120, "state": "holstered"},
                               "weapon_2": {"name": "weapon_ak47", "type": "Rifle", "ammo_clip": 30 - kills * 7,
                                            "ammo_clip_max": 30, "ammo_reserve": 90, "state": "active"},
                               "weapon_3": {"name": "weapon_flashbang", "type": "Grenade", "ammo_reserve": 2, "state": "holstered"},
                               "weapon_4": {"name": "weapon_smokegrenade", "type": "Grenade", "ammo_reserve": 1, "state": "holstered"}}},
        # kein „phase_countdowns“: als Spieler kam der im echten Spiel nicht an (Foto vom Nutzer, 01.12.2026)
        "auth": {"token": token},
    }


def data_dir() -> Path:
    """Datenordner wie im Tracker (CS2_DATA_DIR oder Standard)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from cs2tracker import default_data_dir
    return default_data_dir()


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8730
    cfg = Path(sys.argv[2]) if len(sys.argv) > 2 else data_dir() / "config.json"
    map_name = sys.argv[3] if len(sys.argv) > 3 else "de_mirage"
    step = float(sys.argv[4]) if len(sys.argv) > 4 else 3
    token = json.loads(cfg.read_text(encoding="utf-8")).get("gsi_token") or sys.exit("Kein gsi_token in " + str(cfg))
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def send(p: dict) -> None:
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/gsi", json.dumps(p).encode(), {"Content-Type": "application/json"})
        with opener.open(req, timeout=5) as r:
            r.read()
        time.sleep(step)

    ct = t = 0
    wins: dict[str, str] = {}
    money = 4250
    loss = [1, 1]     # Verlustzähler CT, T wie in CS2: Start 1, Niederlage +1 (höchstens 5), Sieg −1

    def lose(team: int) -> None:
        loss[team] = min(loss[team] + 1, 5)
        loss[1 - team] = max(loss[1 - team] - 1, 0)

    for r in range(30):
        send(packet(token, map_name, r, "freezetime", ct, t, money, 0, 0, 100, wins, loss=tuple(loss)))
        money = max(0, money - 3700)
        send(packet(token, map_name, r, "live", ct, t, money, 45, 0, 100, wins, loss=tuple(loss)))
        send(packet(token, map_name, r, "live", ct, t, money, 127, 1, 64, wins, loss=tuple(loss)))
        lost = r % 3 == 2
        if lost:   # gestorben: CS2 zeigt den beobachteten Mitspieler
            send(packet(token, map_name, r, "live", ct, t, money, 127, 1, 0, wins, loss=tuple(loss)))
            send(packet(token, map_name, r, "live", ct, t, money, 40, 0, 80, wins, mine=False, loss=tuple(loss)))
            wins[str(r + 1)] = "ct_win_elimination"
            ct += 1
            lose(1)
            money += 1400 + 300
            send(packet(token, map_name, r, "over", ct, t, money, 127, 1, 0, wins, win="CT", loss=tuple(loss)))
        else:
            for _ in range(3):   # Bombe liegt ein paar Schritte (Timer im Reiter zählt selbst weiter)
                send(packet(token, map_name, r, "live", ct, t, money, 214, 2, 64, wins, bomb="planted", loss=tuple(loss)))
            wins[str(r + 1)] = "t_win_bomb"
            t += 1
            lose(0)
            money += 3500 + 600
            send(packet(token, map_name, r, "over", ct, t, money, 214, 2, 64, wins, bomb="exploded", win="T", loss=tuple(loss)))
        money = min(money, 16000)
        print(f"Runde {r + 1}: {t}:{ct}, ${money}", flush=True)
        if max(t, ct) == 13:   # Spielende (MR12): CS2 schickt die Map-Phase „gameover“
            send(packet(token, map_name, r + 1, "over", ct, t, money, 0, 0, 100, wins, loss=tuple(loss), map_phase="gameover"))
            print("Match vorbei", flush=True)
            break


if __name__ == "__main__":
    main()
