"""
career/world.py — creating a career in the real world and building each
season's tournaments around the career's own players.

A season's tournaments are built like engine.create_tournament does, with
two differences: every tournament shares the career's player store
(t.players IS career.players) and squads come from the career's clubs, not
from the data pack (after day one the career owns the world).
"""
import copy
import random
import uuid
from datetime import date, datetime, timedelta

from app import variants as V
from app.season import season_label
from app.tournament import engine, formats, scheduler, selection
from app.tournament import reputation as REP
from app.tournament.model import PlayerState, TeamEntry, Tournament, SCHEMA_VERSION

from . import club as C
from . import sponsors
from . import players as P
from .data import wrap
from .model import Career, new_data, saturday_on_or_after

PRICE_SCALE = {"Top 14": 1.0, "Premiership": 1.0, "URC": 0.8, "Pro14": 0.8, "Super Rugby": 0.8,
               "Super Rugby Pacific": 0.8, "Argentina": 0.35, "Super Rugby Americas": 0.3, "Italy": 0.5}
INTERNATIONAL_FAMILIES = ("six_nations", "5008", "5010", "nations_championship", "world_cup")
_EDITIONS = {}


def editions(ds):
    if id(ds) not in _EDITIONS:
        _EDITIONS[id(ds)] = formats.editions(ds)
    return _EDITIONS[id(ds)]


def newest_season(ds):
    """The career's latest start season: next season (today), or later
    when the data already has it."""
    data = max((int(x) for seasons in ds.teams.values() for x in seasons if str(x).isdigit()), default=0)
    return max(data, date.today().year + 1)


def leagues(ds):
    """[{family, name, category, seasons, editions: [{id, season, label, teams}]}]
    — club leagues only. `seasons`: every start season a career can pick,
    from the first edition to newest_season (a season without an edition
    plays the latest earlier one's clubs, as they last were in the data)."""
    out = []
    last = newest_season(ds)
    for fam, eds in editions(ds).items():
        if not eds or not eds[0].template.get("category"):
            continue
        first = min(int(e.season) for e in eds)
        out.append({"family": fam, "name": eds[0].template.get("name", fam).rsplit(" ", 1)[0],
                    "category": eds[0].template.get("category"),
                    "seasons": [str(y) for y in range(first, last + 1)],
                    "editions": [{"id": e.id, "season": e.season, "label": e.label,
                                  "teams": [{"id": t, "name": ds.team_name(t, e.season)}
                                            for g in e.participants.values() for ts in g.values() for t in ts]}
                                 for e in eds]})
    return out


def _full_editions(eds):
    """`eds` (oldest first) less the seasons the data only has a part of: under
    three quarters of the clubs of the full edition before."""
    out, size = [], 0
    for e in eds:
        clubs = sum(len(ts) for groups in e.participants.values() for ts in groups.values())
        if clubs >= size * 0.75:
            out.append(e)
            size = clubs
    return out


def edition_upto(ds, family, season):
    """The family's latest full edition at or before `season`, else its first."""
    eds = _full_editions(sorted(editions(ds).get(family) or [], key=lambda e: int(e.season)))
    if not eds:
        return None
    earlier = [e for e in eds if int(e.season) <= int(season)]
    return earlier[-1] if earlier else eds[0]


def teams_for(ds, family, season):
    """[{id, name}] of the clubs a `family` career starting in `season` has."""
    ds = wrap(ds)
    ed = edition_upto(ds, family, season)
    if ed is None:
        return []
    ids = [t for g in ed.participants.values() for ts in g.values() for t in ts]
    return [{"id": t, "name": ds.team_name(t, season)} for t in ids]


def _is_international(ds, edition):
    """A competition between national teams (not a club cup without a category)."""
    teams = [t for g in edition.participants.values() for ts in g.values() for t in ts]
    if not teams:
        return False
    kinds = []
    for t in teams:
        seasons = ds.teams.get(str(t)) or {}
        info = seasons.get(max(seasons)) if seasons else {}
        kinds.append(isinstance(info, dict) and info.get("type") == "international")
    return sum(kinds) >= len(kinds) * 0.8


def internationals(ds):
    out = []
    for fam, eds in editions(ds).items():
        if not eds or eds[0].template.get("category") or not _is_international(ds, eds[-1]):
            continue
        name = eds[-1].template.get("name", fam)
        if name.rsplit(" ", 1)[-1][:4].isdigit():
            name = name.rsplit(" ", 1)[0]
        out.append({"family": fam, "name": name,
                    "seasons": [e.season for e in eds],
                    "teams": sorted({t for e in eds for g in e.participants.values() for ts in g.values() for t in ts})})
    return out


def edition_for(ds, family, season):
    """The family's edition for `season`, else the nearest one (its structure)."""
    eds = editions(ds).get(family) or []
    if not eds:
        return None
    exact = [e for e in eds if e.season == str(season)]
    return exact[0] if exact else min(eds, key=lambda e: abs(int(e.season) - int(season)))


def _category_country(category, stadium):
    if stadium and stadium.get("country"):
        return stadium["country"]
    return scheduler.CATEGORY_COUNTRY.get(str(category or "").lower(), "")


# ── creation ──────────────────────────────────────────────────────────────

def create(ds, setup, tuning_values, seed=None) -> Career:
    from . import cup
    ds = wrap(ds)
    seed = int(seed if seed is not None else random.randrange(1, 2 ** 31))
    if setup.get("league") and not setup.get("league_family"):          # "top_14@2024"
        edition = next(e for fam in editions(ds).values() for e in fam if e.id == setup["league"])
        setup = dict(setup, league_family=edition_family(ds, edition.id), start_season=edition.season)
    edition = edition_upto(ds, setup["league_family"], setup["start_season"])
    setup = dict(setup, start_season=str(setup["start_season"]), league_template=edition.template.get("id"))
    data = new_data(setup, seed, tuning_values)
    career = Career(data, {}, [], ds)
    rng = career.rng("create")
    season = str(setup["start_season"])
    first = int(season) - 1
    career.set_today(saturday_on_or_after(date(first, 7, 1)))
    data["league_template"] = copy.deepcopy(edition.template)
    data["name_pool"] = {"first": [], "last": []}

    team_ids = [t for g in edition.participants.values() for ts in g.values() for t in ts]
    team_names = {ds.team_name(t, season) for t in team_ids}
    for tid in team_ids:
        _add_club(career, tid, season, rng, team_names, kind="club")
    # league rating stats (youth level, retirement threshold)
    ovrs = sorted(P.best_overall(career.players[pid]) for c in career.clubs.values() for pid in c["squad"])
    q = lambda x: round(ovrs[int(len(ovrs) * x)], 1)
    data["league_ovr"] = {"p05": q(0.05), "p25": q(0.25), "median": q(0.5), "p90": q(0.9)}
    _calibrate_wages(career)
    for cid in career.clubs:
        start_club(career, cid, rng)
    cup.ensure_guests(career, rng)           # before the nations: their players are at their clubs
    if setup.get("role") in ("national", "both") and setup.get("nation"):
        _ensure_nation(career, setup["nation"], season, rng)
    for cid in career.human_ids():
        if cid in career.clubs:
            career.clubs[cid]["human"] = True
    for cid, club in career.clubs.items():
        if club["kind"] == "club":
            sponsors.fill(career, cid, rng)
    if "internationals" not in setup:
        setup["internationals"] = auto_internationals(career)
        data["setup"] = setup
    build_season(career)
    from . import board
    board.season_start(career)
    career.news(f"Welcome. Pre-season {first}-{season} starts. The summer transfer window is open.", "welcome")
    return career


def start_club(career, cid, rng):
    """A club's upgrades, pitch and first funds (its wages are known)."""
    club = career.clubs[cid]
    club["tracks"] = C.initial_tracks(club, rng)
    C.apply_tracks(club, career.T)
    club["pitch"] = {"health": 78.0 + rng.uniform(-6, 8)}
    weekly = C.running_cost_week(career, cid)
    club["finance"] = {"cash": round(weekly * career.T["starting_cash_weeks"] * (club["reputation"] / 80.0)),
                       "season": {}, "history": []}
    club["sponsors"] = []
    P.assign_roles(career, cid)


def auto_internationals(career):
    """The international competitions a career follows: the World Cup, every
    one the user's nation plays, and every one whose nations hold at least
    15 % of the league's players (they take them away on duty)."""
    ds = career.ds
    nats = {}
    total = 0
    for c in career.clubs.values():
        if c["kind"] != "club":
            continue
        for pid in c["squad"]:
            n = str(career.players[pid].base.get("nationality", "")).lower()
            nats[n] = nats.get(n, 0) + 1
            total += 1
    out = []
    for comp in internationals(ds):
        teams = set(comp["teams"])
        names = {ds.team_name(t).lower() for t in teams}
        share = sum(nats.get(n, 0) for n in names) / max(1, total)
        if comp["family"] == "world_cup" or (career.user_nation in teams) or share >= 0.15:
            out.append(comp["family"])
    return out


def edition_family(ds, edition_id):
    for fam, eds in editions(ds).items():
        if any(e.id == edition_id for e in eds):
            return fam
    return None


def _add_club(career, tid, season, rng, team_names, kind="club"):
    ds = career.ds
    tseason = ds.roster_season(tid, season)
    info = ds.team_season(tid, tseason, "")
    squad = engine.usable_squad(ds, tid, tseason, "")
    stadium_id = scheduler.home_ground(ds.stadiums, tid, info, team_names)
    stadium = ds.stadiums.get(str(stadium_id)) or {}
    rep = REP.lookup(info.get("name", tid), tseason)
    rep = float(info.get("reputation") or rep or 72.0)
    category = info.get("category", "")
    club = {"id": tid, "name": info.get("name", tid), "kind": kind, "category": category,
            "country": _category_country(category, stadium) if kind == "club" else info.get("name"),
            "data_season": tseason, "kit_season": tseason, "squad": [], "stadium_id": str(stadium_id), "reputation": rep,
            "popularity": max(10.0, min(95.0, 20 + (rep - 60) * 2.0)),
            "capacity": C.capacity_of(stadium),
            "price_scale": PRICE_SCALE.get(category, 0.7),
            "roles": {k: str(v) for k, v in (info.get("roles") or {}).items()},
            "set_plays": dict(info.get("setPlays") or {}),
            "kit_color": next(iter((info.get("kits") or {}).values()), {}).get("color", "#888888"),
            "kits": list((info.get("kits") or {}).keys()), "human": False, "titles": 0}
    club["ticket_price"] = round(career.T["ticket_reference"] * club["price_scale"], 1)
    club["cap"] = career.T["salary_cap"].get(category, career.T["salary_cap"]["default"])
    career.clubs[tid] = club
    records = ds.get_players(squad, tseason)
    if int(tseason) < int(season):          # players as they last were, up to the career's season
        for pid in squad:
            newer = ds.latest_record_upto(pid, season)
            if newer is not None and newer.get("_data_season", "") > tseason:
                records[int(pid)] = newer
    pool = career.data["name_pool"]
    for pid in squad:
        rec = records.get(int(pid))
        if rec is None:
            continue
        key = str(pid)
        if key in career.players:
            if kind == "club":
                continue            # already at another club of the world: first one keeps him
            club["squad"].append(key)
            continue
        rec = dict(rec)
        rec["_source_pid"] = key
        p = PlayerState(pid=key, team_id=tid if kind == "club" else "",
                        name=rec.get("display_name") or rec.get("last_name") or key, base=rec)
        career.players[key] = p
        P.init_player(career, p, tid if kind == "club" else None, rng)
        club["squad"].append(key)
        if kind == "club":
            if rec.get("first_name") and len(pool["first"]) < 3000:
                pool["first"].append(rec["first_name"])
            if rec.get("last_name") and len(pool["last"]) < 3000:
                pool["last"].append(rec["last_name"])
    return club


def _calibrate_wages(career, groups=None):
    """Wage factors so an average club pays payroll_share_of_cap of the cap;
    richer (higher reputation) clubs pay a little more. `groups`: lists of
    club ids counted apart (the World League's divisions)."""
    rng = career.rng("wages")
    for ids in groups or [career.league_clubs()]:
        _calibrate_group(career, [career.clubs[c] for c in ids], rng)


def _calibrate_group(career, clubs, rng):
    T = career.T
    if not clubs:
        return
    raw = {c["id"]: sum(P.raw_wage(T, career.players[pid], career.today) for pid in c["squad"]) for c in clubs}
    avg_raw = sum(raw.values()) / len(raw)
    avg_rep = sum(c["reputation"] for c in clubs) / len(clubs)
    for c in clubs:
        league_factor = c["cap"] * T["payroll_share_of_cap"] / max(1.0, avg_raw)
        c["wage_factor"] = round(league_factor * (1 + (c["reputation"] - avg_rep) / 60.0), 4)
        for pid in c["squad"]:
            p = career.players[pid]
            cc = career.cc(pid)
            cc.setdefault("contract", {"club": c["id"], "until": int(career.season)})
            cc["contract"]["wage"] = round(P.wage(career, p, c["id"]) * rng.uniform(0.85, 1.15))


def _ensure_nation(career, nid, season, rng):
    if nid in career.clubs:
        return career.clubs[nid]
    names = {career.ds.team_name(t) for t in career.clubs}
    club = _add_club(career, nid, season, rng, names, kind="nation")
    club["calls"] = list(club["squad"])
    # players of this nation outside the career's league play "abroad"
    factors = [c.get("wage_factor", 1.0) for c in career.clubs.values() if c["kind"] == "club"]
    factor = sum(factors) / len(factors) if factors else 1.0
    for pid in club["squad"]:
        c = career.cc(pid)
        if not c.get("contract"):
            p = career.players[pid]
            c["contract"] = {"club": "abroad", "until": int(career.season) + rng.randint(0, 2),
                             "wage": round(max(career.T["wage_min"], P.raw_wage(career.T, p, career.today) * factor))}
            c["abroad"] = True
    return club


# ── seasons ───────────────────────────────────────────────────────────────

def build_season(career):
    """The current season's tournaments: the league, the Champions Cup when
    the league has one, then the internationals."""
    from . import cup
    if career.mode == "world_league":
        from . import worldleague
        worldleague.build_season(career)
        return
    ds = career.ds
    season = career.season
    setup = career.data["setup"]
    league_ed = edition_upto(ds, setup["league_family"], season)
    tpl = copy.deepcopy(league_ed.template if league_ed is not None else career.data["league_template"])
    tpl["season"] = season
    tpl["name"] = f"{tpl.get('name', 'League').rsplit(' ', 1)[0]} {season_label(season)}"
    clubs = [cid for cid, c in career.clubs.items() if c["kind"] == "club"]
    rr = next(s for s in tpl["stages"] if s.get("kind", "round_robin") == "round_robin")
    gid = next(iter(rr.get("group_names") or {"A": ""}))
    league = build_tournament(career, tpl, season, {rr["id"]: {gid: sorted(clubs, key=lambda c: career.clubs[c]["name"])}},
                              humans=[career.user_club] if career.user_club else [])
    tours = [league]
    rng = career.rng("internationals", season)
    for fam in setup.get("internationals") or []:
        ed = edition_for(ds, fam, season)
        if ed is None:
            continue
        if fam == "world_cup" and ed.season != season:
            continue            # a World Cup only in its own years
        parts = copy.deepcopy(ed.participants)
        for groups in parts.values():
            for gid2, teams in groups.items():
                for nid in teams:
                    _ensure_nation(career, nid, season, rng)
        tpl2 = copy.deepcopy(ed.template)
        tpl2["season"] = season
        if ed.season != season:
            tpl2["name"] = f"{tpl2.get('name', fam).rsplit(' ', 1)[0]} {season}"
        tpl2.pop("participants", None)
        humans = [career.user_nation] if career.user_nation and any(
            career.user_nation in ts for g in parts.values() for ts in g.values()) else []
        tours.append(build_tournament(career, tpl2, season, parts, humans, international=True))
    career.tournaments = tours
    champions = cup.build(career)
    if champions is not None:
        tours.insert(1, champions)
    refresh_kits(career)
    for nid, c in career.clubs.items():
        if c["kind"] == "nation":
            refresh_nation_squad(career, nid)


def refresh_kits(career):
    """Every team wears the kits (crest, name) of its latest data season up
    to the career's season; squads are the career's own and stay."""
    ds = career.ds
    for cid, club in career.clubs.items():
        if cid not in ds.teams:
            continue
        ks = ds.kit_season(cid, career.season)
        if ks and ks != club.get("kit_season"):
            info = ds.team_season(cid, ks, "")
            club["kit_season"] = ks
            if info.get("kits"):
                club["kits"] = list(info["kits"])
                club["kit_color"] = next(iter(info["kits"].values()), {}).get("color", club.get("kit_color"))
            club["name"] = info.get("name", club["name"])
        for t in career.tournaments:
            e = t.teams.get(cid)
            if e is not None:
                e.season = club.get("kit_season") or club["data_season"]
                e.name = club["name"]


def refresh_nation_squad(career, nid):
    """A nation's squad in its tournaments = its call-ups (the user's
    choice for the user's nation, else the best eligible players)."""
    club = career.clubs[nid]
    if nid != career.user_nation or not club.get("calls"):
        club["calls"] = best_eligible(career, nid, 34)
    for t in career.tournaments:
        e = t.teams.get(nid)
        if e is not None:
            e.squad = [p for p in club["calls"] if p in career.players]


def eligible(career, nid):
    name = career.clubs[nid]["name"].lower()
    out = []
    for pid, p in career.players.items():
        if str(p.base.get("nationality", "")).lower() == name and not career.cc(pid).get("retired"):
            out.append(pid)
    return out


def best_eligible(career, nid, n):
    """The best `n` eligible players, keeping a balanced squad (forwards/backs)."""
    from app.tournament.strength import FORWARD_GROUPS, group_of
    pool = [career.players[pid] for pid in eligible(career, nid)]
    pool.sort(key=P.best_overall, reverse=True)
    fwd = [p for p in pool if group_of(P.position(p)) in FORWARD_GROUPS][: int(n * 0.55)]
    back = [p for p in pool if group_of(P.position(p)) not in FORWARD_GROUPS][: n - len(fwd)]
    return [p.pid for p in fwd + back]


def build_tournament(career, template, season, participants, humans=(), international=False) -> Tournament:
    ds = career.ds
    now = datetime.now().isoformat(timespec="seconds")
    opts = dict(template.get("default_options") or {})
    opts.update({"career_recovery": True, "injuries": True, "suspensions": True, "fatigue": True})
    t = Tournament(id=f"{template.get('id', 'tpl')}-{season}-{uuid.uuid4().hex[:6]}",
                   name=template.get("name", template.get("id")), template_id=template.get("id", ""),
                   season=str(season), seed=career.rng("t", template.get("id"), season).randrange(1, 2 ** 31),
                   template=template, options=opts, created=now, updated=now, schema_version=SCHEMA_VERSION)
    t.players = career.players
    t.components["career"] = career.id
    t.components["international"] = international
    team_ids = [tid for groups in participants.values() for teams in groups.values() for tid in teams]
    controller = 1
    for tid in team_ids:
        club = career.clubs[tid]
        human = tid in humans
        squad = list(club.get("calls") if club["kind"] == "nation" else club["squad"])
        entry = TeamEntry(team_id=tid, season=club.get("kit_season") or club["data_season"], variant="", name=club["name"], human=human,
                          controller=controller if human else 0,
                          default_roles={k: v for k, v in club.get("roles", {}).items() if v in squad},
                          set_plays=dict(club.get("set_plays") or {}), stadium_id=club.get("stadium_id", ""),
                          squad=squad)
        entry.components["reputation"] = club["reputation"]
        if human:
            controller += 1
        t.teams[tid] = entry
    engine.schedule(ds, t, participants)
    fit_dates(t, season)
    return t


def _shift_years(iso, k):
    d = date.fromisoformat(iso[:10])
    try:
        d = d.replace(year=d.year + k)
    except ValueError:                       # 29 February
        d = d.replace(year=d.year + k, day=28)
    return d.isoformat() + iso[10:]


def fit_dates(t, season):
    """A template's own dates (an edition pinned to its real calendar) moved
    by whole years so the competition starts inside the career's season
    (July of the year before to June): the Nations Championship 2026 used
    for a 2024 season plays in 2023-24, not in 2026. Order is kept."""
    dated = sorted(f.date for f in t.fixtures if f.date)
    if not dated:
        return
    first = date.fromisoformat(dated[0][:10])
    target = int(season) - (1 if first.month >= 7 else 0)
    k = target - first.year
    if k:
        for f in t.fixtures:
            if f.date:
                f.date = _shift_years(f.date, k)


def switch_club(career, new_cid):
    """You take over `new_cid` (a job offer): the human flag moves in the
    clubs and in every tournament of the season; matches already played
    stay as they were."""
    old = career.user_club
    career.data["setup"]["club"] = new_cid
    for cid, club in career.clubs.items():
        club["human"] = cid in career.human_ids()
    for t in career.tournaments:
        for tid, entry in t.teams.items():
            if tid not in (old, new_cid):
                continue
            entry.human = tid == new_cid
            entry.controller = 1 if entry.human else 0
            entry.selection = (selection.auto_select(t, tid) if entry.human else selection.ai_select(t, tid))
    if career.mode == "world_league":
        from . import worldleague
        mine = worldleague.my_division(career)
        career.tournaments.sort(key=lambda t: (t.template.get("wl_division") != mine,
                                               t.template.get("wl_division") == "cup"))
