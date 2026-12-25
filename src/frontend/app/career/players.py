"""
career/players.py — a player's life: age, overall, value and wage, contract,
potential, progression and decline, retirement, youth intake, positions.

Ratings live in PlayerState.base (the record the engine reads); the career
component (career.cc(pid)) holds the rest:
  born, potential, form, morale, role, contract {club, wage, until},
  fam {position: 0..100}, season {apps, minutes...}, look {...}
"""
import math
from contextlib import contextmanager
from datetime import date

from app.game_data import POSITIONS
from app.ratings import GROUPS
from app.tournament.effects import RATINGS, base_ratings, to_int
from app.tournament.model import PlayerState
from app.tournament.strength import FORWARD_GROUPS, GROUP, group_of, slot_rating

# the 24 editor ratings in their groups, plus the two the editor leaves out
GROUPS = [(g, list(keys) + {"Attack": ["crashball"], "Defence": ["gap_defense"]}.get(g, [])) for g, keys in GROUPS]
GROUP_OF_KEY = {k: g for g, keys in GROUPS for k in keys}
ROLES = ("star", "first", "rotation", "prospect")
ROLE_STARTS = {"star": 0.85, "first": 0.6, "rotation": 0.3, "prospect": 0.1}

# who can learn what (the engine's _GROUP_FIT pairs + same group)
LEARNABLE = {
    "prop": {"prop", "hooker", "lock"}, "hooker": {"hooker", "prop"},
    "lock": {"lock", "back_row", "prop"}, "back_row": {"back_row", "lock"},
    "scrum_half": {"scrum_half", "fly_half"}, "fly_half": {"fly_half", "scrum_half", "centre", "back_three"},
    "centre": {"centre", "fly_half", "back_three"}, "back_three": {"back_three", "centre", "fly_half"},
}
# ratings that make a position (for "how suited is he")
KEY_RATINGS = {
    "prop": ("scrummaging", "strength"), "hooker": ("hooking", "lineout", "scrummaging"),
    "lock": ("lineout", "strength"), "back_row": ("tackling", "rucking"),
    "scrum_half": ("passing", "agility"), "fly_half": ("kicking", "passing", "creativity"),
    "centre": ("attack", "tackling", "crashball"), "back_three": ("speed", "acceleration"),
}


# ── basics ────────────────────────────────────────────────────────────────

def born_year(record):
    b = str(record.get("birthdate") or "")
    try:
        return int(b[:4])
    except ValueError:
        return None


def age(cc, today: date) -> int:
    return today.year - int(cc.get("born", today.year - 26))


def position(p) -> str:
    return p.base.get("position1") or "centre"


def overall(p, pos=None) -> float:
    return slot_rating(base_ratings(p), pos or position(p))


_KNOWN = None           # {player: best_overall} inside a remembering() block


def best_overall(p) -> float:
    if _KNOWN is not None and id(p) in _KNOWN:
        return _KNOWN[id(p)]
    value = max([overall(p, pos) for pos in p.positions] or [overall(p)])
    if _KNOWN is not None:
        _KNOWN[id(p)] = value
    return value


@contextmanager
def remembering():
    """Overalls are worked out once in the block: for reading many players,
    never around something that changes ratings."""
    global _KNOWN
    before = _KNOWN
    _KNOWN = {} if before is None else before
    try:
        yield
    finally:
        _KNOWN = before


def suitability(p, pos) -> float:
    """0..1: how suited his ratings are to `pos`."""
    keys = KEY_RATINGS.get(group_of(pos), ())
    r = base_ratings(p)
    return sum(r[k] for k in keys) / (99.0 * len(keys)) if keys else 0.5


# ── money ─────────────────────────────────────────────────────────────────

def raw_wage(T, p, today) -> float:
    c = p.components.get("career", {})
    a = age(c, today)
    ovr = best_overall(p)
    w = T["wage_base"] * math.exp((ovr - 80) / T["wage_scale"])
    w *= 0.5 if a <= 20 else 0.75 if a <= 23 else 1.0 if a <= 29 else 0.9 if a <= 32 else 0.7
    w *= T["position_wage"].get(position(p), 1.0)
    return w


def wage(career, p, club_id=None) -> float:
    club = career.clubs.get(club_id or p.team_id) or {}
    factor = club.get("wage_factor", 1.0)
    return max(career.T["wage_min"], round(raw_wage(career.T, p, career.today) * factor))


def asking_wage(career, p, club_id) -> float:
    """What he asks to sign for `club_id`: his value, more from a club
    smaller than his current one, more with low morale toward his club."""
    c = career.cc(p.pid)
    w = wage(career, p, club_id)
    cur = career.clubs.get(p.team_id) or {}
    new = career.clubs.get(club_id) or {}
    rep_gap = (cur.get("reputation", 75) - new.get("reputation", 75)) / 10.0
    w *= 1.0 + max(-0.1, rep_gap * 0.15)
    if club_id == p.team_id and c.get("morale", 60) < 40:
        w *= 1.15
    return round(w)


def years_left(career, p) -> int:
    c = career.cc(p.pid)
    until = int(c.get("contract", {}).get("until", int(career.season)))
    return max(0, until - int(career.season))


def release_fee(career, p) -> float:
    """What his club wants to let him go: 0 for a free agent."""
    c = career.cc(p.pid)
    if not c.get("contract", {}).get("club"):
        return 0.0
    T = career.T
    a = age(c, career.today)
    yl = years_left(career, p) + 1          # this season counts
    f = T["fee_factor"]
    factor = f["u25"] if a < 25 else f["25_29"] if a <= 29 else f["30_32"] if a <= 32 else f["33"]
    # he is worth what he'd earn today: an old, low contract makes no bargain
    worth = c["contract"].get("wage", 0)
    if p.team_id in career.clubs:
        worth = max(worth, wage(career, p, p.team_id))
    fee = worth * yl * factor
    if yl <= 1:
        fee *= T["fee_last_year"]
    if c.get("listed"):
        fee *= 0.75
    return round(fee)


# ── creation ──────────────────────────────────────────────────────────────

def init_player(career, p: PlayerState, club_id, rng):
    c = p.components.setdefault("career", {})
    today = career.today
    by = born_year(p.base)
    if by is None:
        first = int(min((career.ds.players.get(str(p.base.get("_source_pid", p.pid)), {}).get("stats") or {"2018": 0}).keys()))
        by = first - 21
    c["born"] = by
    a = age(c, today)
    ovr = best_overall(p)
    young = max(0, 27 - a) / 7.0
    c["potential"] = round(min(97, ovr + rng.uniform(0, 3) + young * rng.uniform(1, 8)))
    c["form"] = 50
    c["morale"] = 60 + rng.randint(-5, 10)
    c["fam"] = {}
    for i, pos in enumerate(p.positions or [position(p)]):
        c["fam"][pos] = (100, 85, 75)[min(i, 2)]
    c["season"] = new_season_line()
    c["look"] = {"socks": p.base.get("socks", "down"), "straps": []}
    c["history"] = []
    if club_id:
        years = rng.choices((0, 1, 2, 3), (15, 30, 30, 25))[0]
        c["contract"] = {"club": club_id, "wage": 0, "until": int(career.season) + years}
    else:
        c["contract"] = {}
    return c


def new_season_line():
    return {"apps": 0, "starts": 0, "minutes": 0, "tries": 0, "tackles": 0, "kicks": 0, "kicks_made": 0,
            "motm": 0, "yellow": 0, "red": 0, "injured_matches": 0, "team_matches": 0,
            "selected_for": {}, "dropped": 0}


def assign_roles(career, club_id):
    """Squad roles (playing-time expectations) by overall rank in the squad."""
    squad = [career.players[pid] for pid in career.clubs[club_id]["squad"] if pid in career.players]
    ranked = sorted(squad, key=best_overall, reverse=True)
    for i, p in enumerate(ranked):
        c = career.cc(p.pid)
        if c.get("role") and c.get("role_promised"):
            continue
        a = age(c, career.today)
        c["role"] = "star" if i < 4 else "first" if i < 18 else ("prospect" if a <= 22 else "rotation")


# ── progression (season end) ──────────────────────────────────────────────

def _curve(a, kind):
    if kind == "Physical":
        table = ((21, 1.5), (24, 0.8), (28, 0.0), (30, -0.6), (32, -1.2), (99, -2.0))
    elif kind == "Mental":
        table = ((21, 1.5), (26, 1.0), (31, 0.4), (99, 0.0))
    else:
        table = ((21, 2.2), (24, 1.4), (27, 0.6), (31, 0.0), (33, -0.5), (99, -1.2))
    for top, v in table:
        if a <= top:
            return v
    return 0.0


def coach_for(group_name, pos):
    fwd = group_of(pos) in FORWARD_GROUPS
    if group_name == "Physical":
        return "fitness"
    if group_name == "Mental":
        return "head_coach"
    if group_name in ("Set piece",):
        return "forwards"
    if group_name in ("Kicking",):
        return "backs"
    if group_name == "Defence":
        return "forwards" if fwd else "backs"
    return "backs" if not fwd else "forwards"


def progress_player(career, p, rng, staff=None, facilities=None) -> dict:
    """One season of development. Returns {group: delta} applied."""
    T = career.T
    c = career.cc(p.pid)
    a = age(c, career.today)
    line = c.get("season") or new_season_line()
    ovr = best_overall(p)
    pos = position(p)
    possible = max(1, line.get("team_matches", 0)) * 80
    share = min(1.0, line.get("minutes", 0) / possible)
    play = 0.4 + 0.9 * min(1.0, share * 1.3) * T["minutes_weight"]
    per80 = max(1.0, line.get("minutes", 0) / 80.0)
    perf = {g: 0.0 for g, _ in GROUPS}
    if line.get("tries", 0) / per80 >= 0.3:
        perf["Attack"] += 0.8
    if line.get("tackles", 0) / per80 >= 8:
        perf["Defence"] += 0.8
    if line.get("kicks", 0) >= 10 and line.get("kicks_made", 0) / line["kicks"] >= 0.75:
        perf["Kicking"] += 1.0
    motm = min(1.5, 0.4 * line.get("motm", 0))
    morale = c.get("morale", 60)
    morale_f = 0.3 if morale > 70 else (-0.6 if morale < 30 else 0.0)
    fac = 1.0 + 0.05 * (facilities or {}).get("training", 0)
    if p.team_id and p.team_id == career.user_club:
        from . import staff as people
        fac *= 1 + people.perk_value(career, p.team_id, "growth") / 100.0
    pull = max(0.0, c.get("potential", ovr) - ovr) * T["potential_pull"] if a <= 27 else 0.0
    out = {}
    for gname, keys in GROUPS:
        base = _curve(a, gname)
        if base >= 0:
            base *= T["progression_young"] / 2.2
        else:
            base *= T["decline_physical"] / 1.6 if gname == "Physical" else T["decline_skill"] / 0.7
        coach = (staff or {}).get(coach_for(gname, pos), {}).get("skill", 10)
        cm = 1.0 + T["coach_effect"] * (coach - 10)
        pos_part = max(0.0, base) + pull + perf[gname] + motm + morale_f
        pos_part *= play * cm * fac
        neg_part = min(0.0, base)
        if gname == "Physical":
            sc = (staff or {}).get("fitness", {}).get("skill", 10)
            neg_part *= max(0.5, 1.0 - 0.04 * (sc - 10))
            if line.get("injured_matches", 0) > 6:
                neg_part -= 1.0
        d = pos_part + neg_part + rng.gauss(0, T["noise"])
        # never past the potential by much for the positive part
        if d > 0 and ovr >= c.get("potential", 99):
            d *= 0.3
        out[gname] = round(d, 2)
        for k in keys:
            r = to_int(p.base.get(k), 50)
            p.base[k] = str(max(1, min(99, round(r + d + rng.uniform(-0.6, 0.6)))))
    if line.get("red", 0):
        p.base["discipline"] = str(max(1, to_int(p.base.get("discipline"), 60) - 2 * line["red"]))
    return out


def blend_toward(p, record, share):
    """AI players: pull ratings toward the real data's next season."""
    for k in RATINGS:
        if k in record:
            mine, real = to_int(p.base.get(k), 50), to_int(record.get(k), 50)
            p.base[k] = str(round(mine + (real - mine) * share))


# ── positions ─────────────────────────────────────────────────────────────

def familiarity(c, pos) -> float:
    fam = c.get("fam") or {}
    if pos in fam:
        return fam[pos]
    g = group_of(pos)
    same = [v for q, v in fam.items() if group_of(q) == g]
    return max(same) * 0.85 if same else 0.0


def learnable(p, pos) -> bool:
    return group_of(pos) in LEARNABLE.get(group_of(position(p)), {group_of(position(p))})


def sync_positions(career, p):
    """Familiarity >= 85 -> listed in position2/3 (the engine reads those)."""
    c = career.cc(p.pid)
    fam = c.get("fam") or {}
    main = position(p)
    others = sorted((q for q, v in fam.items() if v >= 85 and q != main), key=lambda q: -fam[q])[:2]
    p.base["position2"] = others[0] if len(others) > 0 else ""
    p.base["position3"] = others[1] if len(others) > 1 else ""


def make_main_position(career, p, pos):
    c = career.cc(p.pid)
    if familiarity(c, pos) < 95:
        return False
    p.base["position1"] = pos
    sync_positions(career, p)
    return True


# ── retirement and youth ──────────────────────────────────────────────────

def wants_to_retire(career, p, rng) -> bool:
    c = career.cc(p.pid)
    a = age(c, career.today)
    T = career.T
    if a >= T["retire_age_max"]:
        return True
    if a >= T["retire_age"]:
        return rng.random() < 0.25 + 0.15 * (a - T["retire_age"])
    if a >= 31 and best_overall(p) < career.data.get("league_ovr", {}).get("p05", 70) and not c.get("contract", {}).get("club"):
        return rng.random() < 0.5
    return False


def youth_player(career, club_id, pos, rng, template_pool, level=None, ages=(18, 20)):
    """A generated player: a real record of that position as a template,
    ratings shifted to `level` (default the league's youth level), aged
    `ages`. Academy players by default."""
    T = career.T
    templates = [r for r in template_pool if (r.get("position1") == pos)] or template_pool
    tpl = dict(rng.choice(templates))
    tmp = PlayerState(pid="tmp", team_id=club_id, name="", base=tpl)
    target = level if level is not None else career.data.get("league_ovr", {}).get("p05", T["youth_level"])
    target -= rng.uniform(-1, 4)
    shift = best_overall(tmp) - target
    for k in RATINGS:
        tpl[k] = str(max(1, min(99, round(to_int(tpl.get(k), 50) - shift + rng.uniform(-2, 2)))))
    career.data["next_youth_id"] = career.data.get("next_youth_id", 900000) + 1
    pid = str(career.data["next_youth_id"])
    firsts = career.data.get("name_pool", {}).get("first") or ["Tom"]
    lasts = career.data.get("name_pool", {}).get("last") or ["Smith"]
    first, last = rng.choice(firsts), rng.choice(lasts)
    tpl.update({"first_name": first, "last_name": last, "display_name": f"{first[0]}.{last}"[:14],
                "position1": pos, "position2": "", "position3": "",
                "birthdate": f"{career.today.year - rng.randint(*ages)}/06/01", "_source_pid": pid,
                "_youth": True, "_template_face_of": tpl.get("display_name", "")})
    p = PlayerState(pid=pid, team_id=club_id, name=tpl["display_name"], base=tpl)
    career.players[pid] = p
    c = init_player(career, p, club_id, rng)
    lo, hi = T["youth_potential"]
    league = career.data.get("league_ovr", {})
    c["potential"] = round(min(97, rng.uniform(league.get("p25", lo), league.get("p90", hi) + 3)))
    c["contract"] = {"club": club_id, "wage": career.T["wage_min"], "until": int(career.season) + 3}
    c["role"] = "prospect"
    c["academy"] = True
    return p


def all_positions():
    return list(POSITIONS)
