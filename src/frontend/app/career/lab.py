"""
career/lab.py — balance runs (headless, never saved).

A run builds throw-away careers (never saved) for the chosen league and
club, and plays N seasons x M seeds headless under a manager "policy":

  good      upgrades the training ground and medical centre when funds
            allow, takes the best main sponsor, renews useful players
  bad       never upgrades, lets contracts run out
  passive   does nothing at all (AI-like baseline)

Results per season: place, funds, squad strength (best 23), average
attendance, league average overall, champion.
"""
import copy

from . import api, calendar, features, rollover, tuning, world
from . import club as C
from . import players as P
from .model import CAREERS


def _policy_season_start(career, policy):
    cid = career.user_club
    club = career.clubs[cid]
    T = career.T
    if policy == "good":
        if career.data.get("sponsor_choice"):
            api.a_main_sponsor(career)
        for key in ("training", "medical", "academy", "stadium"):
            lvl = club["tracks"].get(key, 0)
            if lvl < C.TRACK_MAX and club["finance"]["cash"] > C.track_cost(T, key, lvl) * 3:
                api.a_upgrade(career, key)
        squad = sorted((career.players[q] for q in club["squad"]), key=P.best_overall, reverse=True)
        for p in squad[:26]:
            if P.years_left(career, p) == 0 and P.age(career.cc(p.pid), career.today) <= 31:
                api.a_renew(career, p.pid, 2)


def _season_metrics(career):
    cid = career.user_club
    club = career.clubs[cid]
    squad = sorted((P.best_overall(career.players[q]) for q in club["squad"]), reverse=True)[:23]
    infos = [v for v in career.data["match_info"].values() if v.get("home_club") == cid and v.get("attendance")]
    return {"cash": round(club["finance"]["cash"]), "squad23": round(sum(squad) / max(1, len(squad)), 2),
            "attendance": round(sum(v["attendance"] for v in infos) / max(1, len(infos))),
            "popularity": round(club["popularity"], 1)}


def run_one(ds, setup, policy, seed, seasons, tuning_values=None, label="", progress=None):
    tuning_values = tuning_values or tuning.DEFAULTS
    c = world.create(ds, setup, copy.deepcopy(tuning_values), seed=seed)
    features.rebuild_duty(c)
    rows = []
    try:
        for s in range(seasons):
            if progress:
                progress(f"{label}: season {s + 1}/{seasons}")
            _policy_season_start(c, policy)
            guard = 0
            while not calendar.season_over(c) and guard < 400:
                guard += 1
                r = calendar.advance(c)
                if r["stop"] == "human":
                    api.a_sim_match(c)
                elif r["stop"] in ("stuck", "steps"):
                    break
            m = _season_metrics(c)
            summary = rollover.run(c)
            m.update({"season": summary["season"], "place": summary.get("user_place"),
                      "champion": summary.get("champion"), "league_avg": summary.get("league_avg_ovr")})
            rows.append(m)
    finally:
        CAREERS.pop(c.id, None)
    return rows


def run(ds, setup, seasons=5, seeds=(1, 2), policies=("good", "bad"), tuning_values=None, progress=None):
    """{"runs": {policy: [{seed, seasons: [metrics]}]}, "summary": {policy: [averages per season]},
    "champions": {team: titles}}."""
    values = copy.deepcopy(tuning_values or tuning.DEFAULTS)
    out = {}
    for pol in policies:
        out[pol] = [{"seed": sd, "seasons": run_one(ds, setup, pol, sd, seasons, values, f"{pol} seed {sd}", progress)}
                    for sd in seeds]
    summ = {}
    for pol, runs in out.items():
        n = min(len(r["seasons"]) for r in runs)
        summ[pol] = [{k: round(sum(r["seasons"][i][k] for r in runs) / len(runs), 2)
                      for k in ("place", "cash", "squad23", "attendance", "popularity", "league_avg")}
                     for i in range(n)]
    champs = {}
    for runs in out.values():
        for r in runs:
            for s in r["seasons"]:
                champs[s["champion"]] = champs.get(s["champion"], 0) + 1
    return {"runs": out, "summary": summ, "champions": champs}
