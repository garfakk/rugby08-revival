"""
career/calendar.py — the weekly clock over the season's tournaments.

advance() moves the career date week by week (weekly ticks: recovery,
training, money, pitch, market...) and plays the fixtures of every
tournament in date order, AI ones simulated, until a fixture of the user's
team is due (or the season is over). Every career fixture goes through
pre_match() / post_match() (attendance, money, pitch, crowd...).
"""
from datetime import date, timedelta

from app.tournament import engine, manual, weather

from . import board, cabinet, cup, features, goals, ground, jobs, manager, market, staff, stories
from . import club as C
from . import players as P


# ── dates ─────────────────────────────────────────────────────────────────

def _day_fixtures(t):
    return [f for f in t.fixtures_on(t.day) if not f.played]


def _fdate(f):
    return date.fromisoformat(f.date[:10]) if f.date else None


def candidates(career):
    """[(date, tournament)] of each unfinished tournament's current matchday."""
    out = []
    for t in career.tournaments:
        if t.finished:
            continue
        todays = [f for f in _day_fixtures(t) if f.ready]
        dates = [_fdate(f) for f in todays if _fdate(f)]
        if dates:
            out.append((min(dates), t))
        elif todays:
            out.append((career.today, t))
    return sorted(out, key=lambda c: c[0])


def human_fixture(career, t=None):
    """Your next match (the earliest of your competitions'): (t, f)."""
    # not engine.next_human_fixture: it knows its own competition's day only
    found = [(tt, f) for tt in ([t] if t else career.tournaments) for f in tt.fixtures
             if not f.played and f.ready and engine.is_human_fixture(tt, f)]
    return min(found, key=lambda x: x[1].date or "9999", default=(None, None))


def due_human(career):
    """The user's fixture due now (the earliest tournament day holding one)."""
    for d, t in candidates(career):
        f = engine.next_human_fixture(t)
        if f is not None and _fdate(f) and _fdate(f) <= d + timedelta(days=1):
            return t, f
        break
    return None, None


def window(career):
    """'summer' / 'winter' / None."""
    d = career.today
    league = career.league
    first = min((_fdate(f) for f in league.fixtures if f.date), default=None) if league else None
    if first and d < first:
        return "summer"
    if d.month == 1:
        return "winter"
    return None


def season_over(career):
    return all(t.finished for t in career.tournaments)


# ── weekly tick ───────────────────────────────────────────────────────────

def week_tick(career):
    T = career.T
    rng = career.rng("week", career.data["date"])
    load = T["training_load"]
    faster = 1 + staff.perk_value(career, career.user_club, "recovery") / 100.0
    for pid, p in career.players.items():
        c = p.components.get("career")
        if not c or c.get("retired"):
            continue
        club = career.clubs.get(p.team_id) or {}
        f = p.components.get("fatigue")
        fitness = int(p.base.get("fitness") or 60)
        rec = T["fatigue_recovery"] + (fitness - 60) / 5.0 + T["fitness_effect"] * (C.skill(club, "fitness") - 10)
        if p.team_id == career.user_club:
            rec *= faster
        if f is not None:
            f["level"] = int(max(0, min(100, f.get("level", 0) - rec + load)))
        c["morale"] = round(c.get("morale", 60) + (60 - c.get("morale", 60)) * 0.05 * T["morale_drift"], 1)
        if p.team_id == career.user_club and c.get("morale", 60) < 25 and not c.get("asked_out"):
            c["asked_out"] = True
            career.news(f"{p.name} is unhappy and asks to leave (morale {round(c['morale'])}).", "morale",
                        [p.team_id], pid)
    for cid, club in career.clubs.items():
        if club["kind"] != "club":
            continue
        C.pitch_week(career, club)
        career.ledger(cid, -C.running_cost_week(career, cid), "wages & running costs")
        career.ledger(cid, C.merch_week(career, club), "merchandise")
        if career.today.day <= 7:
            # the first week of a month: a twelfth of the broadcast deal and
            # of every sponsor's fixed fee (bonuses are paid as they are won)
            career.ledger(cid, C.tv_money(career, club) / 12.0, "broadcast")
            fixed = sum(float(s.get("fixed") or 0) for s in club.get("sponsors", []))
            if fixed:
                career.ledger(cid, fixed / 12.0, "sponsors")
    features.straps_week(career, rng)
    if career.user_club and career.today.month in (1, 4) and career.today.day <= 7:
        ending = [career.players[q].name for q in career.clubs[career.user_club]["squad"]
                  if int(career.cc(q).get("contract", {}).get("until", 9999)) <= int(career.season)]
        if ending:
            career.news(f"Contracts ending this season: {', '.join(ending)}.", "contract", [career.user_club])
    ground.week(career)
    market.week(career, rng)
    stories.week(career, career.rng("story", career.data["date"]))
    jobs.week(career, career.rng("jobs", career.data["date"]))
    career.set_today(career.today + timedelta(days=7))


# ── a fixture ─────────────────────────────────────────────────────────────

def pre_match(career, t, f):
    features.CURRENT[t.id] = f
    home = career.clubs.get(f.home) or {}
    fc = weather.forecast(t, f, career.ds)
    own_pitch = home if home.get("kind") == "club" and str(f.stadium_id) == str(home.get("stadium_id")) else None
    cond = C.pitch_condition(own_pitch, fc)
    info = {"forecast": fc, "condition": cond, "home_club": f.home if home.get("kind") == "club" else None,
            "texture": C.texture_name(t, f, own_pitch, cond, career.ds), "dirt": C.dirt_level(cond),
            "pitch_health": (own_pitch or {}).get("pitch", {}).get("health")}
    if own_pitch is not None:
        att = C.attendance(career, home, f, t, career.rng("att", f.id))
        info.update(att)
    else:
        info.update({"attendance": None, "fill": 0.9, "crowd": "full"})
    info["fans"] = C.fans_in_colours(home, career.clubs.get(f.away) or {})
    career.data["match_info"][f.id] = info
    _mult, inj = C.condition_effect(cond)
    t.components["_injury_rate_base"] = t.components.get("_injury_rate_base", t.options.get("injury_rate", 1.0))
    t.options["injury_rate"] = t.components["_injury_rate_base"] * inj
    return info


def post_match(career, t, f):
    features.CURRENT.pop(t.id, None)
    t.options["injury_rate"] = t.components.get("_injury_rate_base", 1.0)
    info = career.data["match_info"].get(f.id) or {}
    res = f.result
    if res is None:
        return
    T = career.T
    home, away = career.clubs.get(f.home) or {}, career.clubs.get(f.away) or {}
    winner = res.winner_id()
    if home.get("kind") == "club" and info.get("attendance") is not None:
        career.ledger(f.home, info["gate"] + info["hospitality"] - info["costs"], "matchday")
        C.pitch_wear(career, home, info.get("forecast") or {})
        home.setdefault("fills", []).append(info.get("fill", 0))
        rec = career.data["records"].setdefault(f.home, {})
        if info["attendance"] > rec.get("attendance", {}).get("value", 0):
            rec["attendance"] = {"value": info["attendance"], "date": career.data["date"],
                                 "stadium": info.get("stadium")}
    if away.get("kind") == "club":
        career.ledger(f.away, -T["travel_per_away"], "travel")
    for side, club in ((res.home, home), (res.away, away)):
        if club.get("kind") != "club":
            continue
        won, drew = winner == side.team_id, winner is None
        club["popularity"] = round(max(5, min(100, club["popularity"] + (T["popularity_win"] if won else 0 if drew
                                                                          else T["popularity_loss"]))), 2)
        opp = away if club is home else home
        favourite = club["reputation"] >= opp.get("reputation", 75)
        board.match_result(career, side.team_id, won, drew, favourite)
        if side.team_id == career.user_club:
            manager.match_played(career, f, favourite)
            goals.settle(career, f)
            stories.match_played(career, f)
        for s in club.get("sponsors", []):
            b = s.get("bonus") or {}
            amount = 0
            if b.get("kind") == "win" and won:
                amount = b["amount"]
            elif b.get("kind") == "try_bonus" and side.tries >= 4:
                amount = b["amount"]
            elif b.get("kind") == "home_sellout" and club is home and info.get("fill", 0) >= 0.98:
                amount = b["amount"]
            if amount:
                career.ledger(side.team_id, amount, "sponsor bonus")
    for side in (res.home, res.away):
        if side.team_id in career.human_ids():
            _records(career, side.team_id, res, winner == side.team_id, winner is None)
    if career.mode == "world_league":
        from . import worldleague
        worldleague.post_match(career, t, f)
    cup.post_match(career, t, f)
    for tt in career.tournaments:
        if tt.finished and tt.id not in career.data.setdefault("closed", []):
            career.data["closed"].append(tt.id)
            cabinet.close_tournament(career, tt)


def _records(career, cid, res, won, drew):
    rec = career.data["records"].setdefault(cid, {})
    own, opp = (res.home, res.away) if res.home.team_id == cid else (res.away, res.home)
    margin = own.points - opp.points
    if margin > rec.get("biggest_win", {}).get("margin", 0):
        rec["biggest_win"] = {"margin": margin, "score": f"{own.points}-{opp.points}",
                              "opponent": career.clubs.get(opp.team_id, {}).get("name"), "date": career.data["date"]}
    streak = rec.setdefault("streak", 0)
    rec["streak"] = streak + 1 if won else 0
    if rec["streak"] > rec.get("best_streak", 0):
        rec["best_streak"] = rec["streak"]


def simulate_fixture(career, t, f):
    pre_match(career, t, f)
    engine.simulate_fixture(t, f)
    post_match(career, t, f)


def record_manual(career, t, f, home_events, away_events, winner=None):
    """A score the user typed in (events from scoreline.draft, maybe edited)."""
    pre_match(career, t, f)
    engine.prepare_fixture(t, f)
    result = manual.build_result(t, f, home_events, away_events, winner=winner, decided_by="tries" if winner else "")
    # misses: conversions not kicked for every try
    for side in (result.home, result.away):
        tries = side.tries
        kicker = max(side.players, key=lambda l: l.conversions + l.penalties, default=None)
        if kicker is not None and kicker.conversions + kicker.penalties:
            kicker.conversions_attempted = max(kicker.conversions_attempted, tries)
            kicker.penalties_attempted = kicker.penalties + (1 if kicker.penalties else 0)
    engine.record_result(t, f, result)
    post_match(career, t, f)
    return result


def _sim_day(career, t, include_human=False):
    done = 0
    for f in list(t.fixtures_on(t.day)):
        if f.played or not f.ready:
            continue
        if engine.is_human_fixture(t, f) and not include_human:
            continue
        simulate_fixture(career, t, f)
        done += 1
    return done


def advance(career, include_human=False, max_steps=5000):
    """Play forward until a user's match is due (or, include_human, to the
    end of the season, or the sack). Returns {"stop": "human"|"season_end"|
    "sacked"|"stuck", ...}."""
    steps = 0
    while steps < max_steps:
        steps += 1
        if season_over(career):
            career.data["finished_season"] = True
            return {"stop": "season_end"}
        if include_human and career.data.get("sacked"):
            return {"stop": "sacked"}
        cands = candidates(career)
        if not cands:
            return {"stop": "stuck"}
        d, t = cands[0]
        while career.today + timedelta(days=7) <= d:
            week_tick(career)
        if d > career.today:
            career.set_today(d)
        f = engine.next_human_fixture(t)
        if f is not None and not include_human:
            for g in list(t.fixtures_on(t.day)):
                if not g.played and g.ready and not engine.is_human_fixture(t, g) and (g.date or "") <= (f.date or ""):
                    simulate_fixture(career, t, g)
            return {"stop": "human", "tournament": t.id, "fixture": f.id}
        if not _sim_day(career, t, include_human=include_human):
            return {"stop": "stuck"}
    return {"stop": "steps"}


def finish_day(career, t):
    """After the user's match: the rest of its matchday."""
    _sim_day(career, t)


def advance_week(career):
    """One week only (pre-season, a quiet week). Stops early when a match is due."""
    cands = candidates(career)
    if cands and cands[0][0] <= career.today + timedelta(days=6):
        return advance(career)
    week_tick(career)
    return {"stop": "week"}
