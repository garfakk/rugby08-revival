"""
career/board.py — the board: goals at the start of a season, job security
(confidence) through it, the review at its end. A World League board looks
at the club's division, its promotion places and the cup.
"""
MARGIN = {"relaxed": 3, "standard": 2, "hardcore": 1}


def _squad_strength(career, club):
    from . import players as P
    best = sorted((P.best_overall(career.players[q]) for q in club["squad"] if q in career.players), reverse=True)
    return sum(best[:23]) / max(1, len(best[:23]))


def expected_place(career, cid):
    """Where the club should finish among the clubs it plays the season
    against: its rank by reputation and by squad strength (best 23), averaged."""
    clubs = [career.clubs[c] for c in career.peers(cid)]
    if cid not in {c["id"] for c in clubs}:
        return 0
    by_rep = [c["id"] for c in sorted(clubs, key=lambda c: -c["reputation"])]
    by_squad = [c["id"] for c in sorted(clubs, key=lambda c: -_squad_strength(career, c))]
    return max(1, round((by_rep.index(cid) + by_squad.index(cid)) / 2) + 1)


def place_target(career, cid):
    preset = career.data["setup"].get("preset", "standard")
    return min(len(career.peers(cid)), expected_place(career, cid) + MARGIN.get(preset, 2))


def objectives(career, cid):
    """The season's goals: a place (a World League club's: promotion, or
    staying up; a cup run in the top two divisions) and, on Hard or for a
    club in debt, its funds."""
    preset = career.data["setup"].get("preset", "standard")
    cash = career.clubs[cid]["finance"]["cash"]
    target = place_target(career, cid)
    if career.mode == "world_league":
        from . import worldleague
        out = worldleague.objectives(career, cid, target)
    else:
        out = [{"kind": "place", "target": target,
                "text": "Win the league" if target == 1 else f"Finish in the top {target}"}]
    if preset == "hardcore":
        out.append({"kind": "cash", "target": round(max(0, cash) * 0.9), "text": "Keep 90% of the funds"})
    elif cash < 0:
        out.append({"kind": "cash", "target": 0, "text": "End the season out of debt"})
    return out


def season_start(career):
    for cid, club in career.clubs.items():
        if club["kind"] == "club":
            old = club.get("board") or {}
            club["board"] = {"confidence": old.get("confidence", 60), "streak": old.get("streak", 0),
                             "objectives": objectives(career, cid)}


def add_confidence(club, delta):
    b = club["board"]
    b["confidence"] = round(max(0, min(100, b["confidence"] + delta)), 1)


def match_result(career, cid, won, drew, expected_win):
    """Job security after a match: more for a surprise, and more with each
    match of a run."""
    club = career.clubs.get(cid)
    if not club or "board" not in club:
        return
    T, b = career.T, club["board"]
    if drew:
        b["streak"] = 0
        return
    run = b.get("streak", 0)
    b["streak"] = max(0, run) + 1 if won else min(0, run) - 1
    grow = T["board_streak"][min(abs(b["streak"]), len(T["board_streak"])) - 1]
    surprise = 0.6 if won == bool(expected_win) else 1.4
    add_confidence(club, (T["board_win"] if won else T["board_loss"]) * surprise * grow)
    if cid == career.user_club and not won and career.sackable and b["confidence"] < T["board_sack"]:
        from . import jobs
        jobs.sack(career)


def security_word(value):
    """Job security in a word."""
    v = float(value or 0)
    return "Secure" if v >= 70 else "Stable" if v >= 45 else "Under pressure" if v >= 25 else "At risk"


def _met(career, cid, o, place):
    if o["kind"] == "place":
        return place <= o["target"]
    if o["kind"] == "cup":
        from . import worldleague
        return worldleague.cup_reach(career, cid) <= o["target"]
    return career.clubs[cid]["finance"]["cash"] >= o["target"]


def season_review(career, cid, place):
    club = career.clubs[cid]
    b = club.get("board")
    if not b:
        return None
    preset = career.data["setup"].get("preset", "standard")
    for o in b["objectives"]:
        o["met"] = _met(career, cid, o, place)
        add_confidence(club, 10 if o["met"] else -12)
    met = [o["met"] for o in b["objectives"]]
    verdict = "delighted" if all(met) else "satisfied" if any(met) else "disappointed"
    sacked = bool(career.data.get("sacked")) or (career.sackable and b["confidence"] < career.T["board_sack"])
    if preset == "relaxed" and club["finance"]["cash"] < 0:
        career.ledger(cid, -club["finance"]["cash"] + 200, "owner top-up")
    return {"verdict": verdict, "objectives": b["objectives"], "confidence": b["confidence"], "sacked": sacked}
