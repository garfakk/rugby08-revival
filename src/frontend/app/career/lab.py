"""
career/lab.py — balance runs (headless, never saved).

A run builds throw-away careers (never saved) for the chosen league and
club, and plays N seasons x M seeds headless under a manager "policy":

  good      hires better staff when affordable, fair ticket price, best
            sponsor offers, training ground / medical when cash allows,
            renews useful players, rents a big ground only for marquee
            fixtures with a positive forecast
  bad       never touches staff, overprices tickets, rents the biggest
            ground for every bookable home match, lets contracts run out
  passive   does nothing at all (AI-like baseline)

Results per season: place, cash, squad strength (best 23), average
attendance, rental net, league average overall, champion.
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
        for s in sorted(career.data["staff_pool"], key=lambda s: -s["skill"]):
            cur = club["staff"].get(s["role"], {})
            if s["skill"] >= cur.get("skill", 0) + 3 and club["finance"]["cash"] > s["wage"] * 4:
                api.a_hire(career, s["id"])
        for o in sorted(career.data["sponsor_offers"], key=lambda o: -o["fixed"]):
            api.a_sponsor(career, o["id"], True)
        club["ticket_price"] = round(T["ticket_reference"] * club["price_scale"] * 1.05, 1)
        for key in ("training", "medical", "academy", "drainage"):
            lvl = club["facilities"].get(key, 0)
            cost = C.facility_cost(T, key, lvl)
            if lvl < C.FACILITIES[key][1] and club["finance"]["cash"] > cost * 3:
                api.a_build(career, key)
        # renew the useful players whose contract ends this season
        squad = sorted((career.players[q] for q in club["squad"]), key=P.best_overall, reverse=True)
        for p in squad[:26]:
            if P.years_left(career, p) == 0 and P.age(career.cc(p.pid), career.today) <= 31:
                api.a_renew(career, p.pid, P.asking_wage(career, p, cid), 2, career.cc(p.pid).get("role", "first"))
    elif policy == "bad":
        club["ticket_price"] = round(T["ticket_reference"] * club["price_scale"] * 1.8, 1)
        for o in career.data["sponsor_offers"][:1]:
            api.a_sponsor(career, o["id"], True)


def _policy_rentals(career, policy):
    if policy not in ("good", "bad"):
        return
    cid = career.user_club
    club = career.clubs[cid]
    view = api.stadium_view(career)
    venues = view["venues"]
    if not venues:
        return
    for f in view["home_fixtures"]:
        if not f["bookable"] or f.get("rental"):
            continue
        t, fx = career.find_fixture(f["id"])
        if policy == "bad":
            v = max(venues, key=lambda v: v["capacity"])
            api.a_rent(career, f["id"], v["id"], club["ticket_price"])
        else:
            opp = career.clubs.get(fx.away, {})
            if opp.get("reputation", 0) < 84:
                continue
            best = None
            for v in [v for v in venues if v["country"] == club.get("country")][:6]:
                fc = C.rental_forecast(career, club, fx, t, v["id"], club["ticket_price"])
                if fc["profit_expected"] > fc["home_net_expected"] + 30 and (fc["loss_chance"] or 0) < 0.25:
                    if best is None or fc["profit_expected"] > best[0]:
                        best = (fc["profit_expected"], v)
            if best:
                api.a_rent(career, f["id"], best[1]["id"], club["ticket_price"])


def _season_metrics(career):
    cid = career.user_club
    club = career.clubs[cid]
    squad = sorted((P.best_overall(career.players[q]) for q in club["squad"]), reverse=True)[:23]
    infos = [v for v in career.data["match_info"].values() if v.get("home_club") == cid and v.get("attendance")]
    rentals = [v for v in infos if v.get("rental")]
    return {"cash": round(club["finance"]["cash"]), "squad23": round(sum(squad) / max(1, len(squad)), 2),
            "attendance": round(sum(v["attendance"] for v in infos) / max(1, len(infos))),
            "rentals": len(rentals), "rental_net": round(sum(v["net"] for v in rentals), 1),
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
            # play in chunks so rentals can be booked ahead
            guard = 0
            while not calendar.season_over(c) and guard < 400:
                guard += 1
                _policy_rentals(c, policy)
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
                      for k in ("place", "cash", "squad23", "attendance", "rental_net", "popularity", "league_avg")}
                     for i in range(n)]
    champs = {}
    for runs in out.values():
        for r in runs:
            for s in r["seasons"]:
                champs[s["champion"]] = champs.get(s["champion"], 0) + 1
    return {"runs": out, "summary": summ, "champions": champs}
