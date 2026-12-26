"""
app/matchday.py — how many players a match squad has: 22 or 23
================================================================
Law 3 (Team). The eighth replacement is recent: unions could allow it in
their domestic competitions from 28 July 2009 (France and England did at
once: the 2009-10 season), Test matches got it in November 2012, so the World
Cup 2011 and the first Rugby Championship were played with 22.

It came with a condition that still holds (Law 3.8, 2026): a squad of 23 has at
least six front-row players, to replace a loosehead, a hooker and a tighthead.
The 23rd himself can be anyone when the other 22 have them.

22 or 23 is the match's rule, the same for both teams: every team has a 23rd,
who stays home in a match of 22. A 23 short of front-row players is given one
(squad()), it never plays with 22.

The game plays 23 with rugby08patches.dll squad_23; Settings > Gameplay >
23rd Player turns it off, and every squad is a 22 again.
"""
from shared.user_prefs import user_prefs

CLASSIC, FULL = 22, 23
STARTERS = 15
FRONT_ROW_NEEDED = 6            # in a squad of 23
FRONT_ROW = {"prop", "loosehead_prop", "tighthead_prop", "hooker"}
# the first season with 23 (a club season has the year it ends in)
SINCE = {"club": 2010, "international": 2013}


def enabled() -> bool:
    return bool(user_prefs.squad_23)


def largest() -> int:
    """The most players a squad can have with the current settings."""
    return FULL if enabled() else CLASSIC


def in_era(season, team_type="club") -> bool:
    """True when matches of `season` had 23 players a side."""
    try:
        return int(season) >= SINCE.get(team_type, SINCE["club"])
    except (TypeError, ValueError):
        return True


def match_size(choice, sides) -> int:
    """The squad size of a match: `choice` True (23) / False (22), or None
    for what the seasons of `sides` [(season, team type)] played with (22 as
    soon as one of them did)."""
    if not enabled():
        return CLASSIC
    if choice is None:
        choice = all(in_era(season, kind) for season, kind in sides)
    return FULL if choice else CLASSIC


def tournament_size(t) -> int:
    """The squad size of tournament `t`'s matches (its rules' "law_squad_23")."""
    from app.tournament import rules
    return FULL if enabled() and rules.laws(t)["law_squad_23"] else CLASSIC


def front_row_count(ids, positions) -> int:
    """How many of `ids` play in the front row; positions(id) -> their positions."""
    return sum(1 for pid in ids if FRONT_ROW & set(positions(pid) or ()))


def lacks_front_row(ids, positions) -> bool:
    """True for a squad of 23 the law doesn't allow."""
    return len(ids) >= FULL and front_row_count(ids[:FULL], positions) < FRONT_ROW_NEEDED


def squad(ids, size, positions, pool=()) -> list:
    """The match squad of `size` from `ids` (shirt order). A 23 is completed
    from `pool` (best first): a missing 23rd is added, and while the front row
    is short its players come in for the last replacements who aren't."""
    ids = list(ids)[:size]
    if size < FULL:
        return ids
    spare = [pid for pid in pool if pid not in ids]
    while spare and front_row_count(ids, positions) < FRONT_ROW_NEEDED:
        hookers = sum(1 for pid in ids if "hooker" in (positions(pid) or ()))
        front = [pid for pid in spare if FRONT_ROW & set(positions(pid) or ())]
        if not front:
            break
        # a second hooker first, then props
        new = next((pid for pid in front if ("hooker" in positions(pid)) == (hookers < 2)), front[0])
        spare.remove(new)
        if len(ids) < size:
            ids.append(new)
            continue
        out = next((i for i in range(len(ids) - 1, STARTERS - 1, -1)
                    if not FRONT_ROW & set(positions(ids[i]) or ())), None)
        if out is None:
            break
        ids[out] = new
    return ids + spare[:size - len(ids)]


def player_positions(player) -> list:
    """The positions of a flat player record (one season's)."""
    player = player or {}
    return [player.get(k) for k in ("position1", "position2", "position3") if player.get(k)]
