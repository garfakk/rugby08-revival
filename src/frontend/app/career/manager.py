"""
career/manager.py — you: your reputation as a coach (it decides which clubs
want you and which staff will come), your record, your rival club and the
players who made your career. All of it follows you from club to club.
"""
from .board import add_confidence

# the derbies people know (by the clubs' names); any other club: its
# neighbour in the reputations
DERBIES = [("Toulouse", "Castres"), ("Bayonne", "Biarritz"), ("Paris", "Racing 92"), ("Stade Français", "Racing 92"),
           ("La Rochelle", "Bordeaux"), ("Perpignan", "Montpellier"), ("Toulon", "Clermont"), ("Pau", "Bayonne"),
           ("Brive", "Clermont"), ("Lyon", "Clermont"), ("Leicester", "Northampton"), ("Bath", "Gloucester"),
           ("Bristol", "Bath"), ("Harlequins", "Saracens"), ("Exeter", "Bristol"), ("Leinster", "Munster"),
           ("Ulster", "Connacht"), ("Cardiff", "Ospreys"), ("Scarlets", "Ospreys"), ("Glasgow", "Edinburgh"),
           ("Benetton", "Zebre"), ("Bulls", "Stormers"), ("Sharks", "Lions"), ("Crusaders", "Blues"),
           ("Hurricanes", "Chiefs"), ("Brumbies", "Waratahs"), ("Reds", "Waratahs")]
WORDS = ((85, "Legend"), (65, "Renowned"), (45, "Respected"), (25, "Promising"), (0, "Unknown"))


def state(career):
    m = career.data.setdefault("manager", {})
    for k, v in (("rep", 30.0), ("w", 0), ("d", 0), ("l", 0), ("titles", 0), ("goals", 0), ("season", [0, 0, 0])):
        m.setdefault(k, v)
    return m


def word(rep):
    return next(w for lo, w in WORDS if rep >= lo)


def stars(rep):
    """1 to 5."""
    return max(1, min(5, int(rep // 20) + 1))


def add_reputation(career, delta):
    m = state(career)
    m["rep"] = round(max(0.0, min(100.0, m["rep"] + delta)), 1)


# ── the rival ─────────────────────────────────────────────────────────────

def _find_rival(career, cid):
    peers = [c for c in career.peers(cid) if c != cid]
    if not peers:
        return None
    clubs = career.clubs
    mine = clubs[cid]["name"].lower()
    for a, b in DERBIES + [(b, a) for a, b in DERBIES]:
        if a.lower() in mine:
            hit = next((c for c in peers if b.lower() in clubs[c]["name"].lower()), None)
            if hit:
                return hit
    return min(peers, key=lambda c: (clubs[c].get("country") != clubs[cid].get("country"),
                                     abs(clubs[c]["reputation"] - clubs[cid]["reputation"]), c))


def rival(career):
    """Your club's rival: {"club", "w", "d", "l"}, or None (no club). Another
    one when it leaves your division or you change club."""
    me = career.user_club
    if not me:
        return None
    r = career.data.get("rival") or {}
    if r.get("of") != me or r.get("club") not in career.peers(me):
        found = _find_rival(career, me)
        if not found:
            return None
        past = career.data.setdefault("rivals", {}).get(f"{me}:{found}") or {"w": 0, "d": 0, "l": 0}
        r = career.data["rival"] = dict(past, of=me, club=found)
    return r


def is_rival_match(career, f):
    r = rival(career)
    return bool(r) and f.involves(career.user_club) and f.involves(r["club"])


# ── after a match of your club ────────────────────────────────────────────

def match_played(career, f, favourite):
    """Your record, your reputation, the rivalry and the players' career
    lines. `favourite`: your club was expected to win."""
    me = career.user_club
    m = state(career)
    res = f.result
    winner = res.winner_id()
    k = 0 if winner == me else 1 if winner is None else 2
    m["wdl"[k]] += 1
    m["season"][k] += 1
    add_reputation(career, (0.3 if favourite else 0.8) if k == 0 else 0 if k == 1 else (-0.6 if favourite else -0.2))
    if is_rival_match(career, f):
        r = career.data["rival"]
        r["wdl"[k]] += 1
        career.data["rivals"][f"{me}:{r['club']}"] = {x: r[x] for x in "wdl"}
        club, swing = career.clubs[me], (4, 0, -4)[k]
        add_confidence(club, swing)
        club["popularity"] = round(max(5, min(100, club["popularity"] + swing / 2)), 2)
        if k != 1:
            name = career.clubs[r["club"]]["name"]
            career.news(f"Derby won against {name}: the town is yours." if k == 0
                        else f"Derby lost against {name}: the fans are hurt.", "board", [me])
    legends = career.data.setdefault("legends", {})
    for line in res.side(me).players:
        if line.minutes <= 0 or line.pid not in career.players:
            continue
        row = legends.setdefault(line.pid, {"name": career.players[line.pid].name, "club": career.clubs[me]["name"],
                                            "apps": 0, "tries": 0, "points": 0, "motm": 0})
        row["apps"] += 1
        row["tries"] += line.tries
        row["points"] += line.points
        row["motm"] += line.pid == res.extra.get("motm")


# ── a season ──────────────────────────────────────────────────────────────

def season_ended(career, summary):
    """The season in your history: {season, club, competition, place, wdl,
    won}; what it did to your reputation."""
    m = state(career)
    won = list(summary.get("won") or [])
    place = summary.get("user_place")
    goals = (summary.get("board") or {}).get("objectives") or []
    for o in goals:
        add_reputation(career, 3 if o.get("met") else -2)
    add_reputation(career, 8 * len(won) + {"up": 6, "down": -6}.get(summary.get("moved"), 0))
    m["titles"] += len(won)
    who = career.clubs.get(career.user_club or career.user_nation) or {}
    career.data.setdefault("seasons", []).append(
        {"season": summary["season"], "club": who.get("name", ""),
         "competition": summary.get("division") or summary.get("league") or "", "place": place,
         "wdl": list(m["season"]), "won": won})
    m["season"] = [0, 0, 0]


def hall(career, n=12):
    """Your career on a page: totals, a row a season, the players who played
    most for you."""
    m = state(career)
    r = rival(career)
    rows = sorted((career.data.get("legends") or {}).values(), key=lambda x: (-x["apps"], -x["tries"], x["name"]))
    return {"reputation": m["rep"], "word": word(m["rep"]), "stars": stars(m["rep"]),
            "w": m["w"], "d": m["d"], "l": m["l"], "titles": m["titles"], "goals": m["goals"],
            "rival": dict(r, name=career.clubs[r["club"]]["name"]) if r else None,
            "seasons": list(reversed(career.data.get("seasons") or [])), "legends": rows[:n]}
