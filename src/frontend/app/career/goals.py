"""
career/goals.py — the match goal: before each match of your club, one of
three to go for; its money is paid from the match's real result, played in
the game or simulated. A harder goal pays more; a derby pays half as much again.

career.data["goal"]: {"fixture", "picked", "options": [{id, text, reward, ...}]}
career.data["goal_result"]: the last one: {"fixture", "text", "met", "reward"}
"""
from app.tournament import simulator
from app.tournament.strength import group_of

from . import manager
from . import players as P
from .board import add_confidence

YOUNG = 21


def _young(career):
    club = career.clubs[career.user_club]
    return [q for q in club["squad"] if P.age(career.cc(q), career.today) <= YOUNG
            and not career.players[q].conditions]


def _scorer(career, rng):
    """One of your best runners."""
    squad = [career.players[q] for q in career.clubs[career.user_club]["squad"] if not career.players[q].conditions]
    runners = sorted((p for p in squad if group_of(P.position(p)) in ("back_three", "centre")),
                     key=P.best_overall, reverse=True)[:4]
    return rng.choice(runners) if runners else None


def _options(career, t, f):
    """Three goals of three kinds: the result, the style, the people."""
    rng = career.rng("goal", f.id)
    me = career.user_club
    opp = career.clubs[f.away if f.home == me else f.home]["name"]
    p = simulator.win_probability(t, f)
    p = max(0.05, min(0.95, p if f.home == me else 1 - p))
    if p < 0.45:
        result = {"id": "win", "text": f"Beat {opp}", "chance": p}
    else:
        by = 15 if p > 0.72 else 8
        result = {"id": "margin", "n": by, "text": f"Win by {by} or more", "chance": p * (0.55 if by == 8 else 0.45)}
    if rng.random() < 0.6:
        n = 3 if p < 0.4 else 4 if p < 0.72 else 5
        style = {"id": "tries", "n": n, "text": f"Score {n} tries", "chance": {3: 0.5, 4: 0.42, 5: 0.4}[n]}
    else:
        n = 1 if p > 0.6 else 2
        style = {"id": "defence", "n": n, "chance": 0.35 if n == 1 else 0.45,
                 "text": f"Concede {n} tries at most" if n > 1 else "Concede 1 try at most"}
    man = _scorer(career, rng)
    if len(_young(career)) >= 3 and (man is None or rng.random() < 0.45):
        people = {"id": "young", "n": 2, "text": f"Start 2 players under {YOUNG + 1}", "chance": 0.7}
    elif man is not None:
        people = {"id": "scorer", "pid": man.pid, "text": f"{man.name} scores a try", "chance": 0.2}
    else:
        people = {"id": "win", "text": f"Beat {opp}", "chance": p}
    scale = career.clubs[me].get("price_scale", 1.0) * (1.5 if manager.is_rival_match(career, f) else 1.0)
    out = []
    for o in (result, style, people):
        if any(o["text"] == x["text"] for x in out):
            continue
        pay = career.T["goal_money"] * scale * min(4.0, 1.0 / max(0.2, o.pop("chance")))
        out.append(dict(o, reward=max(10, int(round(pay, -1)))))
    return out


def current(career, t, f):
    """The goals of `f` (your club's match): made once, the first picked."""
    if t is None or f is None or not career.user_club or not f.involves(career.user_club) or f.played:
        return None
    g = career.data.get("goal")
    if not g or g["fixture"] != f.id:
        options = _options(career, t, f)
        g = career.data["goal"] = {"fixture": f.id, "options": options, "picked": 0}
    return g


def pick(career, i):
    g = career.data.get("goal")
    if not g or not 0 <= int(i) < len(g["options"]):
        return {"ok": False, "text": "No goal to pick."}
    g["picked"] = int(i)
    return {"ok": True}


def met(career, o, res):
    me = career.user_club
    mine, other = res.side(me), res.opponent(me)
    kind = o["id"]
    if kind == "win":
        return res.winner_id() == me
    if kind == "margin":
        return mine.points - other.points >= o["n"]
    if kind == "tries":
        return mine.tries >= o["n"]
    if kind == "defence":
        return other.tries <= o["n"]
    if kind == "scorer":
        line = mine.line(o["pid"])
        return bool(line and line.tries)
    young = [l for l in mine.players if l.started and l.pid in career.players
             and P.age(career.cc(l.pid), career.today) <= YOUNG]
    return len(young) >= o["n"]


def settle(career, f):
    """After the match: the picked goal is paid, or not. A forfeit never is."""
    g = career.data.get("goal")
    if not g or g["fixture"] != f.id:
        return None
    career.data["goal"] = None
    o = g["options"][g["picked"]]
    ok = f.result.source != "forfeit" and met(career, o, f.result)
    out = career.data["goal_result"] = {"fixture": f.id, "text": o["text"], "met": ok, "reward": o["reward"]}
    if ok:
        me = career.user_club
        career.ledger(me, o["reward"], "match goals")
        add_confidence(career.clubs[me], 1.5)
        manager.add_reputation(career, 0.3)
        manager.state(career)["goals"] += 1
    return out
