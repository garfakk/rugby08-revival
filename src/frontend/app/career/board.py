"""
career/board.py — the board: budgets and objectives at the start of a
season, confidence through it, the review at its end.
"""
from . import club as C


MARGIN = {"relaxed": 3, "standard": 2, "hardcore": 1}


def _squad_strength(career, club):
    from . import players as P
    best = sorted((P.best_overall(career.players[q]) for q in club["squad"] if q in career.players), reverse=True)
    return sum(best[:23]) / max(1, len(best[:23]))


def expected_place(career, cid):
    """Where the club should finish: its rank by reputation and by squad
    strength (best 23), averaged."""
    clubs = [c for c in career.clubs.values() if c["kind"] == "club"]
    if cid not in {c["id"] for c in clubs}:
        return 0
    by_rep = [c["id"] for c in sorted(clubs, key=lambda c: -c["reputation"])]
    by_squad = [c["id"] for c in sorted(clubs, key=lambda c: -_squad_strength(career, c))]
    return max(1, round((by_rep.index(cid) + by_squad.index(cid)) / 2) + 1)


def place_target(career, cid):
    preset = career.data["setup"].get("preset", "standard")
    n = sum(1 for c in career.clubs.values() if c["kind"] == "club")
    return min(n, expected_place(career, cid) + MARGIN.get(preset, 2))


def season_start(career):
    preset = career.data["setup"].get("preset", "standard")
    for cid, club in career.clubs.items():
        if club["kind"] != "club":
            continue
        target = place_target(career, cid)
        cash = club["finance"]["cash"]
        wages = max(C.payroll(career, cid), club["cap"] * 0.9)
        club["board"] = {
            "confidence": club.get("board", {}).get("confidence", 60),
            "objectives": [
                {"kind": "place", "target": target,
                 "text": "Win the league" if target == 1 else f"Finish in the top {target}"},
                {"kind": "cash", "target": 0 if preset != "hardcore" else round(cash * 0.9),
                 "text": "Don't end the season in the red" if preset != "hardcore" else "Keep 90% of the cash"},
                {"kind": "youth", "target": 2, "text": "Give 2 academy players 5+ appearances"},
            ],
            "budget": {"wages": round(wages), "transfers": round(max(0, cash) * 0.3),
                       "infrastructure": round(max(0, cash) * 0.2)},
            "spent": {"transfers": 0, "infrastructure": 0},
            "warnings": 0,
        }


def match_result(career, cid, won, drew, expected_win):
    club = career.clubs.get(cid)
    if not club or "board" not in club:
        return
    T = career.T
    b = club["board"]
    if won:
        b["confidence"] += T["board_win"] * (0.6 if expected_win else 1.4)
    elif not drew:
        b["confidence"] += T["board_loss"] * (1.4 if expected_win else 0.6)
    b["confidence"] = round(max(0, min(100, b["confidence"])), 1)


def spend(career, cid, kind, amount):
    """Record spending against a budget; warns once over it (+ tolerance)."""
    club = career.clubs[cid]
    b = club.get("board")
    if not b:
        return
    b["spent"][kind] = b["spent"].get(kind, 0) + amount
    limit = b["budget"].get(kind, 0) * (1 + career.T["board_overspend_tolerance"])
    if b["spent"][kind] > limit and cid == career.user_club:
        b["warnings"] += 1
        b["confidence"] = max(0, b["confidence"] - 6)
        career.news(f"The board is unhappy: {kind} budget exceeded "
                    f"({round(b['spent'][kind])}k of {b['budget'][kind]}k).", "board", [cid])


def season_review(career, cid, place, academy_apps):
    club = career.clubs[cid]
    b = club.get("board")
    if not b:
        return None
    preset = career.data["setup"].get("preset", "standard")
    met = []
    for o in b["objectives"]:
        if o["kind"] == "place":
            ok = place <= o["target"]
        elif o["kind"] == "cash":
            ok = club["finance"]["cash"] >= o["target"]
        else:
            ok = academy_apps >= o["target"]
        o["met"] = ok
        met.append(ok)
        b["confidence"] += 8 if ok else -10
    b["confidence"] = round(max(0, min(100, b["confidence"])), 1)
    verdict = "delighted" if all(met) else "satisfied" if sum(met) >= 2 else "disappointed"
    sacked = preset == "hardcore" and b["confidence"] < career.T["board_sack"]
    if preset == "relaxed" and club["finance"]["cash"] < 0:
        career.ledger(cid, -club["finance"]["cash"] + 200, "owner top-up")
    return {"verdict": verdict, "objectives": b["objectives"], "confidence": b["confidence"], "sacked": sacked}
