"""
career/views.py — what the career screens read: plain dicts, few numbers,
each with a word to read it by.

  home        the next match, four tiles, the to-do list, a mini table, news
  todo        what wants a decision (tab badges come from it)
  squad       the squad as rows (the team sheet is the tournament screen)
  player      one player: rating, form, contract, what can be done
  transfers   find players, your squad's contracts, offers for yours
  targets     your weak spots, three players for one of them
  club        funds and wages, the board, the academy, sponsors
  staff       your four people and who could replace them
  ground      the stands, the pitch, the bigger grounds
  hall        your own career: seasons, record, the players who played most
  season      every competition (table, fixtures), trophies, news
  nation      the national squad you pick
"""
from app.tournament import engine, simulator, standings
from app.tournament.effects import MatchContext, describe_condition, effective_stats, unavailable_reason
from app.tournament.strength import SLOT_POSITIONS, group_of, position_fit, slot_rating

from . import board, cabinet, calendar, features, goals, ground, jobs, looks, manager, market, sponsors, staff, world
from . import club as C
from . import players as P

NEWS_KINDS = {"transfer": "Transfers", "offer": "Transfers", "contract": "Squad", "morale": "Squad",
              "youth": "Squad", "retire": "Squad", "look": "Squad", "sponsor": "Club", "stadium": "Club",
              "facility": "Club", "staff": "Club", "board": "Board", "trophy": "Season", "season": "Season",
              "welcome": "Season", "league": "Season", "job": "Board"}
POSITION_GROUPS = ["prop", "hooker", "lock", "back_row", "scrum_half", "fly_half", "centre", "back_three"]
GROUP_NAMES = {"prop": "Props", "hooker": "Hookers", "lock": "Locks", "back_row": "Back row",
               "scrum_half": "Scrum halves", "fly_half": "Fly halves", "centre": "Centres",
               "back_three": "Back three"}


# ── helpers ───────────────────────────────────────────────────────────────

def name(career, tid):
    return career.clubs.get(tid, {}).get("name", tid or "TBD")


def ordinal(n):
    n = int(n)
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def money(v):
    if v is None:
        return "–"
    v = float(v)
    return f"{v / 1000:.1f}M" if abs(v) >= 1000 else f"{round(v)}k"


def fixture_row(career, t, f):
    return {"id": f.id, "tournament": t.id, "date": f.date[:10] if f.date else "", "round": f.round_name or f.label,
            "home": f.home, "away": f.away, "home_name": name(career, f.home), "away_name": name(career, f.away),
            "score": f.result.score_text() if f.result else None, "played": f.played,
            "home_points": f.result.home.points if f.result else None,
            "away_points": f.result.away.points if f.result else None,
            "mine": any(x in career.human_ids() for x in (f.home, f.away)), "knockout": f.knockout,
            "stadium": (career.ds.stadiums.get(str(f.stadium_id)) or {}).get("name", "")}


def player_brief(career, t, p, slot=None, pos=None, fixture=None, team_id=None):
    c = p.components.get("career") or {}
    ctx = MatchContext(fixture=fixture, team_id=team_id or p.team_id, position=pos or "", slot=(slot or 0) + 1)
    eff = effective_stats(t, p, ctx) if t else None
    rating = round(slot_rating(eff, pos or P.position(p), p.positions)) if eff else round(P.best_overall(p))
    reason = unavailable_reason(t, p, ctx) if t else None
    fat = (p.components.get("fatigue") or {}).get("level", 0)
    con = c.get("contract", {})
    return {"pid": p.pid, "name": p.name, "position": P.position(p), "positions": p.positions,
            "group": group_of(P.position(p)),
            "age": P.age(c, career.today), "ovr": round(P.best_overall(p)), "rating": rating,
            "potential": c.get("potential"), "form": round(c.get("form", 50)), "morale": round(c.get("morale", 60)),
            "fitness": max(0, 100 - fat), "unavailable": reason, "role": c.get("role"),
            "wage": con.get("wage", 0), "until": con.get("until"),
            "years_left": (int(con["until"]) - int(career.season)) if con.get("until") and con.get("club") else None,
            "conditions": [describe_condition(x) for x in p.conditions],
            "out_of_position": bool(pos and position_fit(p.positions, pos) < 0.9),
            "academy": bool(c.get("academy")), "caps": c.get("caps", 0),
            "listed": bool(c.get("listed")), "asked_out": bool(c.get("asked_out")),
            "nationality": p.base.get("nationality", "")}


def team_tournament(career, tid):
    for t in career.tournaments:
        if tid in t.teams and not t.finished:
            f = engine.next_human_fixture(t)
            if f and f.involves(tid):
                return t
    for t in career.tournaments:
        if tid in t.teams and not t.finished:
            return t
    return next((t for t in career.tournaments if tid in t.teams), career.league)


def form_of(career, t, tid, n=5):
    """'W'/'D'/'L' of the team's last `n` played matches in `t`, oldest first."""
    out = []
    for f in sorted((f for f in t.fixtures if f.played and f.involves(tid)), key=lambda f: (f.date or "", f.day)):
        w = f.result.winner_id()
        out.append("D" if w is None else "W" if w == tid else "L")
    return out[-n:]


def table_rows(career, t, stage=None, group=None):
    stage = stage or next((s for s in t.stages if s.kind == "round_robin"), None)
    if stage is None or not stage.groups:
        return []
    group = group or stage.groups[0]
    rows = standings.group_table(t, stage, group)
    return [{"pos": i + 1, "team": r.team_id, "name": name(career, r.team_id), "p": r.played, "w": r.won,
             "d": r.drawn, "l": r.lost, "pd": r.points_for - r.points_against, "pts": r.points,
             "mine": r.team_id in career.human_ids()} for i, r in enumerate(rows)]


def place_of(career, t, tid):
    rows = table_rows(career, t)
    return next((r["pos"] for r in rows if r["team"] == tid), None), len(rows)


# ── home ──────────────────────────────────────────────────────────────────

def match_preview(career, tid, fid):
    t = career.tournament(tid)
    f = t.fixture(fid)
    features.CURRENT[t.id] = f
    try:
        engine.prepare_fixture(t, f)
        info = calendar.pre_match(career, t, f) if not f.played else career.data["match_info"].get(f.id, {})
    finally:
        features.CURRENT.pop(t.id, None)
        t.options["injury_rate"] = t.components.get("_injury_rate_base", 1.0)
    out = fixture_row(career, t, f)
    me = next((x for x in career.human_ids() if f.involves(x)), f.home)
    p_home = simulator.win_probability(t, f)
    out.update({"competition": t.name,
                "rival": manager.is_rival_match(career, f), "goal": goals.current(career, t, f),
                "win_probability": round(p_home if me == f.home else 1 - p_home, 3),
                "forecast": (info.get("forecast") or {}).get("summary"), "condition": info.get("condition"),
                "attendance": info.get("attendance"), "capacity": info.get("capacity"), "crowd": info.get("crowd"),
                "venue": info.get("stadium") or out["stadium"],
                "home_form": form_of(career, t, f.home), "away_form": form_of(career, t, f.away)})
    return out


def home(career):
    t, f = calendar.due_human(career)
    if f is None:
        t, f = calendar.human_fixture(career)
    nxt = match_preview(career, t.id, f.id) if f is not None else None
    state = ("sacked" if career.data.get("sacked") else "season_over" if calendar.season_over(career)
             else "match" if nxt else "wait")
    out = {"date": career.data["date"], "season": career.season, "window": calendar.window(career),
           "state": state, "mode": career.mode, "next": nxt, "tiles": tiles(career), "todo": todo(career),
           "story": career.data.get("story"), "news": news(career, 3), "club": name(career, career.user_club) if career.user_club else None,
           "nation": name(career, career.user_nation) if career.user_nation else None,
           "champions": [{"competition": tt.name, "champion": name(career, tt.champion)}
                         for tt in career.tournaments if tt.champion]}
    out["mini_table"] = mini_table(career)
    if state == "season_over":
        out["headline"] = season_headline(career)
    return out


def season_headline(career):
    """"1st in Division 3 · promoted": your season in a line."""
    t = career.league if career.user_club else None
    if t is None:
        return ""
    pos, n = place_of(career, t, career.user_club)
    if not t.template.get("wl_division"):
        from .rollover import _final_places
        pos = _final_places(career).get(career.user_club, pos)     # after the play-offs
    if not pos:
        return ""
    text = f"{t.name.rsplit(' ', 1)[0]}  ·  {ordinal(pos)}"
    div = t.template.get("wl_division")
    if div:
        k = int(career.T["wl"]["promote"])
        if div != "elite" and pos <= k:
            text += "  ·  promoted"
        elif div != "d3" and pos > n - k:
            text += "  ·  relegated"
        elif div == "elite" and pos == 1:
            text += "  ·  champions"
    elif t.champion == career.user_club:
        text += "  ·  champions"
    return text


def tiles(career):
    """Four numbers, each with a caption: [{label, value, note, tone}]."""
    out = []
    cid = career.user_club
    if cid:
        club = career.clubs[cid]
        cash = club["finance"]["cash"]
        out.append({"label": "Funds", "value": money(cash), "tone": "bad" if cash < 0 else ""})
        room = C.cap_room(career, cid)
        out.append({"label": "Wage room", "value": money(room), "tone": "bad" if room < 0 else ""})
        conf = (club.get("board") or {}).get("confidence", 60)
        out.append({"label": "Job security", "value": board.security_word(conf), "meter": conf / 100.0,
                    "tone": "bad" if conf < 25 else "warn" if conf < 45 else "good"})
        pos, n = place_of(career, career.league, cid)
        if calendar.season_over(career):
            from .rollover import _final_places
            pos = _final_places(career).get(cid, pos)           # after the play-offs
        played = any(f.played for f in career.league.fixtures)
        goal = next((o for o in (club.get("board") or {}).get("objectives", []) if o["kind"] == "place"), {})
        target, div = goal.get("target"), career.league.template.get("wl_division")
        label, note = "League", f"target top {target}" if target else ""
        if div:
            from .worldleague import NAMES
            label, note = NAMES[div], goal.get("text", "")
        out.append({"label": label, "value": ordinal(pos) if played and pos else "–", "note": note,
                    "tone": ("good" if pos <= target else "warn") if played and pos and target else ""})
    if career.user_nation:
        nt = next((t for t in career.tournaments if career.user_nation in t.teams and not t.finished), None)
        if not cid:
            nat = career.clubs[career.user_nation]
            out.append({"label": "Called up", "value": str(len(nat.get("calls", [])))})
            out.append({"label": "Caps this season", "value": str(sum(
                1 for t in career.tournaments for f in t.fixtures if f.played and f.involves(career.user_nation)))})
            out.append({"label": "Next", "value": nt.name if nt else "–"})
            out.append({"label": "Trophies", "value": str(sum(1 for h in career.data["honours"]
                                                              if h.get("team") == career.user_nation and h.get("place") == "winner"))})
    return out[:4]


def zones(career, tid):
    """{"up", "down"}: how many of a World League division go up and down."""
    div = career.tournament(tid).template.get("wl_division")
    k = int(career.T["wl"]["promote"]) if div in ("elite", "d1", "d2", "d3") else 0
    return {"up": 0 if div == "elite" else k, "down": 0 if div == "d3" else k}


def mini_table(career):
    """The top 4 of your league and your row."""
    t = career.league if career.user_club else team_tournament(career, career.user_nation)
    if t is None:
        return None
    rows = table_rows(career, t)
    if not rows:
        return None
    mine = next((r for r in rows if r["mine"]), None)
    keep = rows[:4] if mine is None or mine["pos"] <= 4 else rows[:3] + [mine]
    return {"id": t.id, "name": t.name, "rows": keep, "zones": zones(career, t.id)}


def todo(career):
    """[{id, kind, text, tab, severity}]: what wants a decision."""
    out = []
    cid = career.user_club
    job = len(jobs.offers(career))
    if career.data.get("sacked"):
        out.append({"id": "sacked", "kind": "job", "text": "Sacked: choose a new club", "tab": "home",
                    "severity": "bad"})
    elif job:
        out.append({"id": "jobs", "kind": "job", "tab": "home", "severity": "info",
                    "text": f"{job} job offer{'s' if job > 1 else ''}"})
    story = career.data.get("story")
    if story:
        out.append({"id": "story", "kind": "story", "text": story["title"], "tab": "home", "severity": "warn"})
    vacant = staff.free_jobs(career)
    if vacant:
        out.append({"id": "staff", "kind": "staff", "text": f"{staff.ROLES[vacant[0]]} needed", "tab": "club",
                    "severity": "warn"})
    spots = sponsors.free(career)
    if spots:
        out.append({"id": "sponsor", "kind": "sponsor", "tab": "club", "severity": "warn",
                    "text": f"{len(spots)} free sponsor spot{'s' if len(spots) > 1 else ''}"})
    offers = career.data["market"]["offers"]
    if offers:
        out.append({"id": "offers", "kind": "offers", "tab": "transfers", "severity": "warn",
                    "text": f"{len(offers)} offer{'s' if len(offers) > 1 else ''} for your players"})
    if cid:
        squad = career.clubs[cid]["squad"]
        ending = [q for q in squad if market.ends_this_season(career, career.players[q])
                  and not career.cc(q).get("next")]
        if ending and (career.today.month <= 6 or career.today.month >= 12):
            out.append({"id": "contracts", "kind": "contracts", "tab": "transfers", "severity": "warn",
                        "text": f"{len(ending)} contract{'s' if len(ending) > 1 else ''} ending"})
        unhappy = [q for q in squad if career.cc(q).get("asked_out")]
        if unhappy:
            out.append({"id": "unhappy", "kind": "unhappy", "tab": "transfers", "severity": "info",
                        "text": f"{career.players[unhappy[0]].name} wants to leave"})
        if len(squad) < career.T["user_squad_floor"]:
            out.append({"id": "short", "kind": "short", "tab": "transfers", "severity": "warn",
                        "text": f"Squad short: {len(squad)} players"})
    return out


def news(career, n=200):
    return [{"date": x["date"], "kind": NEWS_KINDS.get(x.get("kind"), "Club"), "text": x["text"]}
            for x in career.data["inbox"][:n]]


# ── squad / player ────────────────────────────────────────────────────────

def squad(career, team_id=None):
    tid = team_id or career.user_club or career.user_nation
    club = career.clubs[tid]
    t = team_tournament(career, tid)
    f = engine.next_human_fixture(t) if t else None
    pids = club.get("calls") if club["kind"] == "nation" else club["squad"]
    rows = [player_brief(career, t, career.players[pid], fixture=f, team_id=tid) for pid in pids if pid in career.players]
    rows.sort(key=lambda r: (SLOT_POSITIONS.index(r["position"]) if r["position"] in SLOT_POSITIONS else 99, -r["ovr"]))
    return {"team": tid, "name": club["name"], "kind": club["kind"], "players": rows,
            "tournament": t.id if t else None}


def player(career, pid):
    p = career.players[pid]
    t = team_tournament(career, p.team_id) if p.team_id in career.clubs else career.league
    b = player_brief(career, t, p)
    c = career.cc(pid)
    mine = p.team_id == career.user_club
    line = c.get("season", {})
    b.update({"club": name(career, p.team_id) if p.team_id in career.clubs else
              ("abroad" if c.get("abroad") else "free agent"),
              "mine": mine, "season_line": {"apps": line.get("apps", 0), "tries": line.get("tries", 0),
                                            "tackles": line.get("tackles", 0), "motm": line.get("motm", 0)},
              "boot_deal": c.get("boot_deal"), "actions": []})
    if mine:
        b["renew"] = market.renew_terms(career, pid)
        b["actions"] = (["renew"] if b["renew"]["ok"] else []) + ["release"] + (
            [] if market.just_signed(career, pid) or c.get("next") else ["list"])
    elif career.user_club:
        b["sign"] = market.sign_terms(career, pid)
        b["next"] = market.presign_terms(career, pid)
        b["talks"] = market.talks(career, pid)
        b["actions"] = (["offer"] if b["sign"]["fee"] else ["sign"]) if b["sign"]["ok"] else []
        if b["talks"]["off"]:
            b["actions"] = []
        # less than his price can be offered with less than his price in the bank
        elif b["sign"]["fee"] and not b["sign"]["ok"] and market.sign_terms(career, pid, fee=0)["ok"]:
            b["actions"] = ["offer"]
        if b["next"]["ok"]:
            b["actions"].append("presign")
    return b


# ── transfers ─────────────────────────────────────────────────────────────

def transfers(career, position="", show="reach"):
    """show: "reach" (players you can sign now), "all", "free"."""
    cid = career.user_club
    club = career.clubs[cid]
    find = market.listing(career, position, show, limit=80)
    mine = squad(career, cid)["players"]
    return {"window": calendar.window(career), "funds": club["finance"]["cash"],
            "wage_bill": C.payroll(career, cid), "wage_limit": C.payroll(career, cid) + C.cap_room(career, cid),
            "find": find, "mine": mine, "offers": career.data["market"]["offers"], "groups": POSITION_GROUPS,
            "group_names": GROUP_NAMES}


def targets(career, group=""):
    """Your weakest positions and three targets for `group` (the worst first)."""
    spots = market.weak_spots(career)
    names = [s["group"] for s in spots]
    group = group if group in GROUP_NAMES else (names[0] if names else "prop")
    room = career.data["setup"].get("preset") == "relaxed" or C.cap_room(career, career.user_club) > 100
    return {"spots": spots, "group": group, "room": room, "groups": names + [g for g in POSITION_GROUPS if g not in names],
            "group_names": GROUP_NAMES, "targets": market.targets(career, group),
            "coming": [{"pid": p.pid, "name": p.name} for p in market.coming(career, career.user_club)]}


# ── club ──────────────────────────────────────────────────────────────────

def club_view(career):
    cid = career.user_club
    club = career.clubs[cid]
    T = career.T
    lines = C.grouped(club["finance"].get("season", {}))
    conf = (club.get("board") or {}).get("confidence", 60)
    tracks = []
    for key in ("academy",):              # the rest is your staff and your ground
        label, effect = C.TRACKS[key]
        lvl = int(club.get("tracks", {}).get(key, 0))
        building = C.track_building(club, key)
        tracks.append({"key": key, "label": label, "effect": effect, "level": lvl, "max": C.TRACK_MAX,
                       "building": building,
                       "cost": C.track_cost(T, key, lvl) if lvl < C.TRACK_MAX and not building else None,
                       "affordable": lvl < C.TRACK_MAX and not building and
                       club["finance"]["cash"] >= C.track_cost(T, key, lvl)})
    return {"funds": club["finance"]["cash"], "wage_bill": C.payroll(career, cid),
            "wage_limit": C.payroll(career, cid) + C.cap_room(career, cid),
            "security": conf, "security_word": board.security_word(conf),
            "objectives": (club.get("board") or {}).get("objectives", []),
            "money": [{"what": g, "amount": lines.get(g, 0)} for g in C.LEDGER_GROUPS if g in lines],
            "tracks": tracks,
            "sponsors": sponsors.view(career)}


# ── season ────────────────────────────────────────────────────────────────

def competitions(career):
    out = []
    for t in career.tournaments:
        tables = []
        for stage in t.stages:
            if stage.kind != "round_robin":
                continue
            for g in stage.groups:
                label = f"{stage.name} {g.name}".strip() if len(stage.groups) > 1 else ""
                tables.append({"name": label, "rows": table_rows(career, t, stage, g)})
        fixtures = [fixture_row(career, t, f) for f in t.fixtures]
        current = [x for x in fixtures if not x["played"]][:1]
        rnd = current[0]["round"] if current else (fixtures[-1]["round"] if fixtures else "")
        out.append({"id": t.id, "name": t.name, "finished": t.finished, "zones": zones(career, t.id),
                    "champion": name(career, t.champion) if t.champion else None,
                    "mine": any(x in t.teams for x in career.human_ids()),
                    "tables": tables, "fixtures": fixtures, "round": rnd})
    return out


def season(career):
    return {"competitions": competitions(career), "trophies": cabinet.view(career), "news": news(career)}


# ── nation ────────────────────────────────────────────────────────────────

def nation(career):
    nid = career.user_nation
    if not nid:
        return {"nation": None}
    club = career.clubs[nid]
    pool = [career.players[q] for q in world.eligible(career, nid)]
    pool.sort(key=P.best_overall, reverse=True)
    t = team_tournament(career, nid)
    fixtures = []
    for tt in career.tournaments:
        if tt.components.get("international"):
            fixtures += [dict(fixture_row(career, tt, f), competition=tt.name) for f in tt.fixtures if f.involves(nid)]
    return {"nation": club["name"], "id": nid, "calls": club.get("calls", []),
            "pool": [dict(player_brief(career, t, p), club=name(career, p.team_id) if p.team_id else "abroad",
                          called=p.pid in club.get("calls", [])) for p in pool[:120]],
            "fixtures": sorted(fixtures, key=lambda f: f["date"] or "")}


VIEWS = {"home": home, "todo": todo, "squad": squad, "player": player, "transfers": transfers,
         "club": club_view, "season": season, "competitions": competitions, "nation": nation,
         "cabinet": cabinet.view, "news": news, "zones": zones,
         "targets": targets, "staff": staff.view, "ground": ground.view, "grounds": ground.grounds,
         "ground_look": ground.looks_view, "offers": sponsors.offers,
         "hall": manager.hall}
