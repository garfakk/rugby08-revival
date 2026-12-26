"""
tournament/selection.py — Picking a matchday squad and its roles.

A squad has 22 or 23 players (app/matchday.py).

AI teams get their own matchday squad (team_default) or the best available
(auto_select) before each match, by the tournament's "cpu_squads" option. A human team keeps its own
selection ("manual"); repair() swaps out anyone who has become unavailable
since, so a selection never sends an injured or banned player out.

register_selection_weight(name, fn(t, player, ctx) -> multiplier) lets a
feature bias the AI's picks without being worth a stat change (fatigue
rotation today; form or morale could use it later).
"""
import copy

from app import matchday

from .effects import MatchContext, effective_stats, is_available, unavailable_reason
from .strength import (SLOT_POSITIONS, group_of, position_fit, slot_rating)

ROLE_KEYS = ("captain", "viceCaptain", "longGK", "shortGK", "longPunt", "shortPunt", "kickoff")

# Fill the scarce specialists first so a versatile player isn't spent on an
# easy slot. 0-based slot indexes.
_START_ORDER = [1, 0, 2, 8, 9, 3, 4, 7, 5, 6, 14, 11, 12, 10, 13]
_BENCH_ORDER = [15, 16, 17, 20, 18, 19, 21, 22]
_UTILITY_POSITIONS = {21: ("fly_half", "centre", "fullback"),
                      22: ("fullback", "winger", "centre")}

_weights = {}


def register_selection_weight(name, fn):
    """`fn` answers 1.0 at most (auto_select skips who can't be the best)."""
    _weights[name] = fn


def _score(t, player, team_id, slot, pos, fixture, weighted=True, cache=None):
    ctx = MatchContext(fixture=fixture, team_id=team_id, position=pos, slot=slot + 1)
    # The rating part depends on the player and the position only (stat
    # modifiers never read the slot): auto_select asks it for every slot.
    key = (player.pid, pos)
    value = cache.get(key) if cache is not None else None
    if value is None:
        value = slot_rating(effective_stats(t, player, ctx), pos, player.positions)
        if cache is not None:
            cache[key] = value
    if weighted:
        for fn in _weights.values():
            value *= fn(t, player, ctx)
    return value


def auto_select(t, team_id, fixture=None) -> dict:
    """Best available squad for `team_id`, with roles. Never raises: a squad
    too thin to fill it from fit players dips into the unavailable ones (the
    game needs them), and says so in "problems"."""
    entry = t.teams[team_id]
    squad = [t.players[pid] for pid in entry.squad if pid in t.players]
    fit = [p for p in squad if is_available(t, p)]
    unfit = [p for p in squad if p not in fit]
    size = matchday.tournament_size(t)
    players = [None] * size
    positions = list(SLOT_POSITIONS[:size])
    problems = []
    used = set()
    ratings, fits = {}, {}

    def fit_at(p, pos):
        key = (p.pid, pos)
        if key not in fits:
            fits[key] = position_fit(p.positions, pos)
        return fits[key]

    def pick(slot, candidates_positions):
        best = None
        for pool, label in ((fit, None), (unfit, "unavailable")):
            for p in pool:
                if p.pid in used:
                    continue
                for pos in candidates_positions:
                    if best is not None and 99.0 * fit_at(p, pos) <= best[0]:
                        continue            # even rated 99 he wouldn't be
                    s = _score(t, p, team_id, slot, pos, fixture, cache=ratings)
                    if best is None or s > best[0]:
                        best = (s, p, pos)
            if best:
                if label:
                    problems.append(f"{best[1].name} picked despite being {label}")
                return best
        return None

    for slot in _START_ORDER + _BENCH_ORDER:
        if slot >= size:
            continue
        best = pick(slot, _UTILITY_POSITIONS.get(slot, (SLOT_POSITIONS[slot],)))
        if best is None:
            problems.append(f"no player left for slot {slot + 1}")
            continue
        _s, p, pos = best
        players[slot] = p.pid
        positions[slot] = pos
        used.add(p.pid)

    players = [pid for pid in players if pid]
    sel = with_front_row(t, team_id, {"players": players, "positions": positions[:len(players)],
                                      "set_plays": dict(entry.set_plays), "manual": False}, fixture)
    sel["roles"] = pick_roles(t, team_id, sel["players"])
    if problems:
        sel["problems"] = problems
    return sel


def _positions_of(t):
    return lambda pid: t.players[pid].positions if pid in t.players else ()


def with_front_row(t, team_id, sel, fixture=None) -> dict:
    """`sel` completed the way a match of 23 needs it: six front-row players,
    from the team's available ones. Itself when there is nothing to change."""
    pids, size = list(sel.get("players", [])), matchday.tournament_size(t)
    front = _positions_of(t)
    if size < matchday.FULL or (len(pids) >= size and not matchday.lacks_front_row(pids, front)):
        return sel

    def best(p):
        pos = next((q for q in p.positions if q in matchday.FRONT_ROW), p.position)
        return _score(t, p, team_id, matchday.CLASSIC, pos, fixture, weighted=False)
    spare = [t.players[pid] for pid in t.teams[team_id].squad if pid in t.players and pid not in pids]
    pool = sorted((p for p in spare if is_available(t, p)), key=best, reverse=True)
    if len(pids) + len(pool) < size:            # too thin: anybody, the game needs them
        pool += [p for p in spare if p not in pool]
    new = matchday.squad(pids, size, front, [p.pid for p in pool])
    positions = list(sel.get("positions") or SLOT_POSITIONS)[:len(new)]
    positions += SLOT_POSITIONS[len(positions):len(new)]
    for i, pid in enumerate(new):
        if i >= len(pids) or pids[i] != pid:
            positions[i] = next((q for q in t.players[pid].positions if q in matchday.FRONT_ROW),
                                positions[i])
    return dict(sel, players=new, positions=positions)


def resized(t, team_id, sel, fixture=None) -> dict:
    """`sel` with as many players as the tournament's matches have: a lineup
    of 22 gets the best 23rd left (a front-row player when it is short of them), one
    of 23 loses him in a tournament of 22. Itself when there is nothing to change."""
    pids = list(sel.get("players", []))
    size = matchday.tournament_size(t)
    if len(pids) > size:
        pids = pids[:size]
    elif size == matchday.FULL and len(pids) == matchday.CLASSIC:
        slot = matchday.CLASSIC
        spare = [t.players[q] for q in t.teams[team_id].squad
                 if q in t.players and q not in pids and is_available(t, t.players[q])
                 and not matchday.lacks_front_row(pids + [q], _positions_of(t))]
        if not spare:
            return with_front_row(t, team_id, sel, fixture)
        pids.append(max((_score(t, p, team_id, slot, pos, fixture, weighted=False), p.pid)
                        for p in spare for pos in _UTILITY_POSITIONS[slot])[1])
    if len(pids) == len(sel.get("players", [])):
        return sel
    positions = list(sel.get("positions") or SLOT_POSITIONS)[:len(pids)]
    return dict(sel, players=pids, positions=positions + SLOT_POSITIONS[len(positions):len(pids)])


def pick_roles(t, team_id, players, current=None) -> dict:
    """Keep the team's own captain/kickers when they start, otherwise give
    the job to the best starter for it."""
    entry = t.teams[team_id]
    starters = [pid for pid in players[:15] if pid in t.players]
    wanted = dict(entry.default_roles)
    wanted.update({k: v for k, v in (current or {}).items() if v})

    def eff(pid):
        return effective_stats(t, t.players[pid])

    def best(key_fn, exclude=()):
        pool = [pid for pid in starters if pid not in exclude]
        return max(pool, key=key_fn) if pool else ""

    def leadership(pid):
        s, base = eff(pid), t.players[pid].base
        return s["temperament"] + s["discipline"] + (25 if str(base.get("ss_command", "")).strip() else 0)

    roles = {}
    roles["captain"] = wanted.get("captain") if wanted.get("captain") in starters else best(leadership)
    vc = wanted.get("viceCaptain")
    roles["viceCaptain"] = vc if vc in starters and vc != roles["captain"] else best(leadership, (roles["captain"],))
    goal = best(lambda pid: eff(pid)["goal_kicking"])
    punt = best(lambda pid: eff(pid)["kicking"] + eff(pid)["kicking_power"] * 0.5)
    for key, fallback in (("longGK", goal), ("shortGK", goal), ("longPunt", punt),
                          ("shortPunt", punt)):
        roles[key] = wanted.get(key) if wanted.get(key) in starters else fallback
    fly_half = players[9] if len(players) > 9 else ""
    roles["kickoff"] = wanted.get("kickoff") if wanted.get("kickoff") in starters else (fly_half or punt)
    return roles


def validate(t, team_id, sel, availability=True) -> tuple:
    """(errors, warnings). Errors make the selection unplayable.
    `availability=False`: unavailable players are not reported (a default
    lineup, covered before each match)."""
    entry = t.teams[team_id]
    pids = sel.get("players", [])
    positions = sel.get("positions") or SLOT_POSITIONS
    errors, warnings = [], []
    if not matchday.CLASSIC <= len(pids) <= matchday.FULL:
        errors.append(f"{len(pids)} players selected, {matchday.tournament_size(t)} needed")
    if len(set(pids)) != len(pids):
        errors.append("a player is selected twice")
    for slot, pid in enumerate(pids):
        p = t.players.get(pid)
        if p is None or pid not in entry.squad:
            errors.append(f"slot {slot + 1}: not in the squad")
            continue
        reason = unavailable_reason(t, p) if availability else None
        if reason:
            errors.append(f"{p.name}: {reason}")
        pos = positions[slot] if slot < len(positions) else SLOT_POSITIONS[slot]
        if position_fit(p.positions, pos) < 0.9:
            warnings.append(f"{p.name} is out of position at {pos.replace('_', ' ')}")
    bench_groups = {group_of(positions[i]) for i in range(15, len(positions))
                    if i < len(pids) and pids[i] in t.players
                    and group_of(t.players[pids[i]].position) in ("prop", "hooker")}
    if not bench_groups:
        warnings.append("no front-row cover on the bench")
    if matchday.lacks_front_row(pids, _positions_of(t)):
        now = with_front_row(t, team_id, sel)["players"]
        if now != pids:
            errors.append(f"a squad of 23 needs {matchday.FRONT_ROW_NEEDED} front-row players: "
                          + ", ".join(t.player_name(pid) for pid in now if pid not in pids) + " will come in")
    return errors, warnings


def cover(t, team_id, sel, fixture=None) -> tuple:
    """(players, [(out_pid, in_pid)]): `sel`'s players with everyone no
    longer available replaced by the best available cover for the slot.
    `sel` itself is left alone."""
    entry = t.teams[team_id]
    pids = list(sel.get("players", []))
    positions = list(sel.get("positions") or SLOT_POSITIONS)
    changes = []
    used = set(pids)
    for slot, pid in enumerate(pids):
        p = t.players.get(pid)
        if p and is_available(t, p):
            continue
        pos = positions[slot] if slot < len(positions) else SLOT_POSITIONS[slot]
        cands = [t.players[q] for q in entry.squad
                 if q in t.players and q not in used and is_available(t, t.players[q])]
        if not cands:
            continue
        sub = max(cands, key=lambda c: _score(t, c, team_id, slot, pos, fixture, weighted=False))
        pids[slot] = sub.pid
        used.add(sub.pid)
        changes.append((pid, sub.pid))
    return pids, changes


def repair(t, team_id, fixture=None) -> list:
    """Replace selected players who are no longer available with the best
    available cover for their slot. Returns [(out_pid, in_pid)]."""
    sel = t.teams[team_id].selection
    pids, changes = cover(t, team_id, sel, fixture)
    if changes:
        sel["players"] = pids
        sel["roles"] = pick_roles(t, team_id, pids, sel.get("roles"))
    return changes


def team_default(t, team_id, fixture=None) -> dict:
    """The team's own matchday squad: the first 22 or 23, in the data's
    slot order, with its own roles; anyone unavailable is covered by the best
    available player for the slot. A squad short of 22: auto_select."""
    entry = t.teams[team_id]
    pids = [pid for pid in entry.squad if pid in t.players][:matchday.tournament_size(t)]
    if len(pids) < matchday.CLASSIC:
        return auto_select(t, team_id, fixture)
    sel = {"players": pids, "positions": SLOT_POSITIONS[:len(pids)], "set_plays": dict(entry.set_plays),
           "manual": False}
    sel["players"] = cover(t, team_id, sel, fixture)[0]
    sel = with_front_row(t, team_id, sel, fixture)
    sel["roles"] = pick_roles(t, team_id, sel["players"])
    return sel


def ai_select(t, team_id, fixture=None) -> dict:
    """A team the user doesn't manage: its own squad ("default") or the best
    available ("best", also a tournament saved before the option)."""
    if t.options.get("cpu_squads", "best") == "default":
        return team_default(t, team_id, fixture)
    return auto_select(t, team_id, fixture)


def prepare(t, team_id, fixture=None) -> list:
    """Make the team's selection ready for `fixture`: AI teams re-pick,
    human teams start again from their default lineup (tournament/lineups.py),
    covered for anyone unavailable — or are auto-picked when they asked for
    it or never chose. Returns the cover changes for a human team."""
    from . import lineups
    entry = t.teams[team_id]
    if entry.human and not lineups.is_auto(entry):
        entry.selection = dict(copy.deepcopy(lineups.default(entry)), manual=True)
        entry.selection.setdefault("set_plays", dict(entry.set_plays))
        entry.selection = resized(t, team_id, entry.selection, fixture)
        changes = repair(t, team_id, fixture)
        before = entry.selection.get("players", [])
        entry.selection = with_front_row(t, team_id, entry.selection, fixture)
        return changes + [(a, b) for a, b in zip(before, entry.selection["players"]) if a != b]
    entry.selection = auto_select(t, team_id, fixture) if entry.human else ai_select(t, team_id, fixture)
    return []
