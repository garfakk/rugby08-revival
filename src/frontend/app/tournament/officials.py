"""
tournament/officials.py — The referee of each match, and what he remembers.

Who refereed is kept with the result (result.extra["referee"]); the rest is
read back from the results, so undoing a match undoes its grudge.

A real person (referees.py "real") holds no grudge. A team's terms with the
others go from -3 (a grudge) to 3, over its last
MEMORY matches with him: a red card costs 2, a yellow one 1, and so do three
more shots at goal given away than received; a clean match when the other side
was the one punished gives 1 back.
"""
from app import referee_profile, referees
from shared.user_prefs import user_prefs

from .events import on

MEMORY = 4
WORST = 3
SHOTS = 3        # shots at goal between the two sides that make a one-sided match


def _appointed(pool, t, fixture) -> str:
    from .engine import fixture_rng
    choice = t.options.get("referee")
    if choice in pool:
        return choice
    # random, or none (left) to choose
    return referees.draw("all", pool, fixture_rng(t, fixture, "referee").random()) or referees.STOCK


def fixture_referee(pool, t, fixture) -> str:
    """The id of the fixture's referee among `pool`: option "referee", one for
    every match or drawn (the same every time for the same fixture). A played
    fixture keeps the one it had ("" = the game's own)."""
    result = getattr(fixture, "result", None)
    if result is not None:
        return result.extra.get("referee") or referees.STOCK
    return _appointed(pool, t, fixture)


@on("match_completed", priority=95)
def _remember(t, fixture, result, rng):
    # a real result had its own referee, a forfeit none
    if not user_prefs.expert_mode or result.source in ("real", "forfeit"):
        return
    rid = _appointed(referees.load(), t, fixture)
    if rid:
        result.extra["referee"] = rid


def meetings(t, rid, team_id) -> list:
    """The team's played fixtures he refereed, oldest first."""
    return [f for f in sorted(t.fixtures, key=lambda f: f.day)
            if rid and f.played and f.involves(team_id) and f.result.extra.get("referee") == rid]


def _shots(side):
    return sum(p.penalties_attempted for p in side.players)


def _mark(fixture, team_id) -> int:
    mine, other = fixture.result.side(team_id), fixture.result.opponent(team_id)
    against = _shots(other) - _shots(mine)
    if mine.red_cards:
        return -2
    if mine.yellow_cards or against >= SHOTS:
        return -1
    return 1 if other.yellow_cards or other.red_cards or against <= -SHOTS else 0


def record(t, rid, team_id) -> dict:
    """{"matches", "wins", "yellows", "reds", "terms"} of a team with him."""
    met = meetings(t, rid, team_id)
    sides = [f.result.side(team_id) for f in met]
    marks = sum(_mark(f, team_id) for f in met[-MEMORY:])
    return {"matches": len(met), "wins": sum(f.result.winner_id() == team_id for f in met),
            "yellows": sum(s.yellow_cards for s in sides), "reds": sum(s.red_cards for s in sides),
            "terms": max(-WORST, min(WORST, marks))}


def briefing(pool, t, fixture, crowd=1.0):
    """What to know before `fixture`: {"id", "referee" (the record in `pool`),
    "home" / "away" (record()), "favour"}; None with the game's own referee,
    or when all whistle the same."""
    rid = fixture_referee(pool, t, fixture) if user_prefs.expert_mode and referee_profile.active() else ""
    if rid not in pool:
        return None
    home, away = (record(t, rid, tid) for tid in (fixture.home, fixture.away))
    if referee_profile.is_real(pool[rid]):
        home["terms"] = away["terms"] = 0
    return {"id": rid, "referee": pool[rid], "home": home, "away": away,
            "favour": referee_profile.favour(pool[rid], crowd, fixture.neutral, (home["terms"], away["terms"]))}
