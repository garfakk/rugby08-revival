"""
career/api.py — what the career screens do (actions); what they read is
views.py. Every action returns a plain dict and saves the career.
"""
from app import matchday
from app.tournament import engine, lineups, selection
from app.tournament.strength import SLOT_POSITIONS

from . import (calendar, features, goals, ground, jobs, market, rollover, scoreline, sponsors, staff, stories, views,
               world)
from . import club as C
from .views import VIEWS  # noqa: F401  (the screens' views, one import)

def act(career, name, args):
    fn = ACTIONS.get(name)
    if fn is None:
        return {"ok": False, "text": f"unknown action {name}"}
    with career.lock:
        out = fn(career, **(args or {}))
        career.save()
    return out if isinstance(out, dict) else {"ok": True, "result": out}


def a_advance(career):
    r = calendar.advance(career)
    return {"ok": True, **r}


def a_week(career):
    return {"ok": True, **calendar.advance_week(career)}


def _human_due(career, fixture=None):
    for t in career.tournaments:
        f = engine.next_human_fixture(t)
        if f is not None and (fixture is None or f.id == fixture):
            return t, f
    return None, None


def a_sim_match(career, fixture=None):
    t, f = _human_due(career, fixture)
    if f is None:
        return {"ok": False, "text": "No match of yours is due."}
    calendar.simulate_fixture(career, t, f)
    calendar.finish_day(career, t)
    return {"ok": True, "score": f.result.score_text(), "fixture": f.id}


def a_sim_season(career):
    r = calendar.advance(career, include_human=True)
    return {"ok": True, **r}


def a_draft(career, fixture, home, away):
    t, f = career.find_fixture(fixture)
    engine.prepare_fixture(t, f)
    d = scoreline.draft(t, f, int(home), int(away), career.rng("draft", fixture, home, away))
    names = {}
    for side in ("home", "away"):
        team = getattr(f, side)
        names[side] = [{"pid": pid, "name": t.players[pid].name, "slot": i + 1}
                       for i, pid in enumerate(t.teams[team].selection.get("players", []))]
    return {"ok": True, "draft": d, "players": names, "knockout": f.knockout}


def a_submit(career, fixture, home_events, away_events, winner=None):
    t, f = career.find_fixture(fixture)
    if f.played:
        return {"ok": False, "text": "Already played."}
    calendar.record_manual(career, t, f, home_events, away_events, winner)
    calendar.finish_day(career, t)
    return {"ok": True, "score": f.result.score_text()}


def a_next_season(career):
    if not calendar.season_over(career):
        return {"ok": False, "text": "The season isn't over."}
    career.archive_season()
    return {"ok": True, "summary": rollover.run(career)}


def _entry(career, team):
    t = views.team_tournament(career, team)
    return t, t.teams[team]


def a_select(career, team, players):
    t, entry = _entry(career, team)
    players = [p for p in players if p in t.players][:matchday.tournament_size(t)]
    if len(players) < matchday.CLASSIC:
        return {"ok": False, "text": "22 players needed."}
    sel = {"players": players, "positions": SLOT_POSITIONS[:len(players)], "set_plays": dict(entry.set_plays),
           "roles": selection.pick_roles(t, team, players, (entry.selection or {}).get("roles")), "manual": True}
    entry.selection = sel
    lineups.set_default(entry, sel)
    for other in career.tournaments:          # same default in the season's other competitions
        if other is not t and team in other.teams:
            lineups.set_default(other.teams[team], sel)
    return {"ok": True}


def a_auto(career, team, on=True):
    for t in career.tournaments:
        if team in t.teams:
            e = t.teams[team]
            lineups.set_auto(e, bool(on))
            if on:
                e.selection = selection.auto_select(t, team)
    return {"ok": True}


def a_release(career, pid):
    return market.release(career, pid)


def a_list(career, pid, on=True):
    return market.set_listed(career, pid, on)


def a_offer(career, offer, accept):
    return market.respond(career, offer, bool(accept))


def a_calls(career, players=None, auto=False):
    nid = career.user_nation
    club = career.clubs[nid]
    club["calls"] = world.best_eligible(career, nid, 34) if auto or not players else list(players)
    world.refresh_nation_squad(career, nid)
    features.rebuild_duty(career)
    for t in career.tournaments:
        if nid in t.teams:
            t.teams[nid].selection = selection.auto_select(t, nid)
    return {"ok": True}


def a_bid(career, pid, years=2):
    return market.bid(career, pid, int(years))


def a_renew(career, pid, years=2):
    return market.renew(career, pid, int(years))


def a_upgrade(career, track):
    return C.upgrade_track(career, career.user_club, track)


def a_sponsor(career, spot, kind):
    return sponsors.sign(career, spot, kind)


def a_place_logo(career, spot, x, z, angle=0.0):
    return sponsors.place(career, spot, x, z, angle)


def a_ground_look(career, posts=None, grass=None, ball=None):
    return ground.set_look(career, posts, grass, ball)


def a_ads(career, mode):
    return ground.set_ads(career, mode)


def a_make_offer(career, pid, fee, years=2):
    return market.offer(career, pid, fee, int(years))


def a_presign(career, pid, years=2):
    return market.presign(career, pid, int(years))


def a_haggle(career, offer):
    return market.haggle(career, offer)


def a_goal(career, i):
    return goals.pick(career, i)


def a_story(career, choice):
    return stories.answer(career, choice)


def a_hire(career, role, i):
    return staff.hire(career, role, i)


def a_build(career, what):
    return ground.build(career, what)


def a_move(career, stadium):
    return ground.move(career, stadium)


def a_job(career, offer, accept=True):
    return jobs.answer(career, offer, bool(accept))


ACTIONS = {
    "advance": a_advance, "week": a_week, "sim_match": a_sim_match, "sim_season": a_sim_season,
    "draft": a_draft, "submit": a_submit, "next_season": a_next_season, "select": a_select, "auto": a_auto,
    "bid": a_bid, "renew": a_renew, "release": a_release, "list": a_list, "offer": a_offer,
    "upgrade": a_upgrade, "sponsor": a_sponsor, "place_logo": a_place_logo, "ads": a_ads, "ground_look": a_ground_look, "calls": a_calls, "job": a_job,
    "make_offer": a_make_offer, "presign": a_presign, "haggle": a_haggle, "goal": a_goal, "story": a_story,
    "hire": a_hire, "build": a_build, "move": a_move,
}
