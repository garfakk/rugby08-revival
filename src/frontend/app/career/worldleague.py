"""
career/worldleague.py — the World League: the stock game's club mode
(its world_league_config: divisions, trade points, star players locked by
division, job security, job offers), rugby-sized and on the career engine.

  4 divisions x 8 clubs from around the world: Elite, Division 1, 2, 3
  each division home and away (14 rounds); 2 up, 2 down every season
  the World League Cup: all 32 clubs, one leg, the lower seed at home
  one currency, points: earned by results (more in a higher division),
  spent on players; a star above your division's line is out of reach
  job security from win and losing streaks; at 0 you are sacked and the
  clubs that want you make offers; good runs bring offers in the windows

You start in Division 3. Your best players above that level leave before
the first season (the stock game's starting swaps), generic players
take their place. Clubs, squads and kits come from the data at the
chosen season (a club's latest data season up to it).

State in career.data["wl"]; tournaments: your division first, the other
divisions, then the cup (career.league is your division).
"""
import copy
import random
from datetime import date, timedelta

from app.tournament import custom, standings
from app.tournament.strength import SLOT_POSITIONS, group_of

from . import club as C
from . import market
from . import players as P
from . import world
from .data import wrap
from .model import Career, new_data, saturday_on_or_after

DIVISIONS = ["elite", "d1", "d2", "d3"]
NAMES = {"elite": "Elite", "d1": "Division 1", "d2": "Division 2", "d3": "Division 3", "cup": "World League Cup"}
SHORT = {"elite": "Elite", "d1": "Div 1", "d2": "Div 2", "d3": "Div 3"}
TROPHY = {"elite": "Elite", "d1": "WL1", "d2": "WL2", "d3": "WL3", "cup": "WLKO"}
LEAGUE_PRIOR = {"Top 14": 86, "Super Rugby": 85, "Super 14": 85, "Super Rugby Pacific": 85, "Premiership": 84,
                "URC": 83, "Pro14": 82, "Pro12": 82, "Celtic League": 82, "Italy": 72, "Pro D2": 72,
                "Championship": 70, "Super Rugby Americas": 71, "Argentina": 70}
# How big a club is (rankings-style points, eras 2010 and 2024; the
# nearest era counts), for the clubs the tournament reputation table
# (Top 14 only) leaves out: the data's squad ratings hardly separate the
# leagues' clubs, so the divisions follow this and the league's level.
PEDIGREE = {
    "crusaders": (88, 86), "blues": (84, 85), "chiefs": (82, 86), "hurricanes": (82, 85), "highlanders": (78, 79),
    "bulls": (88, 85), "stormers": (84, 85), "sharks": (84, 83), "lions": (75, 80), "cheetahs": (74, 72),
    "brumbies": (83, 82), "waratahs": (82, 76), "reds": (79, 80), "rebels": (72, 74), "western force": (75, 74),
    "moana pasifika": (70, 72), "fijian drua": (72, 77), "jaguares": (80, 84), "sunwolves": (70, 70),
    "leicester": (87, 80), "saracens": (82, 85), "northampton": (81, 86), "bath": (80, 85), "exeter": (76, 81),
    "harlequins": (80, 82), "sale": (79, 81), "gloucester": (79, 78), "bristol": (74, 81), "london irish": (81, 74),
    "wasps": (81, 74), "worcester": (74, 72), "newcastle": (74, 70), "leeds": (70, 70),
    "leinster": (85, 91), "munster": (87, 84), "ulster": (79, 82), "connacht": (72, 78), "glasgow": (78, 85),
    "edinburgh": (75, 80), "ospreys": (83, 76), "cardiff": (82, 74), "scarlets": (79, 76), "dragons": (72, 68),
    "benetton": (72, 80), "zebre": (65, 68),
}
FRESH_YEARS = 4


def pedigree(name, season):
    from app.tournament import reputation as REP
    v = REP.lookup(name, season)
    if v is not None:
        return v
    key = str(name).lower().strip()
    eras = PEDIGREE.get(key) or next((e for k, e in PEDIGREE.items() if key.startswith(k)), None)
    if not eras:
        return None
    return eras[0] if int(season) < 2017 else eras[1]
_POOL = {}


# ── the clubs ─────────────────────────────────────────────────────────────

def clubs_for(ds, season):
    """[{id, name, category, data_season, rating}] every club a World League
    of `season` can take, best first. A club plays as it last was in the
    data up to `season`, and only if that is recent (no club from the
    future, none gone from the data for years)."""
    key = (id(ds), str(season))
    if key in _POOL:
        return _POOL[key]
    ds = wrap(ds)
    newest = max((int(x) for seasons in ds.teams.values() for x in seasons if str(x).isdigit()), default=2024)
    floor = min(int(season), newest) - FRESH_YEARS
    rows = []
    for tid, seasons in ds.teams.items():
        latest = max((s for s in seasons if str(s).isdigit()), key=int, default=None)
        if latest is None or (seasons.get(latest) or {}).get("type") != "club":
            continue
        rs = ds.roster_season(tid, season)
        if not rs or int(rs) > int(season) or int(rs) < floor:
            continue
        info = seasons.get(rs) or {}
        if info.get("type") != "club":
            continue
        from app.tournament.engine import usable_squad
        if len(usable_squad(ds, tid, rs)) < 22:
            continue
        rows.append({"id": tid, "name": info.get("name", tid), "category": info.get("category", ""),
                     "data_season": rs, "strength": custom.team_strength(ds, tid, rs)})
    by_cat = {}
    for r in rows:
        by_cat.setdefault(r["category"], []).append(r["strength"])
    for r in rows:
        mean = sum(by_cat[r["category"]]) / len(by_cat[r["category"]])
        level = LEAGUE_PRIOR.get(r["category"], 72)
        r["rating"] = level + 1.5 * (r["strength"] - mean)
        ped = pedigree(r["name"], r["data_season"])
        if ped is not None:
            r["rating"] = 0.4 * r["rating"] + 0.6 * (ped + (level - 84) * 0.5)
        r["rating"] = round(r["rating"], 2)
    rows.sort(key=lambda r: -r["rating"])
    _POOL[key] = rows
    return rows


def seasons(ds):
    """Start seasons a World League can have (32 clubs at least)."""
    last = world.newest_season(ds)
    return [str(y) for y in range(2009, last + 1) if len(clubs_for(ds, str(y))) >= 32]


def division_of(career, cid):
    for d, ids in career.data["wl"]["divisions"].items():
        if cid in ids:
            return d
    return None


def my_division(career):
    return division_of(career, career.user_club)


def tournament_of(career, div):
    return next((t for t in career.tournaments if t.template.get("wl_division") == div), None)


def my_division_tournament(career):
    return tournament_of(career, my_division(career))


def cup(career):
    return tournament_of(career, "cup")


# ── creation ──────────────────────────────────────────────────────────────

def create(ds, setup, tuning_values, seed=None) -> Career:
    ds = wrap(ds)
    seed = int(seed if seed is not None else random.randrange(1, 2 ** 31))
    season = str(setup["start_season"])
    setup = dict(setup, mode="world_league", start_season=season, role="club", nation=None,
                 internationals=[], league_family="world_league",
                 name=setup.get("name") or ds.team_name(str(setup["club"]), season))
    data = new_data(setup, seed, tuning_values)
    career = Career(data, {}, [], ds)
    W = career.T["wl"]
    rng = career.rng("create")
    career.set_today(saturday_on_or_after(date(int(season) - 1, 7, 1)))
    data["name_pool"] = {"first": [], "last": []}
    n = int(W["clubs_per_division"])
    me = str(setup["club"])
    pool = [r for r in clubs_for(ds, season) if r["id"] != me][: 4 * n - 1]
    ratings = {r["id"]: r["rating"] for r in clubs_for(ds, season)}
    order = [r["id"] for r in pool]
    divisions = {d: order[i * n:(i + 1) * n] for i, d in enumerate(DIVISIONS)}
    divisions["d3"] = divisions["d3"][: n - 1] + [me]
    names = {ds.team_name(t, season) for t in order + [me]}
    for tid in order + [me]:
        club = world._add_club(career, tid, season, rng, names, kind="club")
        club["reputation"] = round(ratings.get(tid) or min(ratings.values()), 1)
    ovrs = sorted(P.best_overall(career.players[pid]) for c in career.clubs.values() for pid in c["squad"])
    q = lambda x: round(ovrs[int(len(ovrs) * x)], 1)
    data["league_ovr"] = {"p05": q(0.05), "p25": q(0.25), "median": q(0.5), "p90": q(0.9)}
    data["wl"] = {"divisions": divisions, "points": {cid: int(W["start_points"]) for cid in career.clubs},
                  "security": float(W["security_start"]["d3"]), "streak": 0, "goals": [], "job_offers": [],
                  "loyalty": 0, "history": [], "restrict": {}, "seeds": order + [me]}
    for cid, club in career.clubs.items():
        club["tracks"] = C.initial_tracks(club, rng)
        C.apply_tracks(club, career.T)
        club["pitch"] = {"health": 78.0 + rng.uniform(-6, 8)}
        club["finance"] = {"cash": 0, "season": {}, "history": []}
        club["sponsors"] = []
        for pid in club["squad"]:
            career.cc(pid)["contract"] = {"club": cid, "wage": 0, "until": 9999}
    career.clubs[me]["human"] = True
    _restrict(career)
    _trim_squads(career)
    _free_agent_pool(career, rng)
    _starting_swaps(career, rng)
    for cid in career.clubs:
        P.assign_roles(career, cid)
    build_season(career)
    season_goals(career)
    career.news(f"Welcome to the World League. {career.clubs[me]['name']} start in Division 3.", "welcome")
    return career


def _division_ovr(career, div):
    return sorted(P.best_overall(career.players[q]) for cid in career.data["wl"]["divisions"][div]
                  for q in career.clubs[cid]["squad"][:34])


RESTRICT = {"d1": 0.97, "d2": 0.93, "d3": 0.87}


def _restrict(career):
    """The line a player must stay under to join a club of each division
    (Elite: none): the world's best players need a higher division."""
    ovrs = sorted(P.best_overall(career.players[q]) for c in career.clubs.values() for q in c["squad"])
    at = lambda x: round(ovrs[min(len(ovrs) - 1, int(len(ovrs) * x))], 1) if ovrs else 99
    career.data["wl"]["restrict"] = {d: at(x) for d, x in RESTRICT.items()}
    # the overall each value band starts at, this season
    career.data["wl"]["value_lines"] = [[at(share), v] for share, v in career.T["wl"]["value_bands"]]


def _trim_squads(career):
    """Room for two signings at every club (squad_max - 2 players); the
    rest become free agents."""
    mx = int(career.T["wl"]["squad_max"]) - 2
    for cid, club in career.clubs.items():
        ranked = sorted(club["squad"], key=lambda q: -P.best_overall(career.players[q]))
        for q in ranked[mx:]:
            market.move_player(career, q, None)


def _free_agent_pool(career, rng):
    """The best players of the data's other clubs, free to sign."""
    ds = career.ds
    n = int(career.T["wl"]["free_agent_pool"])
    season = career.season
    candidates = []
    for r in clubs_for(ds, season)[:80]:
        if r["id"] in career.clubs:
            continue
        from app.tournament.engine import usable_squad
        squad = usable_squad(ds, r["id"], r["data_season"])
        recs = ds.get_players(squad, r["data_season"])
        for pid in squad:
            if str(pid) in career.players or int(pid) not in recs:
                continue
            candidates.append((pid, recs[int(pid)]))
    from app.tournament.model import PlayerState
    scored = []
    for pid, rec in candidates:
        rec = dict(rec, _source_pid=str(pid))
        p = PlayerState(pid=str(pid), team_id="", name=rec.get("display_name") or rec.get("last_name") or pid,
                        base=rec)
        scored.append((P.best_overall(p), p))
    scored.sort(key=lambda x: -x[0])
    seen = set()
    for _o, p in scored:
        if p.pid in seen or p.pid in career.players:
            continue
        seen.add(p.pid)
        career.players[p.pid] = p
        P.init_player(career, p, None, rng)
        career.data["market"]["free_agents"].append(p.pid)
        if len(seen) >= n:
            break


def _templates(career):
    return [dict(career.players[q].base) for c in career.clubs.values() for q in c["squad"][:40]]


def _top23(career, cid):
    ovrs = sorted((P.best_overall(career.players[q]) for q in career.clubs[cid]["squad"]), reverse=True)[:23]
    return sum(ovrs) / max(1, len(ovrs))


def _starting_swaps(career, rng):
    """Your best players leave until your squad is no better than Division
    3's typical one; generic players take their places (the stock game's
    STARTINGSWAPS)."""
    me = career.user_club
    W = career.T["wl"]
    club = career.clubs[me]
    others = sorted(_top23(career, c) for c in career.data["wl"]["divisions"]["d3"] if c != me)
    target = others[len(others) // 2] if others else 80
    d3 = _division_ovr(career, "d3")
    level = d3[len(d3) // 2] if d3 else 72
    templates = _templates(career)
    gone = []
    while _top23(career, me) > target and len(gone) < int(W["swaps_max"]):
        p = max((career.players[q] for q in club["squad"]), key=P.best_overall)
        pos = P.position(p)
        market.move_player(career, p.pid, None)
        g = P.youth_player(career, me, pos, rng, templates, level=level, ages=(22, 30))
        c = career.cc(g.pid)
        c["academy"] = False
        c["generic"] = True
        c["contract"] = {"club": me, "wage": 0, "until": 9999}
        club["squad"].append(g.pid)
        gone.append(p.name)
    reps = sorted(career.clubs[c]["reputation"] for c in career.data["wl"]["divisions"]["d3"] if c != me)
    if reps:
        club["reputation"] = min(club["reputation"], reps[len(reps) // 2])     # a name to make again
    if gone:
        career.news("Stars leave before the first season: " + ", ".join(gone) + ".", "transfer", [me])


# ── a season ──────────────────────────────────────────────────────────────

def _biggest_stadium(career):
    best = max(career.ds.stadiums.items(), key=lambda kv: C.capacity_of(kv[1]), default=(None, None))
    return str(best[0]) if best[0] else ""


def _season_label(season):
    return f"{int(season) - 1}-{str(season)[-2:]}"


def _cup_order(career):
    """Seeds: by division, then last season's place (or rating)."""
    wl = career.data["wl"]
    last = wl.get("last_places") or {}
    out = []
    for d in DIVISIONS:
        ids = wl["divisions"][d]
        out += sorted(ids, key=lambda c: (last.get(c, 99), -career.clubs[c]["reputation"]))
    return out


def build_season(career):
    """The four divisions and the cup of the current season."""
    wl = career.data["wl"]
    season = career.season
    label = _season_label(season)
    tours = []
    mine = my_division(career)
    for d in sorted(DIVISIONS, key=lambda d: d != mine):
        design = custom.new_design("league", name=f"{NAMES[d]} {label}", legs=2, start="09-06", every=14,
                                   groups=[{"name": NAMES[d], "teams": list(wl["divisions"][d])}],
                                   trophy_lift=True, season=season)
        tpl = custom.compile_template(design, tid=f"wl_{d}")
        tpl.pop("participants", None)
        tpl.update({"wl_division": d, "wl_trophy": TROPHY[d], "season": season, "custom": False})
        sid = tpl["stages"][0]["id"]
        tours.append(world.build_tournament(career, tpl, season, {sid: {"A": list(wl["divisions"][d])}},
                                            humans=[career.user_club] if d == mine else []))
    seeds = _cup_order(career)
    k = len(seeds)
    order = custom.bracket_order(k)
    pairs = [(seeds[order[i] - 1], seeds[order[i + 1] - 1]) for i in range(0, k, 2)]
    draw = [x for a, b in pairs for x in (b, a)]          # the lower seed listed first: at home
    design = custom.new_design("cup", name=f"{NAMES['cup']} {label}", groups=[{"teams": draw}], seeding="listed",
                               final_stadium=_biggest_stadium(career), trophy_lift=True, season=season,
                               start="09-06")
    tpl = custom.compile_template(design, tid="wl_cup")
    tpl.pop("participants", None)
    tpl["stages"][0]["calendar"] = {"start": "09-06", "offsets": [7, 35, 77, 119, 175]}
    tpl.update({"wl_division": "cup", "wl_trophy": TROPHY["cup"], "season": season, "custom": False})
    tours.append(world.build_tournament(career, tpl, season, {"cup": {"A": draw}}, humans=[career.user_club]))
    career.tournaments = tours
    world.refresh_kits(career)


def window(career):
    """'summer' before the first league match, 'winter' for the fortnight
    after the halfway round, else None."""
    t = career.league
    if t is None:
        return None
    dates = sorted({f.date[:10] for f in t.fixtures if f.date})
    if not dates:
        return None
    today = career.today.isoformat()
    if today < dates[0]:
        return "summer"
    half = len(dates) // 2
    if half and dates[half - 1] < today <= dates[half]:
        return "winter"
    return None


# ── points ────────────────────────────────────────────────────────────────

def points(career, cid=None):
    return int(career.data["wl"]["points"].get(cid or career.user_club, 0))


def _add_points(career, cid, n):
    pts = career.data["wl"]["points"]
    pts[cid] = int(pts.get(cid, 0) + n)


def value(career, p):
    ovr = P.best_overall(p)
    v = 1
    for lo, val in career.data["wl"].get("value_lines") or []:
        if ovr >= lo:
            v = val
    a = P.age(career.cc(p.pid), career.today)
    v *= 1.2 if a <= 23 else 0.5 if a >= 33 else 0.7 if a >= 31 else 1.0
    return max(1, round(v))


def cost(career, p):
    """Points to sign him: his value, half again from a club."""
    v = value(career, p)
    return round(v * career.T["wl"]["buy_factor"]) if p.team_id in career.clubs else v


def locked(career, p, div=None):
    """The division a player needs (None: any division can sign him)."""
    div = div or my_division(career)
    line = career.data["wl"]["restrict"].get(div)
    if line is None or P.best_overall(p) < line:
        return None
    i = DIVISIONS.index(div)
    for d in reversed(DIVISIONS[:i]):
        if d == "elite" or P.best_overall(p) < career.data["wl"]["restrict"].get(d, 99):
            return d
    return "elite"


def _top_of_club(career, p, k=5):
    club = career.clubs.get(p.team_id)
    if not club:
        return False
    top = sorted(club["squad"], key=lambda q: -P.best_overall(career.players[q]))[:k]
    return p.pid in top


def player_terms(career, p):
    """What the player page shows and allows in the World League."""
    me = career.user_club
    if p.team_id == me:
        return {"sell_value": round(value(career, p) * career.T["wl"]["sell_share"]),
                "actions": ["sell"] if len(career.clubs[me]["squad"]) > career.T["wl"]["squad_min"] else []}
    c = cost(career, p)
    lock = locked(career, p)
    why = ""
    if lock:
        why = f"{NAMES[lock]} clubs only"
    elif p.team_id in career.clubs and _top_of_club(career, p):
        why = "Not for sale"
    elif p.team_id in career.clubs and window(career) is None:
        why = "Transfer window closed"
    elif len(career.clubs[me]["squad"]) >= career.T["wl"]["squad_max"]:
        why = "Squad full"
    elif points(career) < c:
        why = "Not enough points"
    return {"cost": c, "lock": lock, "sign": {"ok": not why, "why": why, "cost": c}, "actions": ["sign"]}


def buy(career, pid):
    p = career.players.get(pid)
    me = career.user_club
    if p is None:
        return {"ok": False, "text": "Unknown player."}
    terms = player_terms(career, p)
    if not terms["sign"]["ok"]:
        return {"ok": False, "text": terms["sign"]["why"] + "."}
    c = terms["cost"]
    seller = p.team_id
    _add_points(career, me, -c)
    if seller in career.clubs:
        _add_points(career, seller, c)
    market.move_player(career, pid, me)
    cc = career.cc(pid)
    cc["contract"] = {"club": me, "wage": 0, "until": 9999}
    cc["morale"] = min(100, cc.get("morale", 60) + 10)
    cc["joined"] = career.data["date"]
    career.news(f"{p.name} joins {career.clubs[me]['name']} ({c} points).", "transfer", [me], pid)
    return {"ok": True, "text": f"{p.name} signed."}


def sell(career, pid):
    p = career.players.get(pid)
    me = career.user_club
    if p is None or p.team_id != me:
        return {"ok": False, "text": "Not your player."}
    if len(career.clubs[me]["squad"]) <= career.T["wl"]["squad_min"]:
        return {"ok": False, "text": "Squad too small."}
    got = round(value(career, p) * career.T["wl"]["sell_share"])
    _add_points(career, me, got)
    market.move_player(career, pid, None)
    career.news(f"{p.name} leaves ({got} points).", "transfer", [me], pid)
    return {"ok": True, "text": f"{p.name} sold for {got} points."}


def _ai_business(career, rng, force=False):
    """AI clubs sign the best free agent they can afford and are allowed,
    for a position they lack (always when short of players)."""
    W = career.T["wl"]
    fa = career.data["market"]["free_agents"]
    for cid, club in career.clubs.items():
        if cid == career.user_club:
            continue
        short = len(club["squad"]) < W["squad_min"]
        if len(club["squad"]) >= W["squad_max"] or (not short and not force and rng.random() > 0.25):
            continue
        need = market.needs(career, cid)
        div = division_of(career, cid)
        best = None
        for pid in fa:
            p = career.players.get(pid)
            if p is None or (p.components.get("career") or {}).get("retired"):
                continue
            if need and group_of(P.position(p)) not in need:
                continue
            if locked(career, p, div):
                continue
            if cost(career, p) > points(career, cid) and not short:
                continue
            if best is None or P.best_overall(p) > P.best_overall(best):
                best = p
        if best is None:
            continue
        _add_points(career, cid, -min(points(career, cid), cost(career, best)))
        market.move_player(career, best.pid, cid)
        career.cc(best.pid)["contract"] = {"club": cid, "wage": 0, "until": 9999}


def week(career, rng):
    if window(career):
        _ai_business(career, rng)
        _job_offers(career, rng)
    wl = career.data["wl"]
    today = career.data["date"]
    wl["job_offers"] = [o for o in wl["job_offers"] if o.get("expires", "") >= today or career.data.get("sacked")]


# ── job security, offers ──────────────────────────────────────────────────

def high_profile(career, cid):
    reps = sorted((c["reputation"] for c in career.clubs.values()), reverse=True)
    return career.clubs[cid]["reputation"] >= reps[max(0, len(reps) // 4 - 1)]


def post_match(career, t, f):
    """Points for both clubs, the user's streak and job security."""
    W = career.T["wl"]
    res = f.result
    if res is None:
        return
    winner = res.winner_id()
    is_cup = t.template.get("wl_division") == "cup"
    for side, other in ((res.home, res.away), (res.away, res.home)):
        cid = side.team_id
        div = division_of(career, cid)
        if div is None:
            continue
        won, drew = winner == cid, winner is None
        if is_cup:
            got = (W["cup_win"] if won else 0) + W["cup_try"] * side.tries
        else:
            win, draw, loss, close = W["earn"][div]
            got = win if won else draw if drew else loss + (close if other.points - side.points <= 7 else 0)
            if won and cid == f.home:
                got += W["home_win"][div]
        _add_points(career, cid, got)
        if cid == career.user_club:
            opp = career.clubs[other.team_id]["name"]
            word = "Win" if won else "Draw" if drew else "Defeat"
            career.news(f"{word} {side.points}-{other.points} v {opp}: +{got} points.", "league", [cid])
            _security(career, div, won, drew)


def _security(career, div, won, drew):
    W = career.T["wl"]
    wl = career.data["wl"]
    if drew:
        wl["streak"] = 0
        return
    if won:
        wl["streak"] = max(0, wl["streak"]) + 1
        delta = W["streak_win"][div][min(wl["streak"], 5) - 1]
    else:
        wl["streak"] = min(0, wl["streak"]) - 1
        delta = -W["streak_loss"][div][min(-wl["streak"], 5) - 1]
        if high_profile(career, career.user_club):
            delta *= W["profile_loss"]
    wl["security"] = round(max(0.0, min(100.0, wl["security"] + delta)), 1)
    if wl["security"] <= 0 and not career.data.get("sacked"):
        _sack(career)


def _sack(career):
    career.data["sacked"] = True
    career.news(f"{career.clubs[career.user_club]['name']} have sacked you.", "job")
    rng = career.rng("sacked", career.data["date"])
    mine = my_division(career)
    lower = [d for d in DIVISIONS if DIVISIONS.index(d) >= DIVISIONS.index(mine)]
    pool = [c for d in lower for c in career.data["wl"]["divisions"][d] if c != career.user_club]
    rng.shuffle(pool)
    wl = career.data["wl"]
    wl["job_offers"] = [_offer(career, cid, rng, expires="9999-12-31") for cid in pool[:rng.randint(1, 3)]]


def _offer(career, cid, rng, expires):
    lo, hi = career.T["wl"]["offer_bonus"]
    return {"id": f"job{rng.randint(0, 10 ** 9)}", "club": cid, "club_name": career.clubs[cid]["name"],
            "division": division_of(career, cid), "bonus": rng.randint(lo, hi), "expires": expires}


def _job_offers(career, rng):
    wl = career.data["wl"]
    if wl["streak"] < 1 or len(wl["job_offers"]) >= 3 or career.data.get("sacked"):
        return
    chance = career.T["wl"]["offer_chance"][min(wl["streak"], 5) - 1] / 100.0
    if rng.random() >= chance:
        return
    mine = my_division(career)
    up = [d for d in DIVISIONS if DIVISIONS.index(d) <= DIVISIONS.index(mine)]
    taken = {o["club"] for o in wl["job_offers"]}
    pool = [c for d in up for c in wl["divisions"][d] if c != career.user_club and c not in taken]
    if not pool:
        return
    cid = rng.choice(pool)
    end = (career.today + timedelta(days=21)).isoformat()
    o = _offer(career, cid, rng, end)
    wl["job_offers"].append(o)
    career.news(f"{o['club_name']} ({NAMES[o['division']]}) want you as their coach.", "job")


def answer_job(career, offer_id, accept=True):
    wl = career.data["wl"]
    o = next((x for x in wl["job_offers"] if x["id"] == offer_id), None)
    if o is None:
        return {"ok": False, "text": "Offer gone."}
    wl["job_offers"].remove(o)
    if not accept:
        return {"ok": True, "text": "Declined."}
    old = career.user_club
    world.switch_club(career, o["club"])
    _add_points(career, o["club"], o["bonus"])
    div = division_of(career, o["club"])
    wl["security"] = float(career.T["wl"]["security_start"][div])
    wl["streak"] = 0
    wl["loyalty"] = 0
    wl["job_offers"] = []
    career.data["sacked"] = False
    season_goals(career)
    career.news(f"You take over at {o['club_name']} ({NAMES[div]}), leaving {career.clubs[old]['name']}.", "job")
    return {"ok": True, "text": f"Welcome to {o['club_name']}."}


# ── goals ─────────────────────────────────────────────────────────────────

def expected_place(career, cid):
    div = division_of(career, cid)
    ids = career.data["wl"]["divisions"][div]
    strength = lambda c: sum(sorted((P.best_overall(career.players[q]) for q in career.clubs[c]["squad"]),
                                    reverse=True)[:23]) / 23.0
    ranked = sorted(ids, key=lambda c: -strength(c))
    return ranked.index(cid) + 1, len(ids)


def season_goals(career):
    """1-2 goals from where the squad ranks in its division (the stock
    game's per-division goal lists)."""
    W = career.T["wl"]
    div = my_division(career)
    rank, n = expected_place(career, career.user_club)
    promote = int(W["promote"])
    goals = []
    if div == "elite":
        if rank <= 2:
            goals.append({"kind": "place", "target": 1, "text": "Win the Elite"})
        elif rank <= n // 2:
            goals.append({"kind": "place", "target": 4, "text": "Finish in the top 4"})
        else:
            goals.append({"kind": "place", "target": n - promote, "text": "Avoid relegation"})
    else:
        if rank <= 3:
            goals.append({"kind": "place", "target": promote, "text": "Get promoted"})
        elif rank <= n // 2 + 1:
            goals.append({"kind": "place", "target": n // 2, "text": "Finish in the top half"})
        else:
            goals.append({"kind": "place", "target": n - promote if div != "d3" else n - 1,
                          "text": "Avoid relegation" if div != "d3" else "Stay off the bottom"})
    cup_goal = {"elite": ("Reach the cup semi-finals", 4), "d1": ("Reach the cup quarter-finals", 8)}.get(div)
    if cup_goal:
        goals.append({"kind": "cup", "target": cup_goal[1], "text": cup_goal[0]})
    career.data["wl"]["goals"] = goals


def _cup_reach(career, cid):
    """How far `cid` went in the cup: 1 champion, 2 final, 4 semis, 8..."""
    t = cup(career)
    if t is None:
        return 99
    if t.champion == cid:
        return 1
    best = 99
    for f in t.fixtures:
        if f.involves(cid) and f.home and f.away:
            alive = sum(1 for g in t.fixtures if g.stage_id == f.stage_id and g.round_name == f.round_name) * 2
            best = min(best, alive)
    return best


# ── season end ────────────────────────────────────────────────────────────

def places(career, div):
    t = tournament_of(career, div)
    stage = t.stages[0]
    return [r.team_id for r in standings.group_table(t, stage, stage.groups[0])]


def rollover(career):
    """Promotion and relegation, goals and job security, players' summer,
    the next season."""
    from . import rollover as R
    W = career.T["wl"]
    wl = career.data["wl"]
    rng = career.rng("rollover", career.season)
    season = career.season
    me = career.user_club
    div = my_division(career)
    tables = {d: places(career, d) for d in DIVISIONS}
    place = tables[div].index(me) + 1
    cup_t = cup(career)
    summary = {"mode": "world_league", "season": season, "club": career.clubs[me]["name"], "division": NAMES[div],
               "division_key": div, "place": place, "of": len(tables[div]),
               "champions": {NAMES[d]: career.clubs[tables[d][0]]["name"] for d in DIVISIONS},
               "cup": career.clubs.get(cup_t.champion, {}).get("name") if cup_t else None}
    summary["won"] = [t.name for t in career.tournaments if t.champion and t.champion in career.human_ids()]
    # goals
    reach = _cup_reach(career, me)
    met_all = True
    for g in wl["goals"]:
        g["met"] = place <= g["target"] if g["kind"] == "place" else reach <= g["target"]
        met_all = met_all and g["met"]
        wl["security"] += W["goal_met"] if g["met"] else W["goal_missed"]
    summary["goals"] = [{"text": g["text"], "met": g["met"]} for g in wl["goals"]]
    # promotion / relegation
    k = int(W["promote"])
    new = {d: list(tables[d]) for d in DIVISIONS}
    for i in range(1, len(DIVISIONS)):
        upper, lower = DIVISIONS[i - 1], DIVISIONS[i]
        down = tables[upper][-k:]
        up = tables[lower][:k]
        new[upper] = [c for c in new[upper] if c not in down] + up
        new[lower] = down + [c for c in new[lower] if c not in up]
    wl["divisions"] = new
    wl["last_places"] = {c: i + 1 for d in DIVISIONS for i, c in enumerate(tables[d])}
    new_div = my_division(career)
    moved = None if new_div == div else ("up" if DIVISIONS.index(new_div) < DIVISIONS.index(div) else "down")
    if moved == "up":
        wl["security"] += W["promoted"]
        career.news(f"Promoted to {NAMES[new_div]}!", "season", [me])
    elif moved == "down":
        wl["security"] += W["relegated"]
        career.news(f"Relegated to {NAMES[new_div]}.", "season", [me])
    wl["loyalty"] += 1
    _add_points(career, me, W["loyalty"])
    wl["security"] = round(max(0.0, min(100.0, wl["security"])), 1)
    summary.update({"moved": moved, "new_division": NAMES[new_div], "security": wl["security"]})
    wl["history"].append({"season": season, "club": career.clubs[me]["name"], "division": div, "place": place,
                          "moved": moved, "cup": reach})
    if wl["security"] <= 0 and not career.data.get("sacked"):
        _sack(career)
    # players' summer (shared with the career)
    changes = R.progress_all(career, rng, season)
    mine = sorted(((changes.get(q, 0), career.players[q].name) for q in career.clubs[me]["squad"]), reverse=True)
    summary["progress_top"] = mine[:5]
    career.data["season"] = str(int(season) + 1)
    career.data["season_index"] += 1
    career.set_today(saturday_on_or_after(date(int(season), 7, 1)))
    summary["retired"] = R.retire_all(career, rng)
    templates = _templates(career)
    youth = []
    mx = int(W["squad_max"])
    for cid, club in career.clubs.items():
        for i in range(max(0, min(2, mx - len(club["squad"])))):
            need = market.needs(career, cid)
            g = max(need, key=lambda x: need[x]) if need else rng.choice(sorted(market.NEED))
            pos = next((q for q in SLOT_POSITIONS if group_of(q) == g), "centre")
            yp = P.youth_player(career, cid, pos, rng, templates)
            career.cc(yp.pid)["contract"] = {"club": cid, "wage": 0, "until": 9999}
            club["squad"].append(yp.pid)
            if cid == me:
                youth.append(yp.name)
        C.finish_works(career, cid)
    summary["youth"] = youth
    _ai_business(career, rng, force=True)
    _trim_ai(career)
    for cid in career.clubs:
        P.assign_roles(career, cid)
    _restrict(career)
    career.data["finished_season"] = False
    career.data["match_info"] = {}
    career.data["closed"] = []
    summary["points"] = points(career)
    career.data["history"].append(summary)
    build_season(career)
    from .features import rebuild_duty
    rebuild_duty(career)
    season_goals(career)
    career.news(f"Season {_season_label(career.season)}: {NAMES[new_div]}. The transfer window is open.", "season")
    return summary


def _trim_ai(career):
    mx = int(career.T["wl"]["squad_max"])
    for cid, club in career.clubs.items():
        if cid == career.user_club:
            continue
        ranked = sorted(club["squad"], key=lambda q: (-P.best_overall(career.players[q])))
        for q in ranked[mx:]:
            market.move_player(career, q, None)


# ── what the screens show ─────────────────────────────────────────────────

def tiles(career):
    from .board import security_word
    from .views import ordinal, place_of
    wl = career.data["wl"]
    div = my_division(career)
    t = my_division_tournament(career)
    pos, n = place_of(career, t, career.user_club) if t else (None, 0)
    played = t is not None and any(f.played for f in t.fixtures)
    goal = next((g for g in wl["goals"] if g["kind"] == "place"), None)
    tone = ""
    if played and pos and goal:
        tone = "good" if pos <= goal["target"] else "warn"
    sec = wl["security"]
    return [{"label": "Points", "value": str(points(career))},
            {"label": "Job security", "value": security_word(sec), "meter": sec / 100.0,
             "tone": "bad" if sec < 25 else "warn" if sec < 45 else "good"},
            {"label": NAMES[div], "value": ordinal(pos) if played and pos else "–",
             "note": goal["text"] if goal else "", "tone": tone},
            {"label": "Squad", "value": str(len(career.clubs[career.user_club]["squad"]))}]


def todo(career):
    wl = career.data["wl"]
    out = []
    if career.data.get("sacked"):
        out.append({"id": "sacked", "kind": "job", "text": "Sacked: choose a new club", "tab": "home",
                    "severity": "bad"})
    elif wl["job_offers"]:
        n = len(wl["job_offers"])
        out.append({"id": "jobs", "kind": "job", "tab": "home", "severity": "info",
                    "text": f"{n} job offer{'s' if n > 1 else ''}"})
    squad = career.clubs[career.user_club]["squad"]
    if len(squad) < career.T["wl"]["squad_min"]:
        out.append({"id": "short", "kind": "short", "tab": "transfers", "severity": "warn",
                    "text": f"Squad short: {len(squad)} players"})
    if window(career) and points(career) >= 5:
        out.append({"id": "window", "kind": "window", "tab": "transfers", "severity": "info",
                    "text": f"Transfer window open · {points(career)} points"})
    return out


def dress(cfg, t, info=None):
    """A World League match: the stock World League pads, and the
    division's own trophy when it is lifted."""
    night = (cfg.environment or "day") == "night"
    cfg.pads = "stock:tournaments/world_league" + ("" if night else "_day")
    if cfg.trophy_lift == "on":
        cfg.trophy = {"ceremony": t.template.get("wl_trophy", "Elite")}


def transfers(career, position="", show="reach"):
    """The Transfers tab of the World League: players to sign (with their
    cost in points and the division they need), your squad's values."""
    from .views import POSITION_GROUPS, GROUP_NAMES, squad
    me = career.user_club
    rows = []
    for p in sorted(career.players.values(), key=P.best_overall, reverse=True):
        c = p.components.get("career") or {}
        if c.get("retired") or p.team_id == me or (p.team_id and p.team_id not in career.clubs):
            continue
        if position and group_of(P.position(p)) != group_of(position):
            continue
        if show == "free" and p.team_id:
            continue
        lock = locked(career, p)
        terms = player_terms(career, p)
        if show == "reach" and not terms["sign"]["ok"]:
            continue
        rows.append({"pid": p.pid, "name": p.name, "position": P.position(p), "age": P.age(c, career.today),
                     "ovr": round(P.best_overall(p)), "club": career.clubs.get(p.team_id, {}).get("name", "free agent"),
                     "cost": terms["cost"], "lock": lock, "ok": terms["sign"]["ok"]})
        if len(rows) >= 80:
            break
    mine = squad(career, me)["players"]
    for r in mine:
        r["value"] = round(value(career, career.players[r["pid"]]) * career.T["wl"]["sell_share"])
    return {"window": window(career), "points": points(career), "find": rows, "mine": mine, "offers": [],
            "groups": POSITION_GROUPS, "group_names": GROUP_NAMES, "squad_min": career.T["wl"]["squad_min"],
            "squad_max": career.T["wl"]["squad_max"]}
