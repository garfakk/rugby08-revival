"""
career/worldleague.py — the World League, a competition of the career: the
stock game's club league (its world_league_config), rugby-sized.

  4 divisions x 8 clubs from around the world: Elite, Division 1, 2, 3
  each division home and away (14 rounds); 2 up, 2 down every season
  the World League Cup: all 32 clubs, one leg, the lower seed at home
  a higher division pays more: wage limit, TV, prize money for each win
  a star above your division's line only joins a higher division

You start in Division 3. With setup "star_draft" the best players first move
up the divisions, so that each is stronger than the one below; then your
stars leave until you are a typical Division 3 side (the stock game's
starting swaps), generic players taking their places. Clubs, squads and kits
come from the data at the chosen season (a club's latest data season up to it).

Money, transfers, contracts, the board, jobs and the season's end are the
career's own (club.py, market.py, board.py, jobs.py, rollover.py).

State in career.data["wl"]; tournaments: your division first, the other
divisions, then the cup (career.league is your division).
"""
import random
from datetime import date

from app.tournament import custom, standings
from app.tournament.strength import group_of

from . import board, market, sponsors
from . import club as C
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
    career = Career(new_data(setup, seed, tuning_values), {}, [], ds)
    data, W = career.data, career.T["wl"]
    rng = career.rng("create")
    career.set_today(saturday_on_or_after(date(int(season) - 1, 7, 1)))
    data["name_pool"] = {"first": [], "last": []}
    n = int(W["clubs_per_division"])
    me = str(setup["club"])
    ratings = {r["id"]: r["rating"] for r in clubs_for(ds, season)}
    order = [r["id"] for r in clubs_for(ds, season) if r["id"] != me][: 4 * n - 1]
    divisions = {d: order[i * n:(i + 1) * n] for i, d in enumerate(DIVISIONS)}
    divisions["d3"] = divisions["d3"][: n - 1] + [me]
    names = {ds.team_name(t, season) for t in order + [me]}
    for tid in order + [me]:
        club = world._add_club(career, tid, season, rng, names, kind="club")
        club["reputation"] = round(ratings.get(tid) or min(ratings.values()), 1)
    ovrs = sorted(P.best_overall(career.players[pid]) for c in career.clubs.values() for pid in c["squad"])
    q = lambda x: round(ovrs[int(len(ovrs) * x)], 1)
    data["league_ovr"] = {"p05": q(0.05), "p25": q(0.25), "median": q(0.5), "p90": q(0.9)}
    data["wl"] = {"divisions": divisions, "history": [], "restrict": {}}
    career.clubs[me]["human"] = True
    refresh_lines(career)
    _free_agent_pool(career, rng)
    gone = star_moves(career, career.T["wl"]["draft_gap"]) if setup.get("star_draft", True) else []
    gone += _starting_swaps(career, rng)
    if gone:
        career.news("Stars leave before the first season: " + ", ".join(gone) + ".", "transfer", [me])
    _start_money(career, rng)
    build_season(career)
    board.season_start(career)
    career.news(f"Welcome to the World League. {career.clubs[me]['name']} start in Division 3.", "welcome")
    return career


def _start_money(career, rng):
    """Every club's division terms, wages, upgrades, funds and sponsors."""
    for cid, club in career.clubs.items():
        club["price_scale"] = career.T["wl"]["price_scale"]
        club["ticket_price"] = round(career.T["ticket_reference"] * club["price_scale"], 1)
        club["cap"] = career.T["wl"]["cap"][division_of(career, cid)]
    world._calibrate_wages(career, groups=list(career.data["wl"]["divisions"].values()))
    for cid, club in career.clubs.items():
        world.start_club(career, cid, rng)
    for cid in career.clubs:
        sponsors.fill(career, cid, rng)


def _division_ovr(career, div):
    return sorted(P.best_overall(career.players[q]) for cid in career.data["wl"]["divisions"][div]
                  for q in career.clubs[cid]["squad"][:34])


RESTRICT = {"d1": 0.97, "d2": 0.93, "d3": 0.87}


def refresh_lines(career):
    """The line a player must stay under to join a club of each division
    (Elite: none): the world's best players need a higher division."""
    ovrs = sorted(P.best_overall(career.players[q]) for c in career.clubs.values() for q in c["squad"])
    at = lambda x: round(ovrs[min(len(ovrs) - 1, int(len(ovrs) * x))], 1) if ovrs else 99
    career.data["wl"]["restrict"] = {d: at(x) for d, x in RESTRICT.items()}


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


def strength(career, div):
    """A division's level: the mean of its clubs' best 23."""
    ids = career.data["wl"]["divisions"][div]
    return sum(_top23(career, c) for c in ids) / max(1, len(ids))


def star_moves(career, gap, yours=True):
    """The best players move up, each in exchange for a weaker one of his
    position there, until every division is `gap` stronger than the one below.
    Ratings and squad sizes stay. `yours`: your club takes part (before the
    first season). Returns the names it lost."""
    me = career.user_club
    divs = {d: [c for c in ids if yours or c != me] for d, ids in career.data["wl"]["divisions"].items()}
    ovr = {q: P.best_overall(career.players[q]) for c in career.clubs.values() for q in c["squad"]}
    group = {q: group_of(P.position(career.players[q])) for q in ovr}
    top = lambda c: sorted(career.clubs[c]["squad"], key=lambda q: (-ovr[q], q))[:23]
    level = lambda d: sum(ovr[q] for c in divs[d] for q in top(c)) / (23.0 * len(divs[d]))
    mine = set(career.clubs[me]["squad"])
    for _ in range(600):
        at = {d: level(d) for d in DIVISIONS}
        up, down = min(zip(DIVISIONS, DIVISIONS[1:]), key=lambda x: at[x[0]] - at[x[1]])
        if at[up] - at[down] >= gap:
            break
        best, worst = {}, {}
        for c in divs[down]:
            for q in top(c):
                if ovr[q] > ovr.get(best.get(group[q]), 0):
                    best[group[q]] = q
        for c in divs[up]:
            for q in top(c):
                if ovr[q] < ovr.get(worst.get(group[q]), 999):
                    worst[group[q]] = q
        g = max((g for g in best if g in worst), key=lambda g: ovr[best[g]] - ovr[worst[g]], default=None)
        if g is None or ovr[best[g]] <= ovr[worst[g]]:
            break
        a, b = best[g], worst[g]
        to_a, to_b = career.players[b].team_id, career.players[a].team_id
        for pid, cid in ((a, to_a), (b, to_b)):
            market.move_player(career, pid, cid)
            career.cc(pid)["contract"]["club"] = cid
    here = set(career.clubs[me]["squad"])
    return [career.players[q].name for q in sorted(mine - here, key=lambda q: (-ovr[q], q))[:6]]


def _starting_swaps(career, rng):
    """Your best players leave until your squad is no better than Division
    3's typical one; generic players take their places (the stock game's
    STARTINGSWAPS). Returns the names of those who left."""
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
        club["squad"].append(g.pid)
        gone.append(p.name)
    reps = sorted(career.clubs[c]["reputation"] for c in career.data["wl"]["divisions"]["d3"] if c != me)
    if reps:
        club["reputation"] = min(club["reputation"], reps[len(reps) // 2])     # a name to make again
    return gone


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


# ── the stars' line, prize money, goals ───────────────────────────────────

def locked(career, p, div=None):
    """The division a player needs (None: any division can sign him)."""
    div = div or my_division(career)
    lines = career.data["wl"]["restrict"]
    ovr = P.best_overall(p)
    if ovr < lines.get(div, 999):
        return None
    for d in reversed(DIVISIONS[:DIVISIONS.index(div)]):
        if ovr < lines.get(d, 999):
            return d
    return None


def post_match(career, t, f):
    """The prize money of a result, for both clubs."""
    W = career.T["wl"]
    res = f.result
    winner = res.winner_id()
    is_cup = t.template.get("wl_division") == "cup"
    for side, other in ((res.home, res.away), (res.away, res.home)):
        cid = side.team_id
        won, drew = winner == cid, winner is None
        if is_cup:
            got = (W["cup_win"] if won else 0) + W["cup_try"] * side.tries
        else:
            win = W["win_money"][division_of(career, cid)]
            got = win if won else win // 2 if drew else 0
        if got:
            career.ledger(cid, got, "prize money")
        if cid == career.user_club:
            word = "Win" if won else "Draw" if drew else "Defeat"
            line = f"{word} {side.points}-{other.points} v {career.clubs[other.team_id]['name']}"
            career.news(f"{line}: +{market._k(got)}." if got else f"{line}.", "league", [cid])


def objectives(career, cid, target):
    """The board's goals for a finish in the top `target` of its division."""
    div = division_of(career, cid)
    n, k = len(career.peers(cid)), int(career.T["wl"]["promote"])
    if div == "elite":
        out = {"target": target, "text": "Win the Elite" if target == 1 else f"Finish in the top {target}"}
    elif target <= k:
        out = {"target": k, "text": "Get promoted"}
    else:
        out = {"target": target, "text": f"Finish in the top {target}"}
    if out["target"] >= n - k and div != "d3":
        out = {"target": n - k, "text": "Avoid relegation"}
    elif out["target"] >= n:
        out = {"target": n - 1, "text": "Stay off the bottom"}
    goals = [dict(out, kind="place")]
    cup_goal = {"elite": ("Reach the cup semi-finals", 4), "d1": ("Reach the cup quarter-finals", 8)}.get(div)
    if cup_goal:
        goals.append({"kind": "cup", "target": cup_goal[1], "text": cup_goal[0]})
    return goals


def cup_reach(career, cid):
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


def move_clubs(career, summary):
    """The season's promotions and relegations, with each division's terms;
    what your board thinks of yours."""
    W, wl = career.T["wl"], career.data["wl"]
    me, was = career.user_club, my_division(career)
    k = int(W["promote"])
    tables = {d: places(career, d) for d in DIVISIONS}
    new = {d: list(tables[d]) for d in DIVISIONS}
    for upper, lower in zip(DIVISIONS, DIVISIONS[1:]):
        down, up = tables[upper][-k:], tables[lower][:k]
        new[upper] = [c for c in new[upper] if c not in down] + up
        new[lower] = down + [c for c in new[lower] if c not in up]
    cup_t = cup(career)
    summary.update({"division": NAMES[was], "of": len(tables[was]),
                    "champions": {NAMES[d]: career.clubs[tables[d][0]]["name"] for d in DIVISIONS},
                    "cup": career.clubs.get(cup_t.champion, {}).get("name") if cup_t else None})
    place, reach = tables[was].index(me) + 1, cup_reach(career, me)
    wl["divisions"] = new
    wl["last_places"] = {c: i + 1 for d in DIVISIONS for i, c in enumerate(tables[d])}
    for d, ids in new.items():
        for cid in ids:
            club = career.clubs[cid]
            cap = W["cap"][d]
            if cap != club["cap"]:
                # players ask for a part of the richer (or poorer) limit
                club["wage_factor"] = round(club["wage_factor"] * (cap / club["cap"]) ** 0.5, 4)
                club["reputation"] = round(max(55, min(95, club["reputation"] + (1 if cap > club["cap"] else -1))), 1)
                club["cap"] = cap
    now = my_division(career)
    moved = None if now == was else "up" if DIVISIONS.index(now) < DIVISIONS.index(was) else "down"
    if moved:
        board.add_confidence(career.clubs[me], W["promoted"] if moved == "up" else W["relegated"])
        career.news(f"Promoted to {NAMES[now]}!" if moved == "up" else f"Relegated to {NAMES[now]}.", "season", [me])
    summary.update({"moved": moved, "new_division": NAMES[now]})
    wl["history"].append({"season": career.season, "club": career.clubs[me]["name"], "division": was,
                          "place": place, "moved": moved, "cup": reach})


# ── in the game ───────────────────────────────────────────────────────────

def dress(cfg, t, info=None):
    """A World League match: the stock World League pads, and the
    division's own trophy when it is lifted."""
    night = (cfg.environment or "day") == "night"
    if not cfg.pads:                         # else the home club's own
        cfg.pads = "stock:tournaments/world_league" + ("" if night else "_day")
    if cfg.trophy_lift == "on":
        cfg.trophy = {"ceremony": t.template.get("wl_trophy", "Elite")}


# ── old saves ─────────────────────────────────────────────────────────────

def upgrade(career):
    """A save of the points World League: points become funds, every player
    gets a contract, job security and offers move to the board and jobs."""
    wl = career.data["wl"]
    rng = career.rng("upgrade")
    for cid, club in career.clubs.items():
        club["wage_factor"] = 1.0
        for q in club["squad"]:
            career.cc(q)["contract"] = {"club": cid, "wage": 0, "until": int(career.season) + rng.randint(0, 3)}
    _start_money(career, rng)
    for cid, pts in (wl.get("points") or {}).items():
        if cid in career.clubs:
            career.clubs[cid]["finance"]["cash"] += 20 * pts
    board.season_start(career)
    b = career.clubs[career.user_club]["board"]
    b.update(confidence=wl.get("security", 60), streak=wl.get("streak", 0))
    career.data["job_offers"] = [dict(o, bonus=o.get("bonus", 10) * 30) for o in wl.get("job_offers") or []]
    for key in ("points", "security", "streak", "goals", "job_offers", "loyalty", "value_lines", "seeds"):
        wl.pop(key, None)
