"""
career/stories.py — now and then something happens at the club and wants an
answer: two choices, each with its effect written on it. Left alone, the
second answer is taken when the story gets old.

career.data["story"]: {"kind", "title", "text", "choices": [{"label",
"effect"}, x2], "until", ...what the answer needs}
"""
from datetime import date, timedelta

from app.tournament.effects import register_availability_rule

from . import manager
from . import players as P
from .board import add_confidence
from .model import CAREERS


def _squad(career):
    return [career.players[q] for q in career.clubs[career.user_club]["squad"] if q in career.players]


def _morale(career, pids, delta):
    for q in pids:
        c = career.cc(q)
        c["morale"] = round(max(0, min(100, c.get("morale", 60) + delta)), 1)


def _fatigue(p, delta):
    f = p.components.get("fatigue")
    if f is not None:
        f["level"] = int(max(0, min(100, f.get("level", 0) + delta)))


def _popularity(career, delta):
    club = career.clubs[career.user_club]
    club["popularity"] = round(max(5, min(100, club["popularity"] + delta)), 2)


def _next(career):
    from . import calendar
    t, f = calendar.human_fixture(career)
    return (t, f) if f is not None and f.involves(career.user_club) else (None, None)


# ── the stories: tell(career, rng) -> dict or None; answers: (yes, no) ────

def _rest(career, rng):
    tired = [p for p in sorted(_squad(career), key=P.best_overall, reverse=True)[:15]
             if (p.components.get("fatigue") or {}).get("level", 0) >= 35 and not p.conditions]
    _t, f = _next(career)
    if not tired or f is None:
        return None
    p = rng.choice(tired[:5])
    return {"pid": p.pid, "title": f"{p.name} wants a rest", "text": "He has played a lot lately.",
            "date": (f.date or "")[:10],
            "choices": [{"label": "Rest him", "effect": "misses the next match, comes back fresh"},
                        {"label": "He plays", "effect": "his morale drops"}]}


def _rest_yes(career, s):
    p = career.players[s["pid"]]
    career.data.setdefault("rested", {})[p.pid] = s["date"]
    _fatigue(p, -60)
    _morale(career, [p.pid], 8)
    from app.tournament import selection
    for t in career.tournaments:              # out of the team sheet too
        e = t.teams.get(career.user_club)
        if e is not None and p.pid in (e.selection or {}).get("players", []):
            e.selection = selection.auto_select(t, career.user_club)


def _rest_no(career, s):
    _morale(career, [s["pid"]], -8)


def _words(career, rng):
    _t, f = _next(career)
    if f is None or not manager.is_rival_match(career, f):
        return None
    name = career.clubs[career.data["rival"]["club"]]["name"]
    return {"fixture": f.id, "title": f"{name} say you are finished", "text": "The derby is next.",
            "choices": [{"label": "Answer back", "effect": "win and the board loves it, lose and it does not"},
                        {"label": "Stay quiet", "effect": "squad morale rises a little"}]}


def _words_yes(career, s):
    career.data["bet"] = s["fixture"]
    _popularity(career, 2)


def _words_no(career, s):
    _morale(career, career.clubs[career.user_club]["squad"], 2)


def _sponsor_day(career, rng):
    from . import club as C
    main = C.main_sponsor(career.clubs[career.user_club])
    if not main:
        return None
    pay = int(round(career.T["goal_money"] * 4 * career.clubs[career.user_club].get("price_scale", 1.0), -1))
    return {"pay": pay, "title": f"{main['name']} want a day with the team", "text": "",
            "choices": [{"label": "Accept", "effect": f"+{pay}k, the squad gets tired"},
                        {"label": "Refuse", "effect": "nothing changes"}]}


def _sponsor_yes(career, s):
    career.ledger(career.user_club, s["pay"], "sponsors")
    for p in _squad(career):
        _fatigue(p, 12)


def _youngster(career, rng):
    kids = [p for p in _squad(career) if P.age(career.cc(p.pid), career.today) <= 21
            and career.cc(p.pid).get("role") not in ("star", "first")]
    if not kids:
        return None
    p = max(kids, key=lambda q: (career.cc(q.pid).get("potential", 0), q.pid))
    return {"pid": p.pid, "title": f"{p.name} wants to play more", "text": "He is one of your best prospects.",
            "choices": [{"label": "Promise him games", "effect": "potential +2, unhappy if he sits out"},
                        {"label": "Be patient", "effect": "his morale drops"}]}


def _youngster_yes(career, s):
    c = career.cc(s["pid"])
    c["potential"] = min(97, c.get("potential", 75) + 2)
    c["role"], c["role_promised"] = "first", True
    _morale(career, [s["pid"]], 12)


def _youngster_no(career, s):
    _morale(career, [s["pid"]], -8)


def _tickets(career, rng):
    club = career.clubs[career.user_club]
    fair = career.T["ticket_reference"] * club.get("price_scale", 1.0)
    if club.get("ticket_price", fair) < fair * 0.9:
        return None
    return {"title": "Fans find tickets too dear", "text": "",
            "choices": [{"label": "Cut prices", "effect": "tickets -10%, popularity rises"},
                        {"label": "Keep prices", "effect": "popularity drops a little"}]}


def _tickets_yes(career, s):
    club = career.clubs[career.user_club]
    club["ticket_price"] = round(club["ticket_price"] * 0.9, 1)
    _popularity(career, 5)


def _tickets_no(career, s):
    _popularity(career, -2)


def _night(career, rng):
    squad = _squad(career)
    if len(squad) < 10:
        return None
    three = rng.sample(sorted(p.pid for p in squad), 3)
    return {"pids": three, "title": "Three players were out all night",
            "text": ", ".join(career.players[q].name for q in three),
            "choices": [{"label": "Fine them", "effect": "+30k, their morale drops"},
                        {"label": "Forgive them", "effect": "job security drops a little"}]}


def _night_yes(career, s):
    career.ledger(career.user_club, 30, "fines")
    _morale(career, [q for q in s["pids"] if q in career.players], -10)


def _night_no(career, s):
    add_confidence(career.clubs[career.user_club], -2)


def _dinner(career, rng):
    squad = _squad(career)
    if not squad or sum(career.cc(p.pid).get("morale", 60) for p in squad) / len(squad) > 66:
        return None
    return {"title": "The captain wants a team weekend", "text": "",
            "choices": [{"label": "Pay for it", "effect": "-60k, squad morale rises"},
                        {"label": "Not now", "effect": "nothing changes"}]}


def _dinner_yes(career, s):
    career.ledger(career.user_club, -60, "team events")
    _morale(career, career.clubs[career.user_club]["squad"], 7)


def _school(career, rng):
    return {"title": "A local school asks for a visit", "text": "",
            "choices": [{"label": "Send the stars", "effect": "popularity rises, they get tired"},
                        {"label": "Too busy", "effect": "nothing changes"}]}


def _school_yes(career, s):
    _popularity(career, 3)
    for p in sorted(_squad(career), key=P.best_overall, reverse=True)[:5]:
        _fatigue(p, 12)


def _nothing(career, s):
    pass


STORIES = {"rest": (_rest, _rest_yes, _rest_no), "words": (_words, _words_yes, _words_no),
           "sponsor_day": (_sponsor_day, _sponsor_yes, _nothing),
           "youngster": (_youngster, _youngster_yes, _youngster_no),
           "tickets": (_tickets, _tickets_yes, _tickets_no), "night": (_night, _night_yes, _night_no),
           "dinner": (_dinner, _dinner_yes, _nothing), "school": (_school, _school_yes, _nothing)}


# ── the clock ─────────────────────────────────────────────────────────────

def current(career):
    return career.data.get("story")


def week(career, rng):
    """Perhaps a new one: never two at once, never the same twice running,
    a derby's always when the derby is next."""
    s = current(career)
    if s and career.data["date"] > s["until"]:
        answer(career, 1)
    if not career.user_club or career.data.get("sacked") or current(career):
        return
    last = career.data.setdefault("story_log", [])
    since = (career.today - date.fromisoformat(last[-1][0])).days if last else 99
    recent = [k for _d, k in last[-3:]]
    kinds = []
    if since >= 7 and "words" not in recent[-1:]:
        kinds = ["words"]
    if since >= career.T["story_every"] and rng.random() < 0.5:
        rest = [k for k in STORIES if k != "words" and k not in recent]
        rng.shuffle(rest)
        kinds += rest
    for kind in kinds:
        told = STORIES[kind][0](career, rng)
        if told:
            career.data["story"] = dict(told, kind=kind, until=(career.today + timedelta(days=21)).isoformat())
            last.append([career.data["date"], kind])
            del last[:-10]
            return


def answer(career, choice):
    s = current(career)
    if not s:
        return {"ok": False, "text": "Too late."}
    career.data["story"] = None
    pid = s.get("pid")
    if pid and (pid not in career.players or career.players[pid].team_id != career.user_club):
        return {"ok": True, "text": ""}                  # he has left meanwhile
    choice = 0 if int(choice) == 0 else 1
    STORIES[s["kind"]][1 + choice](career, s)
    c = s["choices"][choice]
    return {"ok": True, "text": f"{c['label']}: {c['effect']}."}


def match_played(career, f):
    """The derby you answered back for."""
    if career.data.get("bet") != f.id:
        return
    career.data["bet"] = None
    won = f.result.winner_id() == career.user_club
    add_confidence(career.clubs[career.user_club], 6 if won else -6)


def _rested(t, player, ctx):
    career = CAREERS.get((t.components or {}).get("career"))
    day = (career.data.get("rested") or {}).get(player.pid) if career else None
    if not day:
        return None
    from .features import CURRENT
    f = (ctx.fixture if ctx else None) or CURRENT.get(t.id)
    when = (f.date or "")[:10] if f is not None else career.data["date"]
    return "resting" if when <= day else None


register_availability_rule("career_rest", _rested)
