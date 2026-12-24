"""
career/scoreline.py — a typed score (27-20) turned into plausible events
(tries, conversions, penalties, drops, a card, an injury) that the copied
manual.py turns into a MatchResult. The user can edit the events before
they are recorded.
"""
from app.tournament import injuries
from app.tournament.effects import effective_stats
from app.tournament.strength import group_of

TRY_WEIGHT = {"back_three": 3.0, "centre": 2.2, "back_row": 1.4, "hooker": 1.0, "scrum_half": 1.2,
              "fly_half": 1.0, "lock": 0.6, "prop": 0.5}


def decompositions(points):
    """(tries, conversions, penalties, drops) giving `points`."""
    out = []
    for tr in range(points // 5 + 1):
        for co in range(tr + 1):
            rest = points - 5 * tr - 2 * co
            if rest < 0 or rest % 3:
                continue
            threes = rest // 3
            for dr in range(min(2, threes) + 1):
                out.append((tr, co, threes - dr, dr))
    return out


def _plausibility(d):
    tr, co, pe, dr = d
    score = 1.0
    if tr:
        score *= 1.0 - abs(co / tr - 0.72) * 0.9
    score *= 1.0 / (1 + max(0, pe - 4) * 0.6)
    score *= 0.25 ** dr
    score *= 1.0 / (1 + abs(tr - pe * 0.8) * 0.15)
    return max(0.01, score)


def pick(points, rng):
    options = decompositions(int(points))
    if not options:
        return (0, 0, 0, 0)
    weights = [_plausibility(d) for d in options]
    return rng.choices(options, weights)[0]


def _kicker(t, team_id):
    sel = t.teams[team_id].selection
    roles = sel.get("roles") or {}
    pid = roles.get("longGK") or roles.get("shortGK")
    xv = sel.get("players", [])[:15]
    if pid in xv:
        return pid
    return max(xv, key=lambda q: effective_stats(t, t.players[q])["goal_kicking"]) if xv else None


def side_events(t, team_id, points, rng):
    tr, co, pe, dr = pick(points, rng)
    sel = t.teams[team_id].selection
    pids = sel.get("players", [])
    positions = sel.get("positions") or []
    xv = pids[:15]
    weights = []
    for i, pid in enumerate(xv):
        pos = positions[i] if i < len(positions) else t.players[pid].position
        att = effective_stats(t, t.players[pid])["attack"]
        weights.append(TRY_WEIGHT.get(group_of(pos), 1.0) * (att / 80.0))
    kicker = _kicker(t, team_id)
    events = []
    minutes = sorted(rng.sample(range(2, 80), min(70, tr + co + pe + dr + 3)))
    mi = iter(minutes)
    for _ in range(tr):
        events.append({"kind": "try", "pid": rng.choices(xv, weights)[0], "minute": next(mi)})
    for _ in range(co):
        events.append({"kind": "conversion", "pid": kicker, "minute": next(mi)})
    for _ in range(pe):
        events.append({"kind": "penalty", "pid": kicker, "minute": next(mi)})
    for _ in range(dr):
        fh = next((pid for i, pid in enumerate(xv) if (positions[i] if i < len(positions) else "") == "fly_half"), kicker)
        events.append({"kind": "drop", "pid": fh, "minute": next(mi)})
    if rng.random() < 0.45:
        events.append({"kind": "yellow", "pid": rng.choice(xv), "minute": rng.randint(5, 78)})
    if rng.random() < 0.35:
        kind, n = injuries.roll_injury(rng, float(t.options.get("injury_duration", 1.0)))
        if n > 0:
            events.append({"kind": "injury", "pid": rng.choice(xv), "minute": rng.randint(5, 78),
                           "type": kind, "matches": n})
    return sorted(events, key=lambda e: e["minute"])


def draft(t, fixture, home_points, away_points, rng):
    return {"home": side_events(t, fixture.home, home_points, rng),
            "away": side_events(t, fixture.away, away_points, rng)}


def points_of(events):
    pts = {"try": 5, "conversion": 2, "penalty": 3, "drop": 3}
    return sum(pts.get(e.get("kind"), 0) for e in events)
