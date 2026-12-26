"""
career/cup.py — the Champions Cup beside a European league: the best 6 clubs
of yours and the best 5 of each of the two others, four pools of four (one
match each), then quarter-finals, semi-finals and a final.

The foreign clubs are "guest" clubs of the career: squads and ratings, no
money, no board, no table of yours. Their players can be signed like anyone.
"""
from datetime import date, timedelta

from app.season import season_label
from app.tournament import custom

from . import players as P
from . import world

LEAGUES = {"Top 14": ("5002",), "Premiership": ("5004",), "Celtic": ("urc", "5005")}
OF = {"5002": "Top 14", "5004": "Premiership", "urc": "Celtic", "5005": "Celtic"}
YOURS, THEIRS = 6, 5
FINAL_STADIUM = "14"
ROUNDS = ("12-08", "12-15", "01-19", "04-05", "05-03", "05-24")      # as the real one


def plays(career):
    """Whether this career's league sends clubs to the cup."""
    return career.mode != "world_league" and career.data["setup"].get("league_family") in OF


def _foreign(career):
    """[clubs of each other league, best first] at the career's season."""
    ds, season = career.ds, career.season
    out = []
    for name, families in LEAGUES.items():
        if name == OF[career.data["setup"]["league_family"]]:
            continue
        found = [e for e in (world.edition_upto(ds, f, season) for f in families) if e is not None]
        if not found:
            continue
        ed = min(found, key=lambda e: abs(int(season) - int(e.season)))
        ids = [t for g in ed.participants.values() for ts in g.values() for t in ts]
        rated = []
        for tid in ids:
            if (career.clubs.get(tid) or {}).get("kind") == "club":
                continue
            ts = ds.roster_season(tid, season)
            info = ds.team_season(tid, ts, "") if ts else None
            if not info:
                continue
            rep = info.get("reputation") or world.REP.lookup(info.get("name", tid), ts) or 72.0
            rated.append((-float(rep), tid))
        out.append([tid for _r, tid in sorted(rated)])
    return out


def ensure_guests(career, rng):
    """The foreign clubs are in the career (kept from season to season)."""
    if not plays(career):
        return
    names = {c["name"] for c in career.clubs.values()}
    factors = [c.get("wage_factor", 1.0) for c in career.clubs.values() if c["kind"] == "club"]
    factor = sum(factors) / max(1, len(factors))
    guests = [cid for cid, c in career.clubs.items() if c["kind"] == "guest"]
    if guests:
        return
    for ids in _foreign(career):
        for tid in ids[:THEIRS]:
            club = world._add_club(career, tid, career.season, rng, names, kind="club")
            if len(club["squad"]) < 23:
                for q in club["squad"]:
                    career.players.pop(q, None)
                career.clubs.pop(tid, None)
                continue
            club.update(kind="guest", wage_factor=round(factor, 4),
                        finance={"cash": 0, "season": {}, "history": []}, sponsors=[])
            for q in club["squad"]:
                c = career.cc(q)
                c["contract"]["wage"] = round(P.wage(career, career.players[q], tid) * rng.uniform(0.85, 1.15))
            P.assign_roles(career, tid)


def summer(career, rng, templates):
    """The guests' summer: contracts renewed, squads back to size."""
    from app.tournament.strength import SLOT_POSITIONS, group_of

    from . import market
    for cid, club in career.clubs.items():
        if club["kind"] != "guest":
            continue
        for q in list(club["squad"]):
            con = career.cc(q)["contract"]
            if int(con.get("until", 0)) < int(career.season):
                con.update(until=int(career.season) + rng.randint(0, 2), wage=P.wage(career, career.players[q], cid))
        while len(club["squad"]) < 30:
            need = market.needs(career, cid)
            g = max(need, key=lambda k: need[k]) if need else rng.choice(sorted(market.NEED))
            pos = next((x for x in SLOT_POSITIONS if group_of(x) == g), "centre")
            club["squad"].append(P.youth_player(career, cid, pos, rng, templates).pid)


def qualified(career):
    """The league's six: last season's places, before that the reputations."""
    last = career.data.get("last_places") or {}
    ids = sorted(career.league_clubs(), key=lambda c: (last.get(c, 99), -career.clubs[c]["reputation"], c))
    return ids[:YOURS]


def _free_day(target, busy):
    """The Saturday (else the Wednesday) nearest `target` two days clear of
    `busy`."""
    for off in range(0, 9):
        for d in ((target + timedelta(weeks=off)), (target - timedelta(weeks=off))):
            for day in (d, d - timedelta(days=3)):
                if all(abs((day - b).days) > 2 for b in busy):
                    return day
    return target


def build(career):
    """This season's Champions Cup, or None."""
    if not plays(career):
        return None
    rng = career.rng("cup", career.season)
    mine = qualified(career)
    guests = sorted((c for c, x in career.clubs.items() if x["kind"] == "guest"),
                    key=lambda c: (-career.clubs[c]["reputation"], c))
    teams = mine + guests[:16 - len(mine)]
    if len(mine) < 4 or len(teams) < 16:
        return None
    # drawn from four hats by reputation; your league's clubs apart when they can be
    teams.sort(key=lambda c: (-career.clubs[c]["reputation"], c))
    pools = [[] for _ in range(4)]
    for hat in range(4):
        row = teams[hat * 4:hat * 4 + 4]
        rng.shuffle(row)
        for tid in row:
            free = [p for p in pools if len(p) == hat]
            home = tid in mine
            free.sort(key=lambda p: sum((x in mine) == home for x in p))
            free[0].append(tid)
    season = career.season
    heineken = int(season) <= 2014
    name = ("Heineken Cup" if heineken else "Champions Cup") + f" {season_label(season)}"
    ids = {str(s) for s in career.ds.stadiums}
    design = custom.new_design("groups", name=name, legs=1, qualify=2, start="12-08", every=7, match_type="european_cup",
                               groups=[{"name": f"Pool {'ABCD'[i]}", "teams": p} for i, p in enumerate(pools)],
                               final_stadium=FINAL_STADIUM if FINAL_STADIUM in ids else "", trophy_lift=True, season=season)
    tpl = custom.compile_template(design, tid="heineken_cup" if heineken else "european_cup")
    parts = tpl.pop("participants")["default"]
    tpl.update({"branding": "5009" if heineken else "5003", "season": season, "custom": False, "cup_money": True,
                "match_type": "european_cup"})
    t = world.build_tournament(career, tpl, season, parts,
                               humans=[career.user_club] if career.user_club in teams else [])
    _dates(career, t)
    return t


def _dates(career, t):
    """Each round on a weekend (or midweek) the league leaves free."""
    league = career.league
    busy = {date.fromisoformat(f.date[:10]) for f in league.fixtures if f.date}
    days = sorted({f.day for f in t.fixtures})
    year, before = int(career.season), None
    for day, md in zip(days, ROUNDS):
        month, dd = (int(x) for x in md.split("-"))
        target = date(year - 1 if month >= 7 else year, month, dd)
        target += timedelta(days=(5 - target.weekday()) % 7)               # a Saturday
        when = _free_day(target, busy | ({before} if before else set()))
        while before and when <= before:
            when = _free_day(when + timedelta(weeks=1), busy | {before})
        before = when
        for f in t.fixtures:
            if f.day == day:
                f.date = when.isoformat() + (f.date or "")[10:]


def post_match(career, t, f):
    """Prize money of a cup match, for the clubs of your league."""
    if not t.template.get("cup_money"):
        return
    W = career.T["cup"]
    winner = f.result.winner_id()
    for cid in (f.home, f.away):
        club = career.clubs[cid]
        if club["kind"] != "club":
            continue
        got = W["champion"] if f.final and winner == cid else W["match"]
        if winner == cid and not f.final:
            got += W["knockout_win"] if f.knockout else W["pool_win"]
        career.ledger(cid, got * club.get("price_scale", 1.0), "prize money")
