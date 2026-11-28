"""
career/rollover.py — from one season to the next.

Order: money (distribution, prizes) -> board review -> progression (and the
real-data anchor for AI players) -> contracts -> retirements -> youth
intake -> facilities built -> sponsors, staff -> reputation, popularity ->
archive -> next season's tournaments.
"""
from datetime import date

from app.tournament import standings

from . import board, market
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
    """Club id -> final place (play-off results first, then the table)."""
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
    n = len(places)
    summary = {"season": season, "places": {career.clubs[k]["name"]: v for k, v in places.items()},
               "champion": career.clubs.get(career.league.champion, {}).get("name")}
    # money
    for cid, place in places.items():
        club = career.clubs[cid]
            # broadcast and the sponsors' fixed fees are paid monthly (calendar.week_tick)
        career.ledger(cid, T["merit_per_place"] * (n - place), "league merit")
        if place == 1:
            career.ledger(cid, T["title_prize"], "prize money")
        elif place == 2:
            career.ledger(cid, T["final_prize"], "prize money")
        elif place <= 4:
            career.ledger(cid, T["semi_prize"], "prize money")
        for s in club.get("sponsors", []):
            b = s.get("bonus") or {}
            if b.get("kind") == "top6" and place <= 6:
                career.ledger(cid, b["amount"], "sponsor bonus")
    # board
    review = None
    if career.user_club:
        academy = sum(1 for pid in career.clubs[career.user_club]["squad"]
                      if career.cc(pid).get("academy") and career.cc(pid).get("season", {}).get("apps", 0) >= 5)
        review = board.season_review(career, career.user_club, places.get(career.user_club, n), academy)
        summary["board"] = review
        if review and review["sacked"]:
            career.data["sacked"] = True
            career.news("The board has sacked you. Career over (Hardcore).", "board")
    # finance history
    for cid, club in career.clubs.items():
        if club["kind"] == "club":
            fin = club["finance"]
            fin.setdefault("history", []).append({"season": season, "cash": fin["cash"], "lines": fin.get("season", {})})
            if cid == career.user_club:
                summary["money"] = {"cash": round(fin["cash"]), "lines": {k: round(v) for k, v in
                                                                          fin.get("season", {}).items()}}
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
    # progression
    changes = {}
    for pid, p in career.players.items():
        c = p.components.get("career")
        if not c or c.get("retired"):
            continue
        club = career.clubs.get(p.team_id) or {}
        intensity = career.data["setup"].get("intensity", "normal") if p.team_id == career.user_club else "normal"
        before = P.best_overall(p)
        d = P.progress_player(career, p, rng, club.get("staff"), club.get("facilities"), intensity)
        if p.team_id != career.user_club:
            nxt = career.ds.record(p.base.get("_source_pid", pid), str(int(season) + 1), exact=True)
            if nxt and T["anchor_blend"] > 0:
                P.blend_toward(p, nxt, T["anchor_blend"])
        changes[pid] = round(P.best_overall(p) - before, 1)
        c.setdefault("history", []).append({"season": season, "ovr": round(before, 1), **c.get("season", {})})
        c["season"] = P.new_season_line()
        c["form"] = 50
        c["morale"] = round(50 + (c.get("morale", 60) - 50) * 0.5 + 5, 1)
        f = p.components.get("fatigue")
        if f:
            f["level"] = 0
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
    # retirements
    retired = []
    for pid, p in list(career.players.items()):
        c = p.components.get("career")
        if not c or c.get("retired"):
            continue
        if P.wants_to_retire(career, p, rng):
            if p.team_id == career.user_club:
                retired.append(p.name)
            market.move_player(career, pid, "retired")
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
                                       + 2 * (club.get("facilities") or {}).get("academy", 0)))
            club["squad"].append(yp.pid)
            names.append(f"{yp.name} ({pos.replace('_', ' ')})")
        if cid == career.user_club:
            summary["youth"] = names
            career.news(f"Academy graduates: {', '.join(names)}.", "youth", [cid])
        while len(club["squad"]) > T["squad_max"]:
            worst = min((career.players[q] for q in club["squad"] if q not in [career.user_club]),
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
    # facilities built over the summer
    for cid, club in career.clubs.items():
        f = club.get("facilities") or {}
        for job in list(f.get("building", [])):
            if job["ready"] <= int(career.season):
                f["building"].remove(job)
                if job["key"] == "expansion":
                    club["capacity"] += T["expansion_seats"]
                f[job["key"]] = f.get(job["key"], 0) + 1
                if cid == career.user_club:
                    career.news(f"Finished: {C.FACILITIES[job['key']][0]}.", "facility", [cid])
    # sponsors / staff contracts
    for cid, club in career.clubs.items():
        if club["kind"] != "club":
            continue
        kept = []
        for s in club.get("sponsors", []):
            if int(s.get("until", 0)) >= int(career.season) and not (places.get(cid, 1) > n - 2 and rng.random() < 0.4):
                kept.append(s)
            elif cid == career.user_club:
                summary.setdefault("sponsors_left", []).append(f"{s['name']} ({s['slot'].replace('_', ' ')})")
                career.news(f"Sponsor {s['name']} ({s['slot']}) leaves.", "sponsor", [cid])
        club["sponsors"] = kept
        if cid != career.user_club:
            taken = {s["slot"] for s in kept}
            for o in C.sponsor_offers(career, club, rng, n=12):
                if o["slot"] not in taken:
                    o["until"] = int(career.season) + o["years"] - 1
                    kept.append(o)
                    taken.add(o["slot"])
        for role, s in (club.get("staff") or {}).items():
            if int(s.get("until", 0)) < int(career.season):
                s["until"] = int(career.season) + rng.randint(1, 2)
        # reputation follows results, popularity drifts back
        exp = board.expected_place(career, cid)
        club["reputation"] = round(max(55, min(95, club["reputation"] + (exp - places.get(cid, exp)) * 0.35)), 1)
        club["popularity"] = round(club["popularity"] + (20 + (club["reputation"] - 60) * 2.0 - club["popularity"]) * 0.2, 1)
    for cid, club in career.clubs.items():
        if club["kind"] != "club" or cid == career.user_club:
            continue
        pay = max(1.0, C.payroll(career, cid))
        if club["finance"]["cash"] > pay * 0.5:
            club["wage_factor"] = round(club["wage_factor"] * (1 + T["ai_wage_adjust"]), 4)
        elif club["finance"]["cash"] < 0:
            club["wage_factor"] = round(club["wage_factor"] * (1 - T["ai_wage_adjust"]), 4)
        if club["finance"]["cash"] < -1000:
            career.ledger(cid, -club["finance"]["cash"], "owner top-up")
        # a rich AI club invests: facilities, then better staff
        for key in ("training", "medical", "academy"):
            lvl = club["facilities"].get(key, 0)
            cost = C.facility_cost(T, key, lvl)
            if lvl < C.FACILITIES[key][1] and club["finance"]["cash"] > cost * 3:
                career.ledger(cid, -cost, "facilities")
                club["facilities"][key] = lvl + 1
                club["facilities"]["spent"] = club["facilities"].get("spent", 0) + cost
        for role, st in club["staff"].items():
            if club["finance"]["cash"] > 3000 and st["skill"] < 16 and rng.random() < 0.3:
                new = C.make_staff(career, role, min(18, st["skill"] + rng.randint(1, 4)), rng)
                club["staff"][role] = new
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
            career.news(f"Too few players to start the season: the academy steps in ({', '.join(promoted)}). "
                        "Sign or renew players to strengthen the squad.", "youth", [career.user_club])
        career.data["sponsor_offers"] = C.sponsor_offers(career, career.clubs[career.user_club], rng, n=4)
    career.data["staff_pool"] = C.staff_pool(career, rng)
    for cid in list(career.clubs):
        if career.clubs[cid]["kind"] == "club":
            P.assign_roles(career, cid)
    # archive + next season
    summary["user_place"] = places.get(career.user_club) if career.user_club else None
    summary["user_cash"] = career.clubs[career.user_club]["finance"]["cash"] if career.user_club else None
    summary["league_avg_ovr"] = round(sum(P.best_overall(career.players[q]) for c in career.clubs.values()
                                          if c["kind"] == "club" for q in c["squad"]) /
                                      max(1, sum(len(c["squad"]) for c in career.clubs.values() if c["kind"] == "club")), 2)
    career.data["history"].append(summary)
    career.data["finished_season"] = False
    career.data["rentals"] = {}
    career.data["rental_count"] = int(career.data.get("rental_count", 0) * 0.5)   # novelty comes back slowly
    career.data["match_info"] = {}
    career.data["closed"] = []
    world.build_season(career)
    from .features import rebuild_duty
    rebuild_duty(career)
    board.season_start(career)
    career.news(f"Season {int(career.season) - 1}-{career.season}: pre-season starts. Transfer window open.", "season")
    return summary
