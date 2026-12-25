"""
career/staff.py — the four people who work for you: attack, defence, fitness
and recruitment. Each has stars (1-5) and one perk; you pick one of three
when a job is free, or replace anyone. No wages to follow: hiring costs once.

Their stars also set how good the club's training and medical care are
(club tracks "training" and "medical", which the AI clubs still pay for).
club["people"]: {role: {name, stars, perk, until}}; the candidates of the
season: career.data["staff_market"].
"""
from app.tournament.effects import register_stat_modifier
from app.tournament.strength import FORWARD_GROUPS, group_of

from . import club as C
from . import manager

ROLES = {"attack": "Attack coach", "defence": "Defence coach", "fitness": "Fitness coach",
         "recruitment": "Recruiter"}
# perk -> (what it says, its value for 1..5 stars)
PERKS = {
    "attack": {"kicker": ("Goal kicker +{0}", (2, 3, 5, 7, 9)), "speed": ("Backs speed +{0}", (1, 1, 2, 3, 4)),
               "passing": ("Passing +{0}", (1, 2, 3, 4, 5))},
    "defence": {"tackling": ("Tackling +{0}", (1, 1, 2, 3, 4)), "scrum": ("Scrum +{0}", (1, 2, 3, 4, 6)),
                "lineout": ("Lineout +{0}", (1, 2, 3, 4, 6))},
    "fitness": {"recovery": ("Recovery {0}% faster", (10, 15, 20, 30, 40)),
                "injuries": ("Injuries {0}% shorter", (10, 15, 20, 30, 40)),
                "growth": ("Players improve {0}% faster", (5, 10, 15, 20, 30))},
    "recruitment": {"fees": ("Fees {0}% lower", (4, 7, 10, 14, 18)), "wages": ("Wages {0}% lower", (2, 3, 5, 7, 9)),
                    "youth": ("Academy potential +{0}", (1, 1, 2, 3, 4))},
}
COST = (80, 200, 380, 650, 1000)


def perk_value(career, cid, perk):
    """What `perk` is worth at the club (0: nobody has it)."""
    if cid != career.user_club:
        return 0
    for role, who in ((career.clubs.get(cid) or {}).get("people") or {}).items():
        if who and who["perk"] == perk:
            return PERKS[role][perk][1][who["stars"] - 1]
    return 0


def perk_text(role, who):
    text, values = PERKS[role][who["perk"]]
    return text.replace("{0}", str(values[who["stars"] - 1]))


def _name(career, rng):
    pool = career.data.get("name_pool") or {}
    first, last = pool.get("first") or [], pool.get("last") or []
    if not first or not last:
        records = [p.base for p in career.players.values() if p.base.get("last_name")]
        first, last = ([r[k] for r in records if r.get(k)] for k in ("first_name", "last_name"))
    if not first or not last:
        return "Smith"
    return f"{rng.choice(sorted(first))} {rng.choice(sorted(last))}"


def _person(career, role, stars, rng, perk=None):
    return {"name": _name(career, rng), "stars": max(1, min(5, int(stars))),
            "perk": perk or rng.choice(sorted(PERKS[role])), "until": int(career.season) + rng.randint(1, 3)}


def cost(career, who):
    scale = career.clubs[career.user_club].get("price_scale", 1.0)
    return int(round(COST[who["stars"] - 1] * scale, -1))


def ensure(career):
    """Your club has its people and the season its candidates (a new club's
    first people come from how well it trained before you)."""
    cid = career.user_club
    if not cid:
        return
    club = career.clubs[cid]
    if "people" not in club:
        rng = career.rng("people", cid)
        tr = club.get("tracks") or {}
        level = {"attack": tr.get("training", 1), "defence": tr.get("training", 1), "fitness": tr.get("medical", 1),
                 "recruitment": max(1, round((club["reputation"] - 66) / 8.0))}
        club["people"] = {r: _person(career, r, max(1, level[r]), rng) for r in ROLES}
        sync(career, club)
    m = career.data.get("staff_market") or {}
    if m.get("season") != career.season or m.get("club") != cid:
        rng = career.rng("staff", career.season, cid)
        # a better club and a better-known coach attract better people
        level = (club["reputation"] - 62) / 9.0 + manager.state(career)["rep"] / 35.0
        roles = {}
        for role in ROLES:
            perks = sorted(PERKS[role])
            rng.shuffle(perks)
            stars = [level + d + rng.uniform(-0.6, 0.6) for d in (-1.2, 0.0, 1.0)]
            roles[role] = [_person(career, role, round(max(1, min(5, x))), rng, perk)
                           for x, perk in zip(stars, perks)]
        career.data["staff_market"] = {"season": career.season, "club": cid, "roles": roles}


def sync(career, club):
    """The club's training and medical levels from its people's stars."""
    who = club["people"]
    stars = lambda r: (who.get(r) or {}).get("stars", 0)
    club.setdefault("tracks", {})
    club["tracks"]["training"] = round((stars("attack") + stars("defence")) / 2.0)
    club["tracks"]["medical"] = stars("fitness")
    C.apply_tracks(club, career.T)


def hire(career, role, i):
    ensure(career)
    club = career.clubs[career.user_club]
    market = career.data["staff_market"]["roles"].get(role) or []
    if not 0 <= int(i) < len(market):
        return {"ok": False, "text": "Not available."}
    who = market[int(i)]
    price = cost(career, who)
    if club["finance"]["cash"] < price:
        return {"ok": False, "text": "Not enough funds."}
    career.ledger(career.user_club, -price, "staff")
    market.pop(int(i))
    club["people"][role] = who
    sync(career, club)
    career.news(f"{who['name']} joins your staff: {perk_text(role, who)}.", "staff", [career.user_club])
    return {"ok": True, "text": f"{who['name']} hired."}


def season_start(career):
    """Contracts of staff that ended last season."""
    cid = career.user_club
    if not cid:
        return
    ensure(career)
    club = career.clubs[cid]
    for role, who in list(club["people"].items()):
        if who and who["until"] < int(career.season):
            club["people"][role] = None
            career.news(f"{who['name']} leaves your staff.", "staff", [cid])
    sync(career, club)


def free_jobs(career):
    people = (career.clubs.get(career.user_club) or {}).get("people")
    return [r for r in ROLES if people is not None and not people.get(r)]


def view(career):
    ensure(career)
    club = career.clubs[career.user_club]
    cash = club["finance"]["cash"]
    row = lambda role, w: dict(w, perk_text=perk_text(role, w))
    return [{"role": role, "label": label,
             "who": row(role, club["people"][role]) if club["people"].get(role) else None,
             "candidates": [dict(row(role, w), cost=cost(career, w), affordable=cash >= cost(career, w))
                            for w in career.data["staff_market"]["roles"][role]]}
            for role, label in ROLES.items()]


# ── in the match ──────────────────────────────────────────────────────────

def _perks(t, player, stats, ctx):
    from .features import career_of
    career = career_of(t)
    if career is None or not career.user_club or ctx.team_id != career.user_club:
        return
    people = career.clubs[career.user_club].get("people") or {}
    fwd = group_of(ctx.position or player.position or "centre") in FORWARD_GROUPS
    for role in ("attack", "defence"):
        who = people.get(role)
        if not who:
            continue
        n, perk = PERKS[role][who["perk"]][1][who["stars"] - 1], who["perk"]
        keys = {"kicker": ("goal_kicking",), "speed": () if fwd else ("speed", "acceleration"),
                "passing": ("passing", "handling"), "tackling": ("tackling",),
                "scrum": ("scrummaging",) if fwd else (), "lineout": ("lineout",) if fwd else ()}[perk]
        for k in keys:
            stats[k] = stats[k] + n


register_stat_modifier("career_staff", _perks, priority=78)
