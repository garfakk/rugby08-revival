"""
career/market.py — the player market: free agents, transfers (release
fees), renewals, sales and the AI clubs' own business.

Rugby-like: most moves happen at the end of a contract; a player under
contract costs his release fee (players.release_fee: wage x years left x
age factor, much less in his last season).
"""
from app.tournament import selection
from app.tournament.strength import FORWARD_GROUPS, group_of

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

def row(career, p):
    c = career.cc(p.pid)
    club = career.clubs.get(p.team_id, {}) if p.team_id else {}
    return {"pid": p.pid, "name": p.name, "position": P.position(p), "positions": p.positions,
            "age": P.age(c, career.today), "ovr": round(P.best_overall(p)), "potential": c.get("potential", 0),
            "club": club.get("name") or ("abroad" if c.get("abroad") else "free agent"),
            "club_id": p.team_id, "nationality": p.base.get("nationality", ""),
            "wage": c.get("contract", {}).get("wage", 0), "until": c.get("contract", {}).get("until"),
            "fee": asking_fee(career, p), "listed": bool(c.get("listed"))}


def listing(career, position="", kind="all", text="", limit=150):
    out = []
    text = text.lower()
    for pid, p in career.players.items():
        c = p.components.get("career") or {}
        if c.get("retired") or p.team_id == career.user_club:
            continue
        if position and group_of(P.position(p)) != group_of(position):
            continue
        free = not p.team_id and not c.get("abroad")
        if kind == "free" and not free:
            continue
        if kind == "listed" and not c.get("listed"):
            continue
        if text and text not in p.name.lower():
            continue
        out.append(p)
    out.sort(key=lambda p: -P.best_overall(p))
    if kind == "reach":
        rows = []
        for p in out:
            terms = sign_terms(career, p.pid)
            if terms["ok"]:
                rows.append(dict(row(career, p), fee=terms["fee"], wage=terms["wage"]))
                if len(rows) >= limit:
                    break
        return rows
    return [row(career, p) for p in out[:limit]]


def _key_player(career, p):
    seller = career.clubs.get(p.team_id) or {}
    top = sorted((career.players[x] for x in seller.get("squad", []) if x in career.players),
                 key=P.best_overall, reverse=True)[:12]
    return p.pid in [q.pid for q in top]


def asking_fee(career, p):
    """What his club wants to let him go (key players cost 30 % more)."""
    fee = P.release_fee(career, p)
    if fee and p.team_id in career.clubs and _key_player(career, p):
        fee = round(fee * 1.3)
    return round(fee)


def _expected_role(career, p, to_club):
    club = career.clubs[to_club]
    squad = [career.players[q] for q in club["squad"] if q in career.players and q != p.pid]
    rank = sorted([P.best_overall(x) for x in squad] + [P.best_overall(p)], reverse=True).index(P.best_overall(p))
    return "star" if rank < 4 else "first" if rank < 18 else "rotation"


def sign_terms(career, pid, years=2):
    """{fee, wage, ok, why}: what signing him takes, and whether it can be
    done now (window, funds, wage limit, his ambition)."""
    p = career.players[pid]
    me = career.user_club
    c = career.cc(pid)
    free = not c.get("contract", {}).get("club")
    fee = 0 if free else asking_fee(career, p)
    role = _expected_role(career, p, me)
    answer, wage, why = _player_answer(career, p, me, 0, years, role)
    out = {"fee": fee, "wage": wage, "role": role, "ok": True, "why": ""}
    if not free and not window_open(career):
        out.update(ok=False, why="Transfer window closed")
    elif answer == "refuse" and "ambitious" in why:
        out.update(ok=False, why="Not interested in your club")
    elif career.clubs[me]["finance"]["cash"] < fee + round(wage * 0.1):
        out.update(ok=False, why="Not enough funds")
    elif C.cap_room(career, me) < wage and career.data["setup"].get("preset") != "relaxed":
        out.update(ok=False, why="Over the wage limit")
    return out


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


def bid(career, pid, years=2):
    """Sign him at his asking terms (sign_terms): done, or one reason."""
    p = career.players.get(pid)
    me = career.user_club
    if p is None or not me:
        return {"ok": False, "text": "Unknown player."}
    terms = sign_terms(career, pid, years)
    if not terms["ok"]:
        return {"ok": False, "text": terms["why"] + "."}
    c = career.cc(pid)
    fee, wage = terms["fee"], terms["wage"]
    seller_id = p.team_id
    if fee:
        career.ledger(me, -fee, "transfer fees")
        if seller_id in career.clubs:
            career.ledger(seller_id, fee, "transfer fees")
    career.ledger(me, -round(wage * 0.1), "signing & agent fees")
    move_player(career, pid, me)
    c["contract"] = {"club": me, "wage": wage, "until": int(career.season) + max(1, years) - 1}
    c["role"], c["role_promised"] = terms["role"], True
    c["morale"] = min(100, c.get("morale", 60) + 10)
    c["joined"] = career.data["date"]
    career.news(f"{p.name} signs for {career.clubs[me]['name']}" + (f" ({_k(fee)})" if fee else "") + ".",
                "transfer", [me], pid)
    return {"ok": True, "text": f"{p.name} signed."}


def _k(v):
    return f"{v / 1000:.1f}M" if abs(v) >= 1000 else f"{round(v)}k"


def window_is_summer(career):
    from .calendar import window
    return window(career) == "summer"


def renew_terms(career, pid, years=2):
    p = career.players[pid]
    role = career.cc(pid).get("role") or _expected_role(career, p, p.team_id)
    return {"wage": round(P.asking_wage(career, p, p.team_id)), "role": role, "years": years}


def renew(career, pid, years=2):
    """A new contract at his asking wage, `years` more seasons."""
    p = career.players[pid]
    c = career.cc(pid)
    terms = renew_terms(career, pid, years)
    end = max(int(c.get("contract", {}).get("until", career.season)), int(career.season)) + max(1, years)
    c["contract"] = {"club": p.team_id, "wage": terms["wage"], "until": end}
    c["role"] = terms["role"]
    c["morale"] = min(100, c.get("morale", 60) + 6)
    c.pop("asked_out", None)
    career.news(f"{p.name} extends his contract to {end}.", "contract", [p.team_id], pid)
    return {"ok": True, "text": f"Contract to {end}."}


def release(career, pid):
    p = career.players[pid]
    c = career.cc(pid)
    left = c.get("contract", {}).get("wage", 0) * (P.years_left(career, p) + 1) * 0.5
    career.ledger(p.team_id, -round(left), "contract pay-offs")
    career.news(f"{p.name} is released ({_k(left)} paid off).", "contract", [p.team_id], pid)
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
    career.news(f"{p.name} sold to {career.clubs[buyer]['name']} for {_k(offer['fee'])}.", "transfer",
                [career.user_club, buyer], p.pid)
    return {"ok": True, "text": "Sold."}


# ── weekly: AI business, offers ─────────────────────────────────

def week(career, rng):
    m = career.data["market"]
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
        career.news(f"{club['name']} sign {p.name}" + (f" ({_k(fee)})" if fee else "") + ".", "transfer", [cid], p.pid)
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
    career.news(f"{b['name']} offer {_k(fee)} for {p.name}.", "offer", [me["id"]], p.pid)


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
