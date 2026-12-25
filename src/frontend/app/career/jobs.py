"""
career/jobs.py — your job: sacked when the board has had enough (unless the
career says you can't be), and the clubs that want you. The same for every
competition; answering an offer moves you to that club.
"""
from datetime import timedelta

from . import board, ground, manager, market, sponsors, staff
from . import club as C


def offers(career):
    return career.data.setdefault("job_offers", [])


def _pool(career, sacked):
    """The clubs that would take you: once sacked, as big as yours or
    smaller; otherwise as big or bigger."""
    me = career.user_club
    if career.mode == "world_league":
        from . import worldleague as WL
        at = WL.DIVISIONS.index(WL.my_division(career))
        divs = WL.DIVISIONS[at:] if sacked else WL.DIVISIONS[:at + 1]
        return [c for d in divs for c in career.data["wl"]["divisions"][d] if c != me]
    clubs = sorted((c for c in career.league_clubs() if c != me), key=lambda c: career.clubs[c]["reputation"])
    rep = career.clubs[me]["reputation"]
    if sacked:
        return [c for c in clubs if career.clubs[c]["reputation"] <= rep] or clubs[:3]
    top = rep + 4 + manager.state(career)["rep"] / 5.0           # the biggest ask for a bigger name
    return [c for c in clubs if rep - 1 <= career.clubs[c]["reputation"] <= top]


def _offer(career, cid, rng, expires):
    lo, hi = career.T["job_bonus"]
    hi *= 0.7 + manager.state(career)["rep"] / 100.0           # a name is worth more
    out = {"id": f"job{rng.randint(0, 10 ** 9)}", "club": cid, "club_name": career.clubs[cid]["name"],
           "bonus": round(rng.uniform(lo, max(lo, hi)) * career.clubs[cid].get("price_scale", 1.0), -1), "expires": expires}
    if career.mode == "world_league":
        from . import worldleague as WL
        out["division"] = WL.division_of(career, cid)
    return out


def where(offer):
    """"Bath · Division 2" (the division in the World League only)."""
    if offer.get("division"):
        from .worldleague import NAMES
        return f"{offer['club_name']}  ·  {NAMES[offer['division']]}"
    return offer["club_name"]


def sack(career):
    """You lose your job; one to three clubs offer you theirs."""
    if career.data.get("sacked") or not career.user_club:
        return
    career.data["sacked"] = True
    manager.add_reputation(career, -8)
    career.news(f"{career.clubs[career.user_club]['name']} have sacked you.", "job")
    rng = career.rng("sacked", career.data["date"])
    pool = _pool(career, True)
    rng.shuffle(pool)
    career.data["job_offers"] = [_offer(career, c, rng, "9999-12-31") for c in pool[:rng.randint(1, 3)]]


def week(career, rng):
    """Old offers lapse; in a transfer window a winning run brings new ones."""
    if career.data.get("sacked") or not career.user_club:
        return
    today = career.data["date"]
    career.data["job_offers"] = [o for o in offers(career) if o.get("expires", "") >= today]
    streak = (career.clubs[career.user_club].get("board") or {}).get("streak", 0)
    if streak < 1 or len(offers(career)) >= 3 or not market.window_open(career):
        return
    chances = career.T["job_chance"]
    known = 0.6 + manager.state(career)["rep"] / 100.0
    if rng.random() >= known * chances[min(streak, len(chances)) - 1] / 100.0:
        return
    taken = {o["club"] for o in offers(career)}
    pool = [c for c in _pool(career, False) if c not in taken]
    if not pool:
        return
    o = _offer(career, rng.choice(pool), rng, (career.today + timedelta(days=21)).isoformat())
    offers(career).append(o)
    career.news(f"{o['club_name']} want you as their coach.", "job")


def answer(career, offer_id, accept=True):
    from . import world
    o = next((x for x in offers(career) if x["id"] == offer_id), None)
    if o is None:
        return {"ok": False, "text": "Offer gone."}
    offers(career).remove(o)
    if not accept:
        return {"ok": True, "text": "Declined."}
    old = career.user_club
    career.clubs[old].pop("cap_extra", None)
    world.switch_club(career, o["club"])
    career.data["job_offers"] = []
    career.data["sacked"] = False
    # what waited for an answer at the old club is its own business now
    career.data["market"]["offers"] = []
    career.data["market"]["talks"] = {}
    career.data["story"] = career.data["goal"] = career.data["bet"] = None
    staff.ensure(career)
    ground.ensure(career)
    sponsors.fill(career, old, career.rng("sponsors", old, career.data["date"]))
    career.ledger(o["club"], o["bonus"], "owner top-up")
    career.clubs[o["club"]]["board"] = {"confidence": 60, "streak": 0,
                                        "objectives": board.objectives(career, o["club"])}
    career.news(f"You take over at {o['club_name']}, leaving {career.clubs[old]['name']}.", "job")
    return {"ok": True, "text": f"Welcome to {o['club_name']}."}
