"""Career soak: N seasons through CareerSession (every match simulated, save
and reload between seasons), printing per season: matches, end date, squad
sizes, cash, place, board, save size. Real data pack, saves in a temp folder.

  .venv/bin/python tools/career_soak.py top_14@2024 10101 10001 5
                                        (league edition, club, nation, seasons)
"""
import os, sys, tempfile, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "tests"), os.path.join(ROOT, "src", "frontend"), os.path.join(ROOT, "src")]
from test_tournament_realism import Store
from shared.config import config
config.directory_career_saves = tempfile.mkdtemp(); config.mod_data_directory = os.path.join(ROOT, "data")
from app.career.session import CareerSession
from app.career import players as P
ds = Store(); ds.tournaments = {}
setup = {"name": "soak", "role": "both", "league": sys.argv[1], "club": sys.argv[2], "nation": sys.argv[3],
         "internationals": ["six_nations", "nations_championship", "world_cup"], "squads": "real", "preset": "standard"}
s = CareerSession.new(ds, setup, seed=11)
for season in range(int(sys.argv[4])):
    t0 = time.time()
    c = s.career
    n = 0
    while not s.season_over():
        r = s.advance()
        if r["stop"] == "human":
            t, f = s.due()
            assert f is not None, ("due None after human stop", c.data["date"])
            s.simulate(t, f); n += 1
        elif r["stop"] in ("stuck", "steps"):
            raise SystemExit(f"STUCK {r} {c.data['date']}")
    end = c.data["date"]
    clubs = [x for x in c.clubs.values() if x["kind"] == "club"]
    sizes = sorted(len(x["squad"]) for x in clubs)
    small = min(clubs, key=lambda x: len(x["squad"]))["name"]
    me = c.clubs[c.user_club]
    print(f"{c.season}: my matches {n}, end {end}, squads {sizes[0]}({small})-{sizes[-1]} mine {len(me['squad'])}, cash {round(me['finance']['cash'])}, "
          f"{time.time() - t0:.0f}s", flush=True)
    if os.environ.get("SOAK_LEDGER"): print("   ledger", {k: round(v) for k, v in sorted(me["finance"].get("season", {}).items())}, flush=True)
    assert end <= f"{c.season}-07-31", end
    r = s.next_season(); assert r.get("ok"), r
    sid = s.id; s.save(); s.close(); s = CareerSession.load(sid, ds)
    size = os.path.getsize(os.path.join(config.directory_career_saves, sid, "career.json"))
    print(f"   -> {s.career.season} place {r['summary'].get('user_place')} board {(r['summary'].get('board') or {}).get('verdict')} "
          f"save {size // 1024} KB, league avg {r['summary']['league_avg_ovr']}", flush=True)

import json
raw = json.load(open(os.path.join(config.directory_career_saves, s.id, "career.json")))
print({k: len(json.dumps(v)) // 1024 for k, v in raw["data"].items() if len(json.dumps(v)) > 20000})
print("players", len(json.dumps(raw["players"])) // 1024, "tournaments", len(json.dumps(raw["tournaments"])) // 1024, "n players", len(raw["players"]))
