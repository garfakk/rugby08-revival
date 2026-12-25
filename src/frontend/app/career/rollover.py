"""
career/rollover.py — from one season to the next.

Order: money (distribution, prizes) -> board review -> progression (and the
real-data anchor for AI players) -> contracts -> retirements -> youth
intake -> stadium works -> sponsors -> reputation, popularity, ticket
prices -> AI investment -> next season's tournaments.
"""
from datetime import date

from app.tournament import standings

from . import board, cup, ground, jobs, manager, market, sponsors, staff
from . import club as C
from . import players as P
from . import world
from .model import saturday_on_or_after

BOOT_BRANDS = ["Vertex", "Kestrel", "Strider", "Apex Stud", "Onyx"]
TATTOO_MOMENTS = {"title": "trophy and date", "first_cap": "national crest", "100": "roman numeral C"}


def league_table(career):
    t = career.league
    stage = t.stages[0]
    return standings.group_table(t, stage, stage.groups[0])


def _final_places(career):
    """Club id -> final place (play-off results first, then the table; a World
    League club's: in its division)."""
    if career.mode == "world_league":
        from . import worldleague as WL
        return {cid: i + 1 for d in WL.DIVISIONS for i, cid in enumerate(WL.places(career, d))}
    t = career.league
    tab = [r.team_id for r in league_table(career)]
    order = []
    if t.champion:
        order.append(t.champion)
        final = next((f for f in t.fixtures if f.final and f.result), None)
        if final:
            order.append(final.result.loser_id())
    for tid in tab:
        if tid not in order:
            order.append(tid)
    return {tid: i + 1 for i, tid in enumerate(order)}


def _relaxed_renewals(career, season):
    """Relaxed board: the club's staff renew the first-team players whose
    contract ends (31 or younger, better than the squad's median), for two
    seasons at their asking wage."""
    club = career.clubs[career.user_club]
    squad = [career.players[q] for q in club["squad"]]
    if not squad:
        return
    ovrs = sorted(P.best_overall(p) for p in squad)
    median = ovrs[len(ovrs) // 2]
    renewed = []
    for p in squad:
        c = career.cc(p.pid)
        con = c.get("contract") or {}
        if int(con.get("until") or 9999) > int(season) or P.age(c, career.today) > 31 or P.best_overall(p) < median:
            continue
        con.update(until=int(season) + 2, wage=P.asking_wage(career, p, career.user_club))
        c["contract"] = con
        renewed.append(p.name)
    if renewed:
        career.news(f"The club renewed: {', '.join(renewed)} (two seasons).", "contract", [career.user_club])


def run(career):
    T = career.T
    rng = career.rng("rollover", career.season)
    season = career.season
    places = _final_places(career)
    size = {cid: len(career.peers(cid)) for cid in places}
    n = size.get(career.user_club, len(places))
    expected = {cid: board.expected_place(career, cid) for cid in places}
    wl = career.mode == "world_league"
    if wl:
        from . import worldleague
    summary = {"mode": career.mode, "season": season, "places": {career.clubs[k]["name"]: v for k, v in places.items()},
               "champion": career.clubs.get(career.league.champion, {}).get("name")}
    summary["won"] = [t.name for t in career.tournaments if t.champion and t.champion in career.human_ids()]
    # money
    for cid, place in places.items():
        club = career.clubs[cid]
        share = T["wl"]["prize_share"][worldleague.division_of(career, cid)] if wl else 1.0
        # broadcast and the sponsors' fixed fees are paid monthly (calendar.week_tick)
        career.ledger(cid, T["merit_per_place"] * (size[cid] - place) * share, "league merit")
        prize = T["title_prize"] if place == 1 else T["final_prize"] if place == 2 else T["semi_prize"] if place <= 4 else 0
        if prize:
            career.ledger(cid, prize * share, "prize money")
        for s in club.get("sponsors", []):
            b = s.get("bonus") or {}
            if b.get("kind") == "top6" and place <= 6:
                career.ledger(cid, b["amount"], "sponsor bonus")
    # board
    review = None
    if career.user_club:
        review = board.season_review(career, career.user_club, places.get(career.user_club, n))
        summary["board"] = review
    if wl:
        worldleague.move_clubs(career, summary)
    if review:
        review["confidence"] = career.clubs[career.user_club]["board"]["confidence"]
        review["sacked"] = review["sacked"] or (career.sackable and review["confidence"] < T["board_sack"])
        if review["sacked"]:
            jobs.sack(career)
    # finance history
    for cid, club in career.clubs.items():
        if club["kind"] == "club":
            fin = club["finance"]
            fin.setdefault("history", []).append({"season": season, "cash": fin["cash"], "lines": fin.get("season", {})})
            if cid == career.user_club:
                summary["money"] = {"cash": round(fin["cash"]), "lines": C.grouped(fin.get("season", {}))}
            fin["season"] = {}
    # milestones -> tattoos / boot deals (the user's players)
    for pid in (career.clubs[career.user_club]["squad"] if career.user_club else []):
        c = career.cc(pid)
        if career.league.champion == career.user_club and rng.random() < 0.15:
            c.setdefault("tattoos", []).append(f"{TATTOO_MOMENTS['title']} ({season})")
        if c.get("caps") and not c.get("capped_before") and rng.random() < 0.3:
            c.setdefault("tattoos", []).append(TATTOO_MOMENTS["first_cap"])
        if c.get("caps"):
            c["capped_before"] = True
    changes = progress_all(career, rng, season)
    if career.user_club:
        mine = sorted(((changes.get(q, 0), career.players[q].name) for q in career.clubs[career.user_club]["squad"]),
                      reverse=True)
        summary["progress_top"] = mine[:5]
        summary["progress_bottom"] = mine[-5:]
    # next season starts
    career.data["season"] = str(int(season) + 1)
    career.data["season_index"] += 1
    career.set_today(saturday_on_or_after(date(int(season), 7, 1)))
    if career.user_club and career.data["setup"].get("preset") == "relaxed":
        _relaxed_renewals(career, season)
    leavers = market.expire_contracts(career, rng, season)
    summary["leavers"] = list(leavers or [])
    if leavers:
        career.news(f"Contracts ended, leaving: {', '.join(leavers)}.", "contract", [career.user_club])
    retired = retire_all(career, rng)
    summary["retired"] = retired
    if retired:
        career.news(f"Retiring: {', '.join(retired)}.", "retire", [career.user_club])
    # youth intake (+ boot deals for the user's stars)
    templates = [dict(career.players[q].base) for c in career.clubs.values() if c["kind"] == "club"
                 for q in c["squad"][:40]]
    for cid, club in career.clubs.items():
        if club["kind"] != "club":
            continue
        k = T["youth_intake"] + (club.get("facilities") or {}).get("academy", 0) + (C.skill(club, "academy") - 10) // 4
        need = market.needs(career, cid)
        groups = sorted(need, key=lambda g: -need[g]) or ["back_row", "centre", "prop"]
        from app.tournament.strength import SLOT_POSITIONS, group_of
        names = []
        for i in range(max(1, k)):
            g = groups[i % len(groups)]
            pos = next(p for p in SLOT_POSITIONS if group_of(p) == g)
            yp = P.youth_player(career, cid, pos, rng, templates)
            c = career.cc(yp.pid)
            c["potential"] = round(min(97, c["potential"] + 0.4 * (C.skill(club, "academy") - 10)
                                       + 2 * (club.get("facilities") or {}).get("academy", 0)
                                       + staff.perk_value(career, cid, "youth")))
            club["squad"].append(yp.pid)
            names.append(f"{yp.name} ({pos.replace('_', ' ')})")
        if cid == career.user_club:
            summary["youth"] = names
            career.news(f"Academy graduates: {', '.join(names)}.", "youth", [cid])
        while cid != career.user_club and len(club["squad"]) > T["squad_max"]:
            worst = min((career.players[q] for q in club["squad"]),
                        key=lambda p: (P.best_overall(p), -P.age(career.cc(p.pid), career.today)))
            market.move_player(career, worst.pid, None)
    if career.user_club:
        squad = sorted((career.players[q] for q in career.clubs[career.user_club]["squad"]), key=P.best_overall,
                       reverse=True)
        for p in squad[:2]:
            c = career.cc(p.pid)
            if not c.get("boot_deal"):
                c["boot_deal"] = rng.choice(BOOT_BRANDS)
                c["morale"] = min(100, c.get("morale", 60) + 5)
                career.news(f"{p.name} signs a boot deal with {c['boot_deal']}.", "look", [career.user_club], p.pid)
    # stadium works finished over the summer
    for cid, club in career.clubs.items():
        if club["kind"] == "club":
            C.finish_works(career, cid)
    ground.season_start(career)
    cup.summer(career, rng, templates)
    # sponsors
    for cid, club in career.clubs.items():
        if club["kind"] != "club":
            continue
        left = sponsors.season_start(career, cid, rng, places.get(cid, 1) > size.get(cid, n) - 2)
        if left:
            summary["sponsors_left"] = left
        C.auto_price(career, club)
        # reputation follows results, popularity drifts back
        exp = expected.get(cid, 0)
        club["reputation"] = round(max(55, min(95, club["reputation"] + (exp - places.get(cid, exp)) * 0.35)), 1)
        club["popularity"] = round(club["popularity"] + (20 + (club["reputation"] - 60) * 2.0 - club["popularity"]) * 0.2, 1)
    for cid, club in career.clubs.items():
        if club["kind"] != "club":
            continue
        if cid == career.user_club:                   # players know what a rich club can pay
            if club["finance"]["cash"] > C.payroll(career, cid):
                club["wage_factor"] = round(club["wage_factor"] * (1 + 2 * T["ai_wage_adjust"]), 4)
            continue
        pay = max(1.0, C.payroll(career, cid))
        if club["finance"]["cash"] > pay * 0.5:
            club["wage_factor"] = round(club["wage_factor"] * (1 + T["ai_wage_adjust"]), 4)
        elif club["finance"]["cash"] < 0:
            club["wage_factor"] = round(club["wage_factor"] * (1 - T["ai_wage_adjust"]), 4)
        if club["finance"]["cash"] < -1000:
            career.ledger(cid, -club["finance"]["cash"], "owner top-up")
        # a rich AI club invests in its weakest track
        key = min(C.TRACKS, key=lambda k: club["tracks"].get(k, 0))
        lvl = club["tracks"].get(key, 0)
        if lvl < C.TRACK_MAX and club["finance"]["cash"] > C.track_cost(T, key, lvl) * 3:
            C.upgrade_track(career, cid, key)
        guard = 0
        while len(club["squad"]) < T["squad_min"] and guard < 20:
            guard += 1
            if not market.ai_sign(career, cid, rng, force=True):
                break
        # nobody left to sign: the academy's best step up
        from app.tournament.strength import SLOT_POSITIONS, group_of
        while len(club["squad"]) < T["squad_min"]:
            need = market.needs(career, cid)
            g = max(need, key=lambda k: need[k]) if need else rng.choice(sorted(market.NEED))
            pos = next((q for q in SLOT_POSITIONS if group_of(q) == g), "centre")
            yp = P.youth_player(career, cid, pos, rng, templates)
            club["squad"].append(yp.pid)
    if wl and career.data["setup"].get("star_draft", True):
        worldleague.star_moves(career, T["wl"]["summer_gap"], yours=False)
    if career.user_club:
        me = career.clubs[career.user_club]
        floor = T.get("user_squad_floor", 28)
        if len(me["squad"]) < floor:
            from app.tournament.strength import SLOT_POSITIONS, group_of
            promoted = []
            while len(me["squad"]) < floor:
                need = market.needs(career, career.user_club)
                g = max(need, key=lambda k: need[k]) if need else rng.choice(sorted(market.NEED))
                pos = next((q for q in SLOT_POSITIONS if group_of(q) == g), "centre")
                yp = P.youth_player(career, career.user_club, pos, rng, templates)
                me["squad"].append(yp.pid)
                promoted.append(yp.name)
            career.news(f"Academy players step up to fill the squad: {', '.join(promoted)}.", "youth",
                        [career.user_club])
    for cid in list(career.clubs):
        if career.clubs[cid]["kind"] == "club":
            P.assign_roles(career, cid)
    # archive + next season
    if wl:
        worldleague.refresh_lines(career)
    summary["user_place"] = places.get(career.user_club) if career.user_club else None
    summary["user_cash"] = career.clubs[career.user_club]["finance"]["cash"] if career.user_club else None
    summary["league_avg_ovr"] = round(sum(P.best_overall(career.players[q]) for c in career.clubs.values()
                                          if c["kind"] == "club" for q in c["squad"]) /
                                      max(1, sum(len(c["squad"]) for c in career.clubs.values() if c["kind"] == "club")), 2)
    career.data["last_places"] = places
    if not career.user_club:
        summary["user_place"] = None
    summary["league"] = career.league.name.rsplit(" ", 1)[0]
    manager.season_ended(career, summary)
    career.data["history"].append(summary)
    career.data["finished_season"] = False
    career.data["match_info"] = {}
    career.data["closed"] = []
    career.data["goal"] = career.data["bet"] = None
    career.data["rested"] = {}
    staff.season_start(career)
    C.rich_season(career)
    if cup.plays(career):
        cup.ensure_guests(career, rng)
    world.build_season(career)
    from .features import rebuild_duty
    rebuild_duty(career)
    board.season_start(career)
    career.news(f"Season {int(career.season) - 1}-{career.season}: pre-season starts. Transfer window open.", "season")
    return summary


def progress_all(career, rng, season):
    """A season of development for everyone (AI players pulled toward the
    real next season when the data has it). Returns {pid: overall change}."""
    T = career.T
    changes = {}
    for pid, p in career.players.items():
        c = p.components.get("career")
        if not c or c.get("retired"):
            continue
        club = career.clubs.get(p.team_id) or {}
        before = P.best_overall(p)
        P.progress_player(career, p, rng, club.get("staff"), club.get("facilities"))
        for pos, fam in list((c.get("fam") or {}).items()):
            if fam >= 95 and pos != P.position(p) and (c.get("season") or {}).get("starts", 0) >= 8:
                P.make_main_position(career, p, pos)      # he has become a player of that position
        if p.team_id != career.user_club:
            nxt = career.ds.record(p.base.get("_source_pid", pid), str(int(season) + 1), exact=True)
            if nxt and T["anchor_blend"] > 0:
                P.blend_toward(p, nxt, T["anchor_blend"])
        changes[pid] = round(P.best_overall(p) - before, 1)
        c.setdefault("history", []).append({"season": season, "ovr": round(before, 1), **c.get("season", {})})
        del c["history"][:-10]
        c["season"] = P.new_season_line()
        c["form"] = 50
        c["morale"] = round(50 + (c.get("morale", 60) - 50) * 0.5 + 5, 1)
        f = p.components.get("fatigue")
        if f:
            f["level"] = 0
    return changes


def retire_all(career, rng):
    """Who retires this summer; returns the user's club's retirees' names."""
    retired = []
    for pid, p in list(career.players.items()):
        c = p.components.get("career")
        if not c or c.get("retired"):
            continue
        if P.wants_to_retire(career, p, rng):
            if p.team_id == career.user_club:
                retired.append(p.name)
            market.move_player(career, pid, "retired")
    return retired
