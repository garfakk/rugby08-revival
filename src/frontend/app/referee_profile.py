"""
app/referee_profile.py — what a referee is like, for the player
================================================================
A referee's ref_* rules (app/referees.py) told as a handful of levels; and who gets the close calls of a match: a home crowd
weighs on some referees ("home_lean", 0 to 4), and what happened with a team
earlier in a tournament is not forgotten (app/tournament/officials.py). Both
come down to one number, `favour`, written as ref_bias_home / ref_bias_away:
how often a team's fouls are whistled.
"""
from shared.user_prefs import user_prefs

LEVELS = 5
MAX_LEAN = 4
_STOCK = {"ref_high_tackle": 90}
_RUCK = ("ref_ruck_hands", "ref_ruck_bury", "ref_ruck_other")
_SET_PIECE = ("ref_maul_collapse", "ref_scrum_wheel")
_FOULS = ("ref_knock_on", "ref_forward_pass", "ref_offside_foul", "ref_high_tackle") + _RUCK + _SET_PIECE

LEAN_STEP = 4        # % of the home side's fouls let go per step of home_lean, in a full ground
TERMS_STEP = 4       # and per step between the two teams' terms
MAX_FAVOUR = 24


def active() -> bool:
    """Whether a chosen referee whistles his own way (else all the same)."""
    return bool(user_prefs.referee_strictness)


def _number(rules, key, default):
    try:
        return float(rules.get(key, default))
    except (TypeError, ValueError):
        return float(default)


def _chance(rules, keys):
    strict = _number(rules, "ref_strictness", 100)
    return sum(min(100.0, _number(rules, k, _STOCK.get(k, strict))) for k in keys) / len(keys)


def _level(value, steps):
    return 1 + sum(value >= s for s in steps)


def levels(rules) -> dict:
    """{"strict", "ruck", "offside", "tackle", "advantage"}: 1 to LEVELS each
    (advantage: 5 = the longest)."""
    rules = rules or {}
    line = _number(rules, "ref_offside", 0) + _number(rules, "ref_offside_ruck", 0)
    return {
        "strict": _level(_chance(rules, _FOULS), (86, 93, 96.5, 98.8)),
        "ruck": _level(_chance(rules, _RUCK) + 2.5 * (6 - _number(rules, "ref_ruck_time", 6)), (84, 93, 97, 101)),
        "offside": _level(_chance(rules, ("ref_offside_foul",)) - 20 * line, (84, 95, 100, 103.5)),
        "tackle": _level(_chance(rules, ("ref_high_tackle",)), (88, 93, 95.5, 99)),
        "advantage": _level(_number(rules, "ref_advantage", 25), (17, 22, 26, 29)),
    }


def is_real(record) -> bool:
    """A real person: always fair, nothing said of a bias or a grudge."""
    return bool((record or {}).get("real"))


def lean(record) -> int:
    if is_real(record):
        return 0
    try:
        return max(0, min(MAX_LEAN, int((record or {}).get("home_lean") or 0)))
    except (TypeError, ValueError):
        return 0


def bars(record) -> list:
    """[(label, level)] of a referee's record."""
    lv = levels((record or {}).get("rules"))
    out = [("Strictness", lv["strict"]), ("Ruck", lv["ruck"]), ("Offside", lv["offside"]),
           ("High tackles", lv["tackle"]), ("Advantage", lv["advantage"])]
    return out if is_real(record) else out + [("Home bias", 1 + lean(record))]


# ── who gets the close calls ─────────────────────────────────────────────

def favour(record, crowd=1.0, neutral=False, terms=(0, 0)) -> int:
    """-MAX_FAVOUR (all to the away side) to MAX_FAVOUR (all to the home
    side): the crowd (0..1 of the ground) unless the venue is neutral, and
    each team's (home, away) terms with the referee."""
    if not record or is_real(record):
        return 0
    home = 0 if neutral else LEAN_STEP * lean(record) * max(0.0, min(1.0, crowd))
    total = round(home + TERMS_STEP * (terms[0] - terms[1]))
    return max(-MAX_FAVOUR, min(MAX_FAVOUR, total))


def bias_rules(value) -> dict:
    """`favour` as rules: the favoured side gets away with that many % of its
    fouls, the other one's are whistled a little more."""
    if not value:
        return {}
    good, bad = 100 - abs(value), 100 + abs(value) // 3
    home, away = (good, bad) if value > 0 else (bad, good)
    return {"ref_bias_home": home, "ref_bias_away": away}
