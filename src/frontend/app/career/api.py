"""
career/api.py — what the web pages read (views) and do (actions).
Everything returns plain JSON-able dicts.
"""
import copy
from datetime import timedelta

from app.ratings import GROUPS as RATING_GROUPS
from app.tournament import engine, lineups, selection, simulator, standings, stats
from app.tournament.effects import MatchContext, describe_condition, effective_stats, unavailable_reason
from app.tournament.strength import SLOT_POSITIONS, group_of, position_fit, slot_rating

from . import board, cabinet, calendar, features, looks, market, rollover, scoreline, world
from . import club as C
from . import players as P
from .model import Career

FOCUS_GROUPS = [g for g, _ in RATING_GROUPS]


# ── helpers ───────────────────────────────────────────────────────────────

def _name(career, tid):
    return career.clubs.get(tid, {}).get("name", tid or "TBD")


def _fixture_row(career, t, f):
    return {"id": f.id, "tournament": t.id, "date": f.date[:10] if f.date else "", "round": f.round_name or f.label,
            "home": f.home, "away": f.away, "home_name": _name(career, f.home), "away_name": _name(career, f.away),
            "score": f.result.score_text() if f.result else None, "played": f.played,
            "mine": any(x in career.human_ids() for x in (f.home, f.away)),
            "stadium": (career.ds.stadiums.get(str(f.stadium_id)) or {}).get("name", "")}


def _player_brief(career, t, p, slot=None, pos=None, fixture=None, team_id=None):
    c = p.components.get("career") or {}
    ctx = MatchContext(fixture=fixture, team_id=team_id or p.team_id, position=pos or "", slot=(slot or 0) + 1)
    eff = effective_stats(t, p, ctx) if t else None
    rating = round(slot_rating(eff, pos or P.position(p), p.positions)) if eff else round(P.best_overall(p))
    reason = unavailable_reason(t, p, ctx) if t else None
    fat = (p.components.get("fatigue") or {}).get("level", 0)
    return {"pid": p.pid, "name": p.name, "position": P.position(p), "positions": p.positions,
            "age": P.age(c, career.today), "ovr": round(P.best_overall(p)), "rating": rating,
            "form": round(c.get("form", 50)), "morale": round(c.get("morale", 60)), "fatigue": fat,
            "unavailable": reason, "role": c.get("role"), "potential": c.get("potential"),
            "contract": c.get("contract", {}), "focus": c.get("focus"), "retrain": c.get("retrain"),
            "fam": {k: round(v) for k, v in (c.get("fam") or {}).items()},
            "conditions": [describe_condition(x) for x in p.conditions],
            "out_of_position": bool(pos and position_fit(p.positions, pos) < 0.9),
            "academy": bool(c.get("academy")), "caps": c.get("caps", 0),
            "listed": bool(c.get("listed")), "asked_out": bool(c.get("asked_out"))}


def _team_tournament(career, tid):
    for t in career.tournaments:
        if tid in t.teams and not t.finished:
            if engine.next_human_fixture(t) and engine.next_human_fixture(t).involves(tid):
                return t
    for t in career.tournaments:
        if tid in t.teams and not t.finished:
            return t
    return next((t for t in career.tournaments if tid in t.teams), career.league)


# ── views ─────────────────────────────────────────────────────────────────

def meta(ds):
    return {"leagues": world.leagues(ds), "internationals": world.internationals(ds), "nations": ds.nations(),
            "careers": Career.list_saves()}


def home(career):
    t, f = calendar.due_human(career)
    if f is None:
        t, f = calendar.human_fixture(career)
    nxt = None
    if f is not None:
        nxt = match_preview(career, t.id, f.id, light=True)
    me = career.clubs.get(career.user_club) or {}
    return {"date": career.data["date"], "season": career.season, "window": calendar.window(career),
            "season_over": calendar.season_over(career), "sacked": career.data.get("sacked"),
            "club": me.get("name"), "nation": career.clubs.get(career.user_nation, {}).get("name"),
            "cash": me.get("finance", {}).get("cash"), "confidence": me.get("board", {}).get("confidence"),
            "popularity": me.get("popularity"), "next": nxt, "inbox": career.data["inbox"][:10],
            "history": career.data["history"][-3:], "offers": len(career.data["market"]["offers"]),
            "tournaments": [{"id": tt.id, "name": tt.name, "finished": tt.finished,
                             "champion": _name(career, tt.champion) if tt.champion else None} for tt in career.tournaments]}


def match_preview(career, tid, fid, light=False):
    t = career.tournament(tid)
    f = t.fixture(fid)
    features.CURRENT[t.id] = f
    try:
        engine.prepare_fixture(t, f)
        info = calendar.pre_match(career, t, f) if not f.played else career.data["match_info"].get(f.id, {})
    finally:
        features.CURRENT.pop(t.id, None)
        t.options["injury_rate"] = t.components.get("_injury_rate_base", 1.0)
    out = _fixture_row(career, t, f)
    out.update({"competition": t.name, "win_probability": round(simulator.win_probability(t, f), 3),
                "forecast": (info.get("forecast") or {}).get("summary"), "condition": info.get("condition"),
                "texture": info.get("texture"), "dirt": info.get("dirt"), "pitch_health": info.get("pitch_health"),
                "attendance": info.get("attendance"), "capacity": info.get("capacity"), "crowd": info.get("crowd"),
                "venue": info.get("stadium"), "rental": info.get("rental"), "knockout": f.knockout})
    if not light:
        out["sides"] = {}
        for side in ("home", "away"):
            team = getattr(f, side)
            sel = t.teams[team].selection
            pos = sel.get("positions") or SLOT_POSITIONS
            rows = []
            for i, pid in enumerate(sel.get("players", [])):
                p = t.players.get(pid)
                if p:
                    r = _player_brief(career, t, p, i, pos[i] if i < len(pos) else None, f, team)
                    r["slot"] = i + 1
                    rows.append(r)
            out["sides"][side] = {"team": team, "name": _name(career, team), "players": rows,
                                  "looks": looks.for_match(career, t, f, team)}
    return out


def squad(career, team_id=None):
    tid = team_id or career.user_club or career.user_nation
    club = career.clubs[tid]
    t = _team_tournament(career, tid)
    f = engine.next_human_fixture(t) if t else None
    entry = t.teams.get(tid) if t else None
    sel = (entry.selection if entry else {}) or {}
    pos = sel.get("positions") or SLOT_POSITIONS
    pids = club.get("calls") if club["kind"] == "nation" else club["squad"]
    rows = [_player_brief(career, t, career.players[pid], fixture=f, team_id=tid) for pid in pids if pid in career.players]
    rows.sort(key=lambda r: (SLOT_POSITIONS.index(r["position"]) if r["position"] in SLOT_POSITIONS else 99, -r["ovr"]))
    sheet = []
    for i, pid in enumerate(sel.get("players", [])[:22]):
        p = career.players.get(pid)
        if p:
            b = _player_brief(career, t, p, i, pos[i] if i < len(pos) else SLOT_POSITIONS[i], f, tid)
            b["slot"] = i + 1
            b["slot_position"] = pos[i] if i < len(pos) else SLOT_POSITIONS[i]
            sheet.append(b)
    look = looks.for_match(career, t, f, tid) if (t and f and f.involves(tid)) else None
    return {"team": tid, "name": club["name"], "kind": club["kind"], "players": rows, "sheet": sheet,
            "roles": {k: career.players[v].name for k, v in (sel.get("roles") or {}).items() if v in career.players},
            "auto": lineups.is_auto(entry) if entry else True, "tournament": t.id if t else None,
            "next": _fixture_row(career, t, f) if f else None, "intensity": career.data["setup"].get("intensity", "normal"),
            "focus_groups": FOCUS_GROUPS, "positions": P.all_positions(), "looks": look,
            "slot_positions": list(SLOT_POSITIONS)}


def player(career, pid):
    p = career.players[pid]
    t = _team_tournament(career, p.team_id) if p.team_id else career.league
    b = _player_brief(career, t, p)
    c = career.cc(pid)
    b.update({"ratings": {k: p.base.get(k) for g, keys in P.GROUPS for k in keys},
              "groups": [[g, keys] for g, keys in P.GROUPS], "history": c.get("history", []),
              "season_line": c.get("season", {}), "club": _name(career, p.team_id),
              "learnable": [q for q in P.all_positions() if P.learnable(p, q) and q not in p.positions],
              "suitability": {q: round(P.suitability(p, q), 2) for q in P.all_positions()},
              "wage_value": P.wage(career, p) if p.team_id in career.clubs else None,
              "release_fee": P.release_fee(career, p), "nationality": p.base.get("nationality"),
              "look": c.get("look"), "tattoos": c.get("tattoos", []), "boot_deal": c.get("boot_deal"),
              "mine": p.team_id == career.user_club})
    if p.team_id != career.user_club:
        lo, hi = market.displayed(career, p)
        b["ovr_range"] = [lo, hi]
        if pid not in career.data["market"]["scouted"]:
            b["ratings"] = None
            b["potential"] = None
    return b


def competition(career):
    out = []
    for t in career.tournaments:
        tables = []
        for stage in t.stages:
            if stage.kind != "round_robin":
                continue
            for g in stage.groups:
                rows = standings.group_table(t, stage, g)
                tables.append({"name": f"{stage.name} {g.name}".strip(), "rows": [
                    {"team": r.team_id, "name": _name(career, r.team_id), "p": r.played, "w": r.won, "d": r.drawn,
                     "l": r.lost, "pf": r.points_for, "pa": r.points_against, "bp": r.try_bonus + r.losing_bonus,
                     "pts": r.points, "mine": r.team_id in career.human_ids()} for r in rows]})
        out.append({"id": t.id, "name": t.name, "finished": t.finished, "champion": _name(career, t.champion) if t.champion else None,
                    "tables": tables, "fixtures": [_fixture_row(career, t, f) for f in t.fixtures]})
    return {"tournaments": out}


def stats_view(career):
    out = []
    for t in career.tournaments:
        boards = {}
        for key, label in stats.LEADERBOARDS.items():
            boards[label] = [[t.player_name(pid), _name(career, t.players[pid].team_id) if pid in t.players else "", v]
                             for pid, v in stats.leaders(t, key, 10)]
        out.append({"name": t.name, "boards": boards})
    return {"tournaments": out}


def finance(career):
    cid = career.user_club
    club = career.clubs[cid]
    return {"cash": club["finance"]["cash"], "season": club["finance"].get("season", {}),
            "history": club["finance"].get("history", []), "payroll": C.payroll(career, cid),
            "cap": club["cap"], "cap_room": C.cap_room(career, cid), "staff_cost": C.staff_cost(club),
            "weekly_cost": round(C.running_cost_week(career, cid), 1), "board": club.get("board"),
            "ledger": career.data["ledger"][:80], "league": [
                {"name": c["name"], "cash": c["finance"]["cash"], "payroll": C.payroll(career, k), "reputation": c["reputation"],
                 "popularity": round(c["popularity"], 1)} for k, c in career.clubs.items() if c["kind"] == "club"]}


def market_view(career, position="", max_age=99, kind="all", text=""):
    return {"window": calendar.window(career), "rows": market.listing(career, position, int(max_age or 99), kind, text),
            "offers": career.data["market"]["offers"], "cap_room": C.cap_room(career, career.user_club),
            "cash": career.clubs[career.user_club]["finance"]["cash"], "positions": P.all_positions()}


def staff_view(career):
    club = career.clubs[career.user_club]
    return {"staff": [dict(s, role_name=C.STAFF_ROLES[r], effect=C.STAFF_EFFECT[r], key=r)
                      for r, s in club["staff"].items()],
            "pool": [dict(s, role_name=C.STAFF_ROLES[s["role"]]) for s in career.data["staff_pool"]],
            "league": {c["name"]: {r: s["skill"] for r, s in c["staff"].items()} for c in career.clubs.values()
                       if c["kind"] == "club"}}


def stadium_view(career):
    cid = career.user_club
    club = career.clubs[cid]
    T = career.T
    st = career.ds.stadiums.get(club["stadium_id"]) or {}
    homes = []
    league = career.league
    for f in league.fixtures:
        if f.home == cid and not f.played and f.date:
            weeks = (calendar._fdate(f) - career.today).days // 7
            homes.append(dict(_fixture_row(career, league, f), weeks=weeks,
                              bookable=weeks >= T["rental_booking_weeks"],
                              rental=career.data["rentals"].get(f.id)))
    venues = sorted(({"id": sid, "name": s.get("name"), "country": s.get("country"), "capacity": C.capacity_of(s)}
                     for sid, s in career.ds.stadiums.items() if C.capacity_of(s) > club["capacity"] * 1.2),
                    key=lambda v: (v["country"] != club.get("country"), -v["capacity"]))
    played = [dict(v, id=k) for k, v in career.data["match_info"].items() if v.get("home_club") == cid
              and v.get("attendance") is not None and career.find_fixture(k)[1] is not None
              and career.find_fixture(k)[1].played]
    fac = []
    for key, (label, maxlvl, effect) in C.FACILITIES.items():
        lvl = club["facilities"].get(key, 0)
        building = any(j["key"] == key for j in club["facilities"].get("building", []))
        fac.append({"key": key, "label": label, "level": lvl, "max": maxlvl, "effect": effect,
                    "cost": C.facility_cost(T, key, lvl) if lvl < maxlvl else None, "building": building})
    return {"stadium": st.get("name", club["stadium_id"]), "capacity": club["capacity"], "country": club.get("country"),
            "ticket_price": club["ticket_price"], "reference_price": round(T["ticket_reference"] * club["price_scale"], 1),
            "popularity": round(club["popularity"], 1), "pitch": club.get("pitch"), "surface": C.surface(club),
            "facilities": fac, "home_fixtures": homes, "venues": venues[:25], "played": played[-20:],
            "rental_count": career.data.get("rental_count", 0), "booking_weeks": T["rental_booking_weeks"],
            "budget": (club.get("board") or {}).get("budget"), "spent": (club.get("board") or {}).get("spent"),
            "dressing": {"pads": club.get("dress_pads", "stock"), "posts": club.get("dress_posts", "stock"),
                         "stripes": "groundsman level " + str(C.skill(club, "groundsman")),
                         "crowd_colours": club["popularity"] >= 55}}


def sponsors_view(career):
    club = career.clubs[career.user_club]
    return {"current": club.get("sponsors", []), "offers": career.data["sponsor_offers"],
            "prestige": round(C.prestige(career, club), 1), "slots": C.SLOT_SURFACE}


def international_view(career):
    nid = career.user_nation
    if not nid:
        return {"nation": None}
    club = career.clubs[nid]
    pool = [career.players[q] for q in world.eligible(career, nid)]
    pool.sort(key=P.best_overall, reverse=True)
    fixtures = []
    for t in career.tournaments:
        if t.components.get("international"):
            fixtures += [_fixture_row(career, t, f) for f in t.fixtures if f.involves(nid)]
    t = _team_tournament(career, nid)
    return {"nation": club["name"], "id": nid, "calls": club.get("calls", []),
            "pool": [dict(_player_brief(career, t, p), club=_name(career, p.team_id) if p.team_id else "abroad",
                          called=p.pid in club.get("calls", [])) for p in pool[:120]],
            "fixtures": fixtures}


def history_view(career):
    return {"history": career.data["history"]}


# ── actions ───────────────────────────────────────────────────────────────

def act(career, name, args):
    fn = ACTIONS.get(name)
    if fn is None:
        return {"ok": False, "text": f"unknown action {name}"}
    with career.lock:
        out = fn(career, **(args or {}))
        career.save()
    return out if isinstance(out, dict) else {"ok": True, "result": out}


def a_advance(career):
    r = calendar.advance(career)
    return {"ok": True, **r}


def a_week(career):
    return {"ok": True, **calendar.advance_week(career)}


def _human_due(career, fixture=None):
    for t in career.tournaments:
        f = engine.next_human_fixture(t)
        if f is not None and (fixture is None or f.id == fixture):
            return t, f
    return None, None


def a_sim_match(career, fixture=None):
    t, f = _human_due(career, fixture)
    if f is None:
        return {"ok": False, "text": "No match of yours is due."}
    calendar.simulate_fixture(career, t, f)
    calendar.finish_day(career, t)
    return {"ok": True, "score": f.result.score_text(), "fixture": f.id}


def a_sim_season(career):
    r = calendar.advance(career, include_human=True)
    return {"ok": True, **r}


def a_draft(career, fixture, home, away):
    t, f = career.find_fixture(fixture)
    engine.prepare_fixture(t, f)
    d = scoreline.draft(t, f, int(home), int(away), career.rng("draft", fixture, home, away))
    names = {}
    for side in ("home", "away"):
        team = getattr(f, side)
        names[side] = [{"pid": pid, "name": t.players[pid].name, "slot": i + 1}
                       for i, pid in enumerate(t.teams[team].selection.get("players", []))]
    return {"ok": True, "draft": d, "players": names, "knockout": f.knockout}


def a_submit(career, fixture, home_events, away_events, winner=None):
    t, f = career.find_fixture(fixture)
    if f.played:
        return {"ok": False, "text": "Already played."}
    calendar.record_manual(career, t, f, home_events, away_events, winner)
    calendar.finish_day(career, t)
    return {"ok": True, "score": f.result.score_text()}


def a_next_season(career):
    if not calendar.season_over(career):
        return {"ok": False, "text": "The season isn't over."}
    career.archive_season()
    summary = rollover.run(career)
    return {"ok": True, "summary": summary}


def _entry(career, team):
    t = _team_tournament(career, team)
    return t, t.teams[team]


def a_select(career, team, players):
    t, entry = _entry(career, team)
    players = [p for p in players if p in t.players][:22]
    if len(players) < 22:
        return {"ok": False, "text": "22 players needed."}
    sel = {"players": players, "positions": list(SLOT_POSITIONS), "set_plays": dict(entry.set_plays),
           "roles": selection.pick_roles(t, team, players, (entry.selection or {}).get("roles")), "manual": True}
    entry.selection = sel
    lineups.set_default(entry, sel)
    for other in career.tournaments:          # same default in the season's other competitions
        if other is not t and team in other.teams:
            lineups.set_default(other.teams[team], sel)
    return {"ok": True}


def a_auto(career, team, on=True):
    for t in career.tournaments:
        if team in t.teams:
            e = t.teams[team]
            lineups.set_auto(e, bool(on))
            if on:
                e.selection = selection.auto_select(t, team)
    return {"ok": True}


def a_focus(career, pid, group=None):
    career.cc(pid)["focus"] = group or None
    return {"ok": True}


def a_retrain(career, pid, position=None):
    p = career.players[pid]
    if position and not P.learnable(p, position):
        return {"ok": False, "text": "He can't learn that position."}
    career.cc(pid)["retrain"] = position or None
    return {"ok": True}


def a_main_position(career, pid, position):
    ok = P.make_main_position(career, career.players[pid], position)
    return {"ok": ok, "text": "" if ok else "Familiarity must reach 95."}


def a_role(career, pid, role):
    c = career.cc(pid)
    c["role"], c["role_promised"] = role, True
    return {"ok": True}


def a_intensity(career, value):
    career.data["setup"]["intensity"] = value
    return {"ok": True}


def a_bid(career, pid, fee=0, wage=0, years=2, role="first"):
    return market.bid(career, pid, int(fee), int(wage), int(years), role)


def a_renew(career, pid, wage, years=2, role="first"):
    return market.renew(career, pid, int(wage), int(years), role)


def a_release(career, pid):
    return market.release(career, pid)


def a_list(career, pid, on=True):
    return market.set_listed(career, pid, on)


def a_offer(career, offer, accept):
    return market.respond(career, offer, bool(accept))


def a_scout(career, pid):
    return market.scout(career, pid)


def a_hire(career, staff_id):
    club = career.clubs[career.user_club]
    s = next((x for x in career.data["staff_pool"] if x["id"] == staff_id), None)
    if s is None:
        return {"ok": False, "text": "Gone."}
    old = club["staff"].get(s["role"])
    if old:
        pay = round(old["wage"] * 0.5)
        career.ledger(career.user_club, -pay, "staff pay-offs")
    career.data["staff_pool"].remove(s)
    s = dict(s, until=int(career.season) + 1)
    club["staff"][s["role"]] = s
    career.news(f"{s['name']} joins as {C.STAFF_ROLES[s['role']]} (skill {s['skill']}, {s['wage']}k).", "staff",
                [career.user_club])
    return {"ok": True}


def a_build(career, key):
    T = career.T
    club = career.clubs[career.user_club]
    f = club["facilities"]
    label, maxlvl, _ = C.FACILITIES[key]
    lvl = f.get(key, 0)
    if lvl >= maxlvl or any(j["key"] == key for j in f.get("building", [])):
        return {"ok": False, "text": "Not available."}
    cost = C.facility_cost(T, key, lvl)
    if club["finance"]["cash"] < cost:
        return {"ok": False, "text": "Not enough cash."}
    career.ledger(career.user_club, -cost, "facilities")
    board.spend(career, career.user_club, "infrastructure", cost)
    f["spent"] = f.get("spent", 0) + cost
    if key in ("expansion", "hybrid", "synthetic", "heating"):
        f.setdefault("building", []).append({"key": key, "ready": int(career.season) + 1})
        text = f"{label}: works start, ready next season."
    else:
        f[key] = lvl + 1
        text = f"{label} built."
    career.news(text, "facility", [career.user_club])
    return {"ok": True, "text": text}


def a_price(career, price):
    club = career.clubs[career.user_club]
    old = club["ticket_price"]
    club["ticket_price"] = max(1.0, float(price))
    ref = career.T["ticket_reference"] * club["price_scale"]
    if club["ticket_price"] > ref * 1.4 and club["ticket_price"] > old:
        club["popularity"] = max(5, club["popularity"] + career.T["popularity_price_gouge"] * 5)
        career.news("Fans protest at the ticket price rise.", "stadium", [career.user_club])
    return {"ok": True}


def a_rental_forecast(career, fixture, stadium, price):
    t, f = career.find_fixture(fixture)
    club = career.clubs[career.user_club]
    return {"ok": True, "forecast": C.rental_forecast(career, club, f, t, stadium, float(price))}


def a_rent(career, fixture, stadium, price):
    t, f = career.find_fixture(fixture)
    club = career.clubs[career.user_club]
    weeks = (calendar._fdate(f) - career.today).days // 7
    if weeks < career.T["rental_booking_weeks"]:
        return {"ok": False, "text": f"Too late: book at least {career.T['rental_booking_weeks']} weeks ahead."}
    fc = C.rental_forecast(career, club, f, t, stadium, float(price))
    deposit = fc["deposit"]
    career.ledger(career.user_club, -deposit, "venue rental")
    board.spend(career, career.user_club, "infrastructure", fc["fee"])
    career.data["rentals"][f.id] = {"stadium_id": str(stadium), "stadium": fc["stadium"], "capacity": fc["capacity"],
                                    "fee": fc["fee"], "price": float(price), "same_country": fc["same_country"],
                                    "status": "booked", "forecast": fc, "presale_boost": 0.0, "pushes": 0,
                                    "booked": career.data["date"]}
    career.news(f"{fc['stadium']} booked for {_name(career, f.away)} (deposit {deposit}k).", "stadium", [career.user_club])
    return {"ok": True}


def a_rent_cancel(career, fixture):
    b = career.data["rentals"].pop(fixture, None)
    if b:
        career.news(f"Rental at {b['stadium']} cancelled: the deposit is lost.", "stadium", [career.user_club])
    return {"ok": True}


def a_marketing(career, fixture):
    b = career.data["rentals"].get(fixture)
    if not b:
        return {"ok": False, "text": "No rental."}
    T = career.T
    career.ledger(career.user_club, -T["marketing_step"], "marketing")
    b["presale_boost"] += T["marketing_effect"] * (0.5 ** b["pushes"])
    b["pushes"] += 1
    return {"ok": True, "text": f"Demand +{round(b['presale_boost'] * 100)}% so far."}


def a_sponsor(career, offer, accept=True):
    o = next((x for x in career.data["sponsor_offers"] if x["id"] == offer), None)
    if o is None:
        return {"ok": False, "text": "Gone."}
    career.data["sponsor_offers"].remove(o)
    if not accept:
        return {"ok": True}
    club = career.clubs[career.user_club]
    old = [s for s in club["sponsors"] if s["slot"] == o["slot"]]
    if old:
        return {"ok": False, "text": f"The {o['slot']} slot is taken until {old[0].get('until')}."}
    o["until"] = int(career.season) + o["years"] - 1
    club["sponsors"].append(o)
    career.news(f"{o['name']} sponsor the {o['slot'].replace('_', ' ')} ({o['fixed']}k a season + {o['bonus']['label']}).",
                "sponsor", [career.user_club])
    return {"ok": True}


def a_calls(career, players=None, auto=False):
    nid = career.user_nation
    club = career.clubs[nid]
    club["calls"] = world.best_eligible(career, nid, 34) if auto or not players else list(players)
    world.refresh_nation_squad(career, nid)
    features.rebuild_duty(career)
    for t in career.tournaments:
        if nid in t.teams:
            t.teams[nid].selection = selection.auto_select(t, nid)
    return {"ok": True}


def a_uniform(career, value):
    career.data["setup"]["uniform"] = value
    return {"ok": True}


ACTIONS = {
    "advance": a_advance, "week": a_week, "sim_match": a_sim_match, "sim_season": a_sim_season,
    "draft": a_draft, "submit": a_submit, "next_season": a_next_season, "select": a_select, "auto": a_auto,
    "focus": a_focus, "retrain": a_retrain, "main_position": a_main_position, "role": a_role,
    "intensity": a_intensity, "bid": a_bid, "renew": a_renew, "release": a_release, "list": a_list,
    "offer": a_offer, "scout": a_scout, "hire": a_hire, "build": a_build, "price": a_price,
    "rental_forecast": a_rental_forecast, "rent": a_rent, "rent_cancel": a_rent_cancel, "marketing": a_marketing,
    "sponsor": a_sponsor, "calls": a_calls, "uniform": a_uniform,
}

VIEWS = {
    "home": home, "squad": squad, "competition": competition, "stats": stats_view, "finance": finance,
    "market": market_view, "staff": staff_view, "stadium": stadium_view, "sponsors": sponsors_view,
    "cabinet": cabinet.view, "international": international_view, "history": history_view,
    "inbox": lambda career: {"inbox": career.data["inbox"]},
    "board": lambda career: {"board": career.clubs.get(career.user_club, {}).get("board"),
                             "history": career.data["history"]},
}
