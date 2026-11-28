"""
career/market.py — the player market: free agents, transfers (release
fees), renewals, sales, scouting (ratings as ranges until scouted) and the
AI clubs' own business.

Rugby-like: most moves happen at the end of a contract; a player under
contract costs his release fee (players.release_fee: wage x years left x
age factor, much less in his last season).
"""
from app.tournament import selection
from app.tournament.strength import FORWARD_GROUPS, group_of

from . import board
from . import club as C
from . import players as P

NEED = {"prop": 6, "hooker": 3, "lock": 5, "back_row": 7, "scrum_half": 3, "fly_half": 3, "centre": 5,
        "back_three": 6}


def window_open(career):
    from .calendar import window
    return window(career) is not None


# ── moving players ────────────────────────────────────────────────────────

def move_player(career, pid, to_club):
    """Out of his club (squads, tournaments, selections) and into `to_club`
    (None = free agent, "retired")."""
    p = career.players[pid]
    old = p.team_id
    if old in career.clubs:
        sq = career.clubs[old]["squad"]
        if pid in sq:
            sq.remove(pid)
    for t in career.tournaments:
        for tid, entry in t.teams.items():
            if career.clubs.get(tid, {}).get("kind") != "club":
                continue
            if tid == old and pid in entry.squad:
                entry.squad.remove(pid)
                if pid in entry.selection.get("players", []):
                    entry.selection = (selection.auto_select(t, tid) if entry.human else selection.ai_select(t, tid))
                    if entry.human:
                        entry.selection["manual"] = True
            if tid == to_club and pid not in entry.squad:
                entry.squad.append(pid)
    c = career.cc(pid)
    if to_club in career.clubs:
        career.clubs[to_club]["squad"].append(pid)
        p.team_id = to_club
        c.pop("abroad", None)
    elif to_club == "retired":
        p.team_id = ""
        c["retired"] = True
        c["contract"] = {}
    else:
        p.team_id = ""
        c["contract"] = {}
    c.pop("listed", None)
    c.pop("asked_out", None)
    fm = career.data["market"]["free_agents"]
    if to_club is None and pid not in fm:
        fm.append(pid)
    elif to_club is not None and pid in fm:
        fm.remove(pid)


# ── what the user sees ────────────────────────────────────────────────────

def displayed(career, p):
    """(low, high) overall as the user knows it."""
    ovr = P.best_overall(p)
    if p.team_id == career.user_club or p.pid in career.data["market"]["scouted"]:
        return round(ovr), round(ovr)
    club = career.clubs.get(career.user_club) or {}
    err = max(1, round(8 - C.skill(club, "analyst") * 0.35))
    rng = career.rng("scout", p.pid)
    mid = ovr + rng.uniform(-err / 2, err / 2)
    return round(mid - err), round(mid + err)


def row(career, p):
    c = career.cc(p.pid)
    lo, hi = displayed(career, p)
    club = career.clubs.get(p.team_id, {}) if p.team_id else {}
    pot = c.get("potential", 0)
    known = p.team_id == career.user_club or p.pid in career.data["market"]["scouted"]
    return {"pid": p.pid, "name": p.name, "position": P.position(p), "positions": p.positions,
            "age": P.age(c, career.today), "ovr": [lo, hi],
            "potential": pot if known else ("high" if pot - P.best_overall(p) > 6 else "medium" if pot - P.best_overall(p) > 2 else "low"),
            "club": club.get("name") or ("abroad" if c.get("abroad") else "free agent"),
            "club_id": p.team_id, "nationality": p.base.get("nationality", ""),
            "wage": c.get("contract", {}).get("wage", 0), "until": c.get("contract", {}).get("until"),
            "fee": P.release_fee(career, p), "listed": bool(c.get("listed")),
            "asking": P.asking_wage(career, p, career.user_club) if career.user_club else None,
            "scouting": p.pid in career.data["market"]["scouting"]}


def listing(career, position="", max_age=99, kind="all", text="", limit=150):
    out = []
    text = text.lower()
    for pid, p in career.players.items():
        c = p.components.get("career") or {}
        if c.get("retired") or p.team_id == career.user_club:
            continue
        if position and group_of(P.position(p)) != group_of(position):
            continue
        if P.age(c, career.today) > max_age:
            continue
        free = not p.team_id and not c.get("abroad")
        if kind == "free" and not free:
            continue
        if kind == "listed" and not c.get("listed"):
            continue
        if kind == "abroad" and not c.get("abroad"):
            continue
        if text and text not in p.name.lower():
            continue
        out.append(p)
    out.sort(key=lambda p: -P.best_overall(p))
    return [row(career, p) for p in out[:limit]]


def scout(career, pid):
    m = career.data["market"]
    club = career.clubs[career.user_club]
    cost = 8
    career.ledger(career.user_club, -cost, "scouting")
    m["scouting"][pid] = max(1, 3 - C.skill(club, "analyst") // 7)      # weeks
    return {"ok": True, "text": f"Scout sent ({m['scouting'][pid]} week(s), {cost}k)."}


# ── negotiation ───────────────────────────────────────────────────────────

def _player_answer(career, p, to_club, wage, years, role):
    asking = P.asking_wage(career, p, to_club)
    club = career.clubs[to_club]
    squad = [career.players[q] for q in club["squad"] if q in career.players]
    rank = sorted([P.best_overall(x) for x in squad] + [P.best_overall(p)], reverse=True).index(P.best_overall(p))
    expect = "star" if rank < 4 else "first" if rank < 18 else "rotation"
    order = ["prospect", "rotation", "first", "star"]
    if order.index(role) < order.index(expect):
        asking *= 1.15             # promised less than he thinks he's worth
    elif order.index(role) > order.index(expect):
        asking *= 0.95
    a = P.age(career.cc(p.pid), career.today)
    if a < 28 and years == 1:
        asking *= 1.05
    if a >= 31 and years >= 3:
        asking *= 0.92
    cur = career.clubs.get(p.team_id, {})
    if cur and club["reputation"] + 8 < cur.get("reputation", 0) and rank < 4 and wage < asking * 1.4:
        return "refuse", round(asking * 1.4), "doesn't see the project as ambitious enough"
    if wage >= asking:
        return "accept", round(asking), ""
    if wage >= asking * 0.88:
        return "counter", round(asking), "asks a little more"
    return "refuse", round(asking), "far from what he expects"


def bid(career, pid, fee, wage, years, role="first"):
    p = career.players.get(pid)
    me = career.user_club
    if p is None or not me:
        return {"ok": False, "text": "Unknown player."}
    c = career.cc(pid)
    free = not c.get("contract", {}).get("club")
    if not free and not window_open(career):
        return {"ok": False, "text": "The transfer window is closed (free agents only)."}
    if C.cap_room(career, me) < wage and career.data["setup"].get("preset") != "relaxed":
        return {"ok": False, "text": f"Salary cap: only {C.cap_room(career, me)}k of room for a {wage}k wage."}
    want = P.release_fee(career, p)
    if not free:
        seller = career.clubs.get(p.team_id) or {}
        key = p.pid in [q.pid for q in sorted((career.players[x] for x in seller.get("squad", [])),
                                              key=P.best_overall, reverse=True)[:12]]
        want = round(want * (1.3 if key else 1.0))
        if fee < want:
            return {"ok": False, "answer": "counter", "fee": want,
                    "text": f"{seller.get('name', 'His club')} want {want}k to release him."}
        if career.clubs[me]["finance"]["cash"] < fee:
            return {"ok": False, "text": "Not enough cash."}
    answer, asking, why = _player_answer(career, p, me, wage, years, role)
    if answer != "accept":
        return {"ok": False, "answer": answer, "asking": asking,
                "text": f"{p.name} {'refuses' if answer == 'refuse' else 'wants'} {asking}k" + (f": {why}." if why else ".")}
    seller_id = p.team_id
    if fee and seller_id in career.clubs:
        career.ledger(me, -fee, "transfer fees")
        career.ledger(seller_id, fee, "transfer fees")
        board.spend(career, me, "transfers", fee)
    elif fee:
        career.ledger(me, -fee, "transfer fees")
        board.spend(career, me, "transfers", fee)
    signing = round(wage * 0.1)
    career.ledger(me, -signing, "signing & agent fees")
    move_player(career, pid, me)
    c["contract"] = {"club": me, "wage": wage, "until": int(career.season) + max(1, years) - 1}
    c["role"], c["role_promised"] = role, True
    c["morale"] = min(100, c.get("morale", 60) + 10)
    c["joined"] = career.data["date"]
    career.news(f"{p.name} signs for {career.clubs[me]['name']} ({wage}k a season, {years} year(s)"
                + (f", fee {fee}k" if fee else "") + ").", "transfer", [me], pid)
    return {"ok": True, "text": f"{p.name} signed."}


def window_is_summer(career):
    from .calendar import window
    return window(career) == "summer"


def renew(career, pid, wage, years, role="first"):
    p = career.players[pid]
    answer, asking, why = _player_answer(career, p, p.team_id, wage, years, role)
    c = career.cc(pid)
    if answer != "accept":
        return {"ok": False, "answer": answer, "asking": asking,
                "text": f"{p.name} {'refuses' if answer == 'refuse' else 'wants'} {asking}k" + (f": {why}." if why else ".")}
    end = max(int(c.get("contract", {}).get("until", career.season)), int(career.season)) + max(1, years)
    c["contract"] = {"club": p.team_id, "wage": wage, "until": end}
    c["role"], c["role_promised"] = role, True
    c["morale"] = min(100, c.get("morale", 60) + 6)
    c.pop("asked_out", None)
    career.news(f"{p.name} extends his contract to {end} ({wage}k).", "contract", [p.team_id], pid)
    return {"ok": True, "text": "Contract extended."}


def release(career, pid):
    p = career.players[pid]
    c = career.cc(pid)
    left = c.get("contract", {}).get("wage", 0) * (P.years_left(career, p) + 1) * 0.5
    career.ledger(p.team_id, -round(left), "contract pay-offs")
    career.news(f"{p.name} is released ({round(left)}k paid off).", "contract", [p.team_id], pid)
    move_player(career, pid, None)
    return {"ok": True, "text": "Released."}


def set_listed(career, pid, on):
    career.cc(pid)["listed"] = bool(on)
    return {"ok": True}


def respond(career, offer_id, accept):
    m = career.data["market"]
    offer = next((o for o in m["offers"] if o["id"] == offer_id), None)
    if offer is None:
        return {"ok": False, "text": "Offer gone."}
    m["offers"].remove(offer)
    if not accept:
        p = career.players.get(offer["pid"])
        if p and offer.get("star"):
            career.cc(p.pid)["morale"] = max(0, career.cc(p.pid).get("morale", 60) - 8)
        return {"ok": True, "text": "Offer declined."}
    p = career.players[offer["pid"]]
    buyer = offer["club"]
    career.ledger(career.user_club, offer["fee"], "transfer fees")
    career.ledger(buyer, -offer["fee"], "transfer fees")
    move_player(career, p.pid, buyer)
    c = career.cc(p.pid)
    c["contract"] = {"club": buyer, "wage": offer["wage"], "until": int(career.season) + 2}
    career.news(f"{p.name} sold to {career.clubs[buyer]['name']} for {offer['fee']}k.", "transfer",
                [career.user_club, buyer], p.pid)
    return {"ok": True, "text": "Sold."}


# ── weekly: scouting, AI business, offers ─────────────────────────────────

def week(career, rng):
    m = career.data["market"]
    for pid in list(m["scouting"]):
        m["scouting"][pid] -= 1
        if m["scouting"][pid] <= 0:
            del m["scouting"][pid]
            m["scouted"][pid] = career.data["date"]
            p = career.players.get(pid)
            if p:
                career.news(f"Scouting report on {p.name}: overall {round(P.best_overall(p))}, "
                            f"potential {career.cc(pid).get('potential')}.", "scout", [], pid)
    m["offers"] = [o for o in m["offers"] if o.get("expires", "") >= career.data["date"]]
    if not window_open(career):
        return
    for cid, club in career.clubs.items():
        if club["kind"] != "club" or cid == career.user_club:
            continue
        short = len(club["squad"]) < career.T["squad_min"]
        if rng.random() < (0.9 if short else 0.35):
            ai_sign(career, cid, rng)
    if career.user_club and rng.random() < 0.3:
        _offer_for_user_player(career, rng)


def needs(career, cid):
    club = career.clubs[cid]
    count = {g: 0 for g in NEED}
    for pid in club["squad"]:
        count[group_of(P.position(career.players[pid]))] = count.get(group_of(P.position(career.players[pid])), 0) + 1
    return {g: NEED[g] - n for g, n in count.items() if NEED.get(g, 0) - n > 0}


def ai_sign(career, cid, rng, force=False):
    """One signing for an AI club (the best it can afford for a position it
    needs). Returns the player signed, or None."""
    club = career.clubs[cid]
    if len(club["squad"]) >= career.T["squad_max"]:
        return None
    need = needs(career, cid)
    if not need and len(club["squad"]) >= career.T["squad_min"]:
        return None
    if club["finance"]["cash"] < 0 and not force:
        return None
    room = C.cap_room(career, cid)
    pool = []
    for pid in career.data["market"]["free_agents"] + [q for q, p in career.players.items()
                                                       if (p.components.get("career") or {}).get("abroad")]:
        p = career.players.get(pid)
        if not p or (p.components.get("career") or {}).get("retired"):
            continue
        if need and group_of(P.position(p)) not in need:
            continue
        w = P.wage(career, p, cid)
        fee = P.release_fee(career, p) if (p.components.get("career") or {}).get("abroad") else 0
        if w <= room and fee <= club["finance"]["cash"] * 0.3:
            pool.append((P.best_overall(p) - fee / 400.0, p, w, fee))
    if not pool and force:
        for pid in career.data["market"]["free_agents"]:
            p = career.players.get(pid)
            if p and not (p.components.get("career") or {}).get("retired") and P.wage(career, p, cid) <= max(room, career.T["wage_min"] * 3):
                pool.append((P.best_overall(p), p, min(P.wage(career, p, cid), max(room, career.T["wage_min"])), 0))
    if not pool:
        return None
    pool.sort(key=lambda x: -x[0])
    _s, p, w, fee = pool[min(len(pool) - 1, rng.randint(0, 2))]
    if fee:
        career.ledger(cid, -fee, "transfer fees")
    move_player(career, p.pid, cid)
    c = career.cc(p.pid)
    c["contract"] = {"club": cid, "wage": w, "until": int(career.season) + rng.randint(1, 3)}
    if P.best_overall(p) >= career.data.get("league_ovr", {}).get("median", 80):
        career.news(f"{club['name']} sign {p.name}" + (f" ({fee}k)" if fee else "") + ".", "transfer", [cid], p.pid)
    return p


def _offer_for_user_player(career, rng):
    me = career.clubs[career.user_club]
    squad = [career.players[q] for q in me["squad"]]
    listed = [p for p in squad if career.cc(p.pid).get("listed")]
    pool = listed or sorted(squad, key=P.best_overall, reverse=True)[:6]
    if not pool:
        return
    p = rng.choice(pool)
    buyers = [c for c in career.clubs.values() if c["kind"] == "club" and c["id"] != me["id"]
              and C.cap_room(career, c["id"]) > P.wage(career, p, c["id"])]
    if not buyers:
        return
    b = max(buyers, key=lambda c: c["reputation"] + rng.uniform(0, 10))
    fee = round(P.release_fee(career, p) * rng.uniform(0.7, 1.15) * (0.85 if career.cc(p.pid).get("listed") else 1))
    if fee <= 0:
        return
    offer = {"id": f"of{rng.randint(0, 10 ** 9)}", "pid": p.pid, "player": p.name, "club": b["id"],
             "club_name": b["name"], "fee": fee, "wage": P.wage(career, p, b["id"]),
             "expires": (career.today.replace(day=min(28, career.today.day))).isoformat(),
             "star": not career.cc(p.pid).get("listed")}
    from datetime import timedelta
    offer["expires"] = (career.today + timedelta(days=14)).isoformat()
    career.data["market"]["offers"].append(offer)
    career.news(f"{b['name']} offer {fee}k for {p.name}.", "offer", [me["id"]], p.pid)


# ── season end ────────────────────────────────────────────────────────────

def expire_contracts(career, rng, season=None):
    """Contracts ending with `season` (the one just finished): AI clubs
    re-sign the useful ones; the user's players leave unless renewed.
    Returns the user's leavers."""
    season = int(season if season is not None else career.season)
    leavers = []
    for cid, club in career.clubs.items():
        if club["kind"] != "club":
            continue
        squad = [career.players[q] for q in club["squad"]]
        median = sorted(P.best_overall(p) for p in squad)[len(squad) // 2] if squad else 80
        for p in squad:
            c = career.cc(p.pid)
            if int(c.get("contract", {}).get("until", season + 1)) > season:
                continue
            if cid == career.user_club:
                leavers.append(p.name)
                move_player(career, p.pid, None)
                continue
            a = P.age(c, career.today)
            keep = (a <= 31 and P.best_overall(p) >= median - 4) or (a <= 24 and c.get("potential", 0) >= median)
            if keep and rng.random() < 0.85:
                c["contract"] = {"club": cid, "wage": P.wage(career, p, cid), "until": season + rng.randint(1, 3)}
            else:
                move_player(career, p.pid, None)
    for pid, p in career.players.items():
        c = p.components.get("career") or {}
        if c.get("abroad") and int(c.get("contract", {}).get("until", season + 1)) <= season:
            c["contract"]["until"] = season + rng.randint(1, 3)
    return leavers
