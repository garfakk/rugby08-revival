"""
career/market.py — the player market: free agents, offers to other clubs,
players signed for next season, renewals, sales and the AI clubs' business.

  weak spots   the positions where your starters are the furthest behind the
               other clubs', with three targets each (targets)
  offers       a club under contract with him wants its price; offer less and
               it comes down a little, and loses patience (offer). Another
               club may want him too, and sign him first
  next season  from January, a player whose contract ends this season can be
               signed for the next one, for no fee (presign). AI clubs do it
               to yours as well
"""
from datetime import timedelta

from app.tournament import selection
from app.tournament.strength import group_of

from . import club as C
from . import players as P
from . import staff

CLOSED = "Transfer window closed"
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
            if career.clubs.get(tid, {}).get("kind") not in ("club", "guest"):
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
    for key in ("listed", "asked_out", "next"):
        c.pop(key, None)
    career.data["market"].setdefault("talks", {}).pop(pid, None)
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
            "fee": price(career, p), "listed": bool(c.get("listed")),
            "division": division_needed(career, p) if p.team_id != career.user_club else None}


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


def asking_fee(career, p):
    """What his club wants to let him go: more for one of its best 12, more
    again for one of its best 5."""
    fee = P.release_fee(career, p)
    if fee and p.team_id in career.clubs:
        ovr = P.best_overall(p)
        better = sum(1 for x in career.clubs[p.team_id]["squad"]
                     if x in career.players and P.best_overall(career.players[x]) > ovr)
        fee *= career.T["fee_star"] if better < 5 else career.T["fee_key"] if better < 12 else 1
    return round(fee)


def division_needed(career, p, cid=None):
    """The World League division a star asks for (None: he'd join `cid`,
    by default your club)."""
    if career.mode != "world_league":
        return None
    from . import worldleague as WL
    return WL.locked(career, p, WL.division_of(career, cid or career.user_club))


def just_signed(career, pid):
    """Signed this season: not to be sold before the next one."""
    return career.cc(pid).get("signed") == career.season


def _expected_role(career, p, to_club):
    club = career.clubs[to_club]
    ovr = P.best_overall(p)
    rank = sum(1 for q in club["squad"] if q in career.players and q != p.pid
               and P.best_overall(career.players[q]) > ovr)
    return "star" if rank < 4 else "first" if rank < 18 else "rotation"


def sign_terms(career, pid, years=2, fee=None):
    """{fee, wage, ok, why}: what signing him takes (`fee`: the one agreed,
    else his club's price), and whether it can be done now (his division,
    window, funds, wage limit, his ambition)."""
    p = career.players[pid]
    me = career.user_club
    c = career.cc(pid)
    div = division_needed(career, p)
    free = not c.get("contract", {}).get("club")
    fee = 0 if free else price(career, p) if fee is None else fee
    role = _expected_role(career, p, me)
    answer, wage, why = _player_answer(career, p, me, 0, years, role)
    wage = round(wage * (1 - staff.perk_value(career, me, "wages") / 100.0))
    out = {"fee": fee, "wage": wage, "role": role, "ok": True, "why": ""}
    if div:
        from .worldleague import NAMES
        out.update(ok=False, why=f"{NAMES[div]} clubs only", division=NAMES[div])
    elif c.get("next"):
        out.update(ok=False, why="Has signed for another club" if c["next"]["club"] != me else "Joins you next season")
    elif not free and not window_open(career):
        out.update(ok=False, why=CLOSED)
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
    ovr = P.best_overall(p)
    rank = sum(1 for q in club["squad"] if q in career.players and P.best_overall(career.players[q]) > ovr)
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


def bid(career, pid, years=2, fee=None):
    """Sign him now for `fee` (else his club's price): done, or one reason."""
    p = career.players.get(pid)
    me = career.user_club
    if p is None or not me:
        return {"ok": False, "text": "Unknown player."}
    terms = sign_terms(career, pid, years, fee)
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
    c["joined"], c["signed"] = career.data["date"], career.season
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
    wage = P.asking_wage(career, p, p.team_id) * (1 - staff.perk_value(career, p.team_id, "wages") / 100.0)
    gone = career.cc(pid).get("next")
    return {"wage": round(wage), "role": role, "years": years, "ok": not gone,
            "why": f"Joins {club_name(career, gone['club'])} next season" if gone else ""}


def renew(career, pid, years=2):
    """A new contract at his asking wage, `years` more seasons."""
    p = career.players[pid]
    c = career.cc(pid)
    terms = renew_terms(career, pid, years)
    if not terms["ok"]:
        return {"ok": False, "text": terms["why"] + "."}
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
    if on and just_signed(career, pid):
        return {"ok": False, "text": "Signed this season: for sale from next season."}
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


def haggle(career, offer_id):
    """Ask the club for 15 % more for your player: it pays, or walks away."""
    m = career.data["market"]
    o = next((x for x in m["offers"] if x["id"] == offer_id), None)
    if o is None:
        return {"ok": False, "text": "Offer gone."}
    ask = round(o["fee"] * 1.15)
    if ask > o.get("most", o["fee"]):
        m["offers"].remove(o)
        return {"ok": True, "text": f"{o['club_name']} walk away."}
    o["fee"] = ask
    return {"ok": True, "text": f"{o['club_name']} agree to {_k(ask)}."}


# ── weak spots and targets ────────────────────────────────────────────────

STARTERS = {"prop": 2, "hooker": 1, "lock": 2, "back_row": 3, "scrum_half": 1, "fly_half": 1, "centre": 2,
            "back_three": 3}


def _starters(career, cid):
    """{group: overall of its starters, best first} of a club."""
    by = {g: [] for g in STARTERS}
    for q in career.clubs[cid]["squad"]:
        p = career.players[q]
        by[group_of(P.position(p))].append(P.best_overall(p))
    return {g: sorted(v, reverse=True)[:STARTERS[g]] for g, v in by.items()}


def weak_spots(career, n=3):
    """[{group, yours, league}]: your weakest positions against the clubs you
    play, the worst first. `yours`: your weakest starter there."""
    me = career.user_club
    mean = lambda v: sum(v) / len(v) if v else 60.0
    clubs = [_starters(career, c) for c in career.peers(me) if c != me]
    mine = _starters(career, me)
    rows = []
    for g in STARTERS:
        league = mean([mean(c[g]) for c in clubs]) if clubs else mean(mine[g])
        short = STARTERS[g] - len(mine[g])
        rows.append((mean(mine[g]) - league - 8 * short, g, league))
    rows.sort()
    return [{"group": g, "yours": round(min(mine[g])) if mine[g] else 0, "league": round(league)}
            for _gap, g, league in rows[:n]]


def targets(career, group, n=3):
    """Up to three players for a position, each for his own reason:
    "best" (the best you can get), "cheap" (no fee: free, or signed for next
    season), "young" (who could become better than your starter)."""
    me = career.user_club
    pool = []
    for p in career.players.values():
        c = p.components.get("career") or {}
        if c.get("retired") or p.team_id == me or not p.positions or group_of(P.position(p)) != group:
            continue
        if division_needed(career, p) or c.get("next"):
            continue
        pool.append((P.best_overall(p), p))
    pool.sort(key=lambda x: (-x[0], x[1].pid))
    starters = _starters(career, me)[group]
    level = starters[-1] if starters else 60
    out, seen = [], set()

    def add(kind, rows, limit=40):
        for ovr, p in rows[:limit]:
            if p.pid in seen:
                continue
            now = sign_terms(career, p.pid)
            later = presign_terms(career, p.pid)
            if now["ok"] and not (kind == "cheap" and now["fee"]):
                terms, when = now, "now"
            elif later["ok"]:
                terms, when = later, "next"
            elif now["why"] == CLOSED and not (kind == "cheap" and now["fee"]):
                terms, when = now, "closed"          # one to follow until the window opens
            else:
                continue
            seen.add(p.pid)
            r = row(career, p)
            r.update(kind=kind, when=when, fee=terms["fee"], wage=terms["wage"], gain=round(ovr) - round(level),
                     ends=ends_this_season(career, p))
            out.append(r)
            return
    # the best for some seasons, not for the last one
    best = sorted(pool, key=lambda x: (max(0, P.age(career.cc(x[1].pid), career.today) - 31) - x[0], x[1].pid))
    add("best", best)
    add("cheap", [x for x in pool if not x[1].team_id or ends_this_season(career, x[1])])
    kids = [x for x in pool if P.age(career.cc(x[1].pid), career.today) <= 22]
    kids.sort(key=lambda x: (-career.cc(x[1].pid).get("potential", 0), x[1].pid))
    add("young", kids)
    if len(out) < n:
        add("best", best, 80)
    return out[:n]


# ── offers to a club ──────────────────────────────────────────────────────

def _talk(career, pid, start=False):
    """Your talks about him: {patience, price, floor, rival, off}; new ones
    each window."""
    talks = career.data["market"].setdefault("talks", {})
    from .calendar import window
    key = f"{career.season}:{window(career)}"
    t = talks.get(pid)
    if t and t["key"] == key:
        return t
    if not start:
        return None
    p = career.players[pid]
    rng = career.rng("talk", pid, key)
    ask = asking_fee(career, p)
    low = rng.uniform(0.6, 0.8) if career.cc(pid).get("listed") else rng.uniform(0.76, 0.95)
    rival = _suitor(career, p, rng) if rng.random() < career.T["rival_bid"] else None
    t = talks[pid] = {"key": key, "patience": career.T["patience"], "ask": ask, "price": ask,
                      "floor": round(ask * min(1.0, low + (0.06 if rival else 0))), "rival": rival, "off": False}
    return t


def _suitor(career, p, rng):
    """An AI club that would sign him too."""
    pool = [c for c in career.league_clubs() if c not in (career.user_club, p.team_id)
            and not division_needed(career, p, c) and C.cap_room(career, c) > P.wage(career, p, c)
            and career.clubs[c]["finance"]["cash"] > asking_fee(career, p)]
    return rng.choice(sorted(pool)) if pool else None


def price(career, p):
    """What his club asks you now: its price, less what the talks and your
    recruiter took off."""
    t = _talk(career, p.pid)
    full = t["price"] if t else asking_fee(career, p)
    return round(full * (1 - staff.perk_value(career, career.user_club, "fees") / 100.0))


def talks(career, pid):
    """{patience, of, rival, off} for the player sheet."""
    t = _talk(career, pid) or {}
    who = t.get("rival")
    return {"patience": t.get("patience", career.T["patience"]), "of": career.T["patience"], "off": t.get("off", False),
            "rival": career.clubs[who]["name"] if who in career.clubs else None}


def offer(career, pid, fee, years=2):
    """Offer `fee` for a player under contract. His club takes it, or comes
    down a little and loses patience; out of patience, it stops until the next
    window."""
    p = career.players.get(pid)
    if p is None or not career.user_club:
        return {"ok": False, "text": "Unknown player."}
    fee = max(0, round(float(fee)))
    terms = sign_terms(career, pid, years, fee)
    if not terms["ok"]:
        return {"ok": False, "text": terms["why"] + "."}
    t = _talk(career, pid, start=True)
    if t["off"]:
        return {"ok": False, "text": "They won't talk any more."}
    off = 1 - staff.perk_value(career, career.user_club, "fees") / 100.0
    if fee >= round(t["floor"] * off) or fee >= price(career, p):
        return bid(career, pid, years, fee)
    insult = fee < t["floor"] * off * 0.7
    t["patience"] -= 2 if insult else 1
    if t["patience"] <= 0:
        t["off"] = True
        return {"ok": True, "signed": False, "text": "They stop the talks."}
    if not insult:
        t["price"] = max(t["floor"], round(t["price"] - (t["price"] - t["floor"]) * 0.5))
    return {"ok": True, "signed": False, "text": f"Refused. They want {_k(price(career, p))}."}


def _rivals_week(career, rng):
    """The other club in your talks may sign him first."""
    for pid, t in list(career.data["market"].get("talks", {}).items()):
        p = career.players.get(pid)
        who = t.get("rival")
        if not who or p is None or not p.team_id or who not in career.clubs:
            continue
        if rng.random() < career.T["rival_signs"]:
            name = p.name
            if _ai_transfer(career, p, who, t["ask"], rng, news=False):
                career.news(f"{career.clubs[who]['name']} beat you to {name}.", "transfer", [who], pid)


# ── for next season ───────────────────────────────────────────────────────

def ends_this_season(career, p):
    con = career.cc(p.pid).get("contract") or {}
    return bool(con.get("club")) and int(con.get("until", 9999)) <= int(career.season)


def next_payroll(career, cid):
    """The wages already promised for next season."""
    total = 0
    for q in career.clubs[cid]["squad"]:
        con = career.cc(q).get("contract") or {}
        if int(con.get("until", 0)) > int(career.season):
            total += con.get("wage", 0)
    return round(total + sum(x["next"]["wage"] for x in _coming(career, cid)))


def _coming(career, cid):
    return [c for p in career.players.values() for c in [p.components.get("career") or {}]
            if (c.get("next") or {}).get("club") == cid]


def coming(career, cid):
    """The players who join `cid` next season."""
    return [p for p in career.players.values()
            if ((p.components.get("career") or {}).get("next") or {}).get("club") == cid]


def presign_terms(career, pid, years=2):
    """{fee: 0, wage, ok, why}: signing him now for next season."""
    p = career.players[pid]
    me = career.user_club
    c = career.cc(pid)
    out = {"fee": 0, "wage": 0, "ok": False, "why": "", "role": "first"}
    if not ends_this_season(career, p) or p.team_id == me or c.get("next"):
        return out
    if not 1 <= career.today.month <= 6:
        return dict(out, why="From January")
    if division_needed(career, p):
        return out
    role = _expected_role(career, p, me)
    answer, wage, why = _player_answer(career, p, me, 0, years, role)
    wage = round(wage * (1 - staff.perk_value(career, me, "wages") / 100.0))
    out.update(wage=wage, role=role)
    if answer == "refuse" and "ambitious" in why:
        return dict(out, why="Not interested in your club")
    if career.clubs[me]["finance"]["cash"] < round(wage * 0.1):
        return dict(out, why="Not enough funds")
    if C.wage_limit(career.clubs[me]) < next_payroll(career, me) + wage and \
            career.data["setup"].get("preset") != "relaxed":
        return dict(out, why="Over next season's wage limit")
    return dict(out, ok=True)


def presign(career, pid, years=2):
    terms = presign_terms(career, pid, years)
    if not terms["ok"]:
        return {"ok": False, "text": (terms["why"] or "Not available") + "."}
    me = career.user_club
    p = career.players[pid]
    career.cc(pid)["next"] = {"club": me, "wage": terms["wage"], "years": int(years), "role": terms["role"]}
    career.ledger(me, -round(terms["wage"] * 0.1), "signing & agent fees")
    career.news(f"{p.name} will join {career.clubs[me]['name']} next season.", "transfer", [me], pid)
    return {"ok": True, "text": f"{p.name} joins next season."}


def _joins(career, p, nxt, season):
    """The summer: he comes to the club he signed for."""
    cid = nxt["club"]
    c = career.cc(p.pid)
    move_player(career, p.pid, cid)
    c["contract"] = {"club": cid, "wage": nxt["wage"], "until": season + max(1, nxt["years"])}
    c["joined"] = career.data["date"]
    if cid == career.user_club:
        c["signed"], c["role"], c["role_promised"] = str(season + 1), nxt.get("role", "first"), True
        career.news(f"{p.name} arrives.", "transfer", [cid], p.pid)


def _poach(career, rng):
    """From February, an AI club may sign one of your players whose contract
    ends, for next season (never on Easy)."""
    me = career.user_club
    preset = career.data["setup"].get("preset", "standard")
    if not me or preset == "relaxed" or not 2 <= career.today.month <= 5:
        return
    squad = [career.players[q] for q in career.clubs[me]["squad"]]
    ovrs = sorted(P.best_overall(p) for p in squad)
    median = ovrs[len(ovrs) // 2] if ovrs else 80
    for p in squad:
        c = career.cc(p.pid)
        if not ends_this_season(career, p) or c.get("next") or P.best_overall(p) < median:
            continue
        if rng.random() >= career.T["poach_week"] * (1.5 if preset == "hardcore" else 1.0):
            continue
        who = _suitor(career, p, rng)
        if who:
            c["next"] = {"club": who, "wage": P.wage(career, p, who), "years": rng.randint(1, 3)}
            career.news(f"{p.name} will join {career.clubs[who]['name']} next season.", "contract", [me, who], p.pid)


# ── weekly: AI business, offers ─────────────────────────────────

def week(career, rng):
    with P.remembering():
        _week(career, rng)


def _week(career, rng):
    m = career.data["market"]
    _poach(career, rng)
    m["offers"] = [o for o in m["offers"] if o.get("expires", "") >= career.data["date"]]
    if not window_open(career):
        return
    for cid, club in career.clubs.items():
        if club["kind"] != "club" or cid == career.user_club:
            continue
        short = len(club["squad"]) < career.T["squad_min"]
        if rng.random() < (0.9 if short else 0.35):
            ai_sign(career, cid, rng)
        elif rng.random() < career.T["ai_buys"]:
            ai_buy(career, cid, rng)
    _rivals_week(career, rng)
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
        if division_needed(career, p, cid):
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


def _ai_transfer(career, p, cid, fee, rng, news=True):
    """`cid` buys him from another AI club (or a guest). Returns success."""
    seller = p.team_id
    if seller in (cid, career.user_club) or seller not in career.clubs:
        return False
    career.ledger(cid, -fee, "transfer fees")
    career.ledger(seller, fee, "transfer fees")
    wage = P.wage(career, p, cid)
    move_player(career, p.pid, cid)
    c = career.cc(p.pid)
    c["contract"] = {"club": cid, "wage": wage, "until": int(career.season) + rng.randint(1, 3)}
    c["signed"] = career.season
    if news:
        career.news(f"{career.clubs[cid]['name']} buy {p.name} from {career.clubs[seller]['name']} ({_k(fee)}).",
                    "transfer", [cid, seller], p.pid)
    return True


def ai_buy(career, cid, rng):
    """An AI club strengthens its weakest position from another club."""
    club = career.clubs[cid]
    cash = club["finance"]["cash"]
    if cash < 300 or len(club["squad"]) >= career.T["squad_max"]:
        return None
    mine = _starters(career, cid)
    group = min(STARTERS, key=lambda g: (sum(mine[g]) / len(mine[g]) if mine[g] else 0) + rng.uniform(0, 3))
    level = mine[group][-1] if mine[group] else 60
    room = C.cap_room(career, cid)
    pool = []
    for sid, seller in career.clubs.items():
        if sid in (cid, career.user_club) or seller["kind"] == "nation" or len(seller["squad"]) < 30 \
                or seller["reputation"] > club["reputation"] + 6:
            continue
        for q in seller["squad"]:
            p = career.players[q]
            if group_of(P.position(p)) != group or just_signed(career, q) or career.cc(q).get("next"):
                continue
            ovr = P.best_overall(p)
            if ovr < level + 1 or P.age(career.cc(q), career.today) > 31 or P.wage(career, p, cid) > room \
                    or division_needed(career, p, cid):
                continue
            pool.append((ovr, q))
    pool.sort(key=lambda x: (-x[0], x[1]))
    for _ovr, q in pool[:12]:
        p = career.players[q]
        fee = asking_fee(career, p)
        if 0 < fee <= cash * 0.6 and _ai_transfer(career, p, cid, fee, rng):
            return p
    return None


def club_name(career, cid):
    return "his club abroad" if cid not in career.clubs else career.clubs[cid]["name"]


def _offer_for_user_player(career, rng):
    me = career.clubs[career.user_club]
    squad = [career.players[q] for q in me["squad"] if not just_signed(career, q) and not career.cc(q).get("next")]
    listed = [p for p in squad if career.cc(p.pid).get("listed")]
    pool = listed or sorted(squad, key=P.best_overall, reverse=True)[:6]
    if not pool:
        return
    p = rng.choice(pool)
    buyers = [c for c in career.clubs.values() if c["kind"] == "club" and c["id"] != me["id"]
              and not division_needed(career, p, c["id"])
              and C.cap_room(career, c["id"]) > P.wage(career, p, c["id"])]
    if not buyers:
        return
    b = max(buyers, key=lambda c: c["reputation"] + rng.uniform(0, 10))
    fee = round(P.release_fee(career, p) * rng.uniform(0.7, 1.15) * (0.85 if career.cc(p.pid).get("listed") else 1))
    if fee <= 0:
        return
    offer = {"id": f"of{rng.randint(0, 10 ** 9)}", "pid": p.pid, "player": p.name, "club": b["id"],
             "club_name": b["name"], "fee": fee, "wage": P.wage(career, p, b["id"]),
             "expires": (career.today + timedelta(days=14)).isoformat(),
             "most": round(fee * rng.uniform(1.0, 1.35)), "star": not career.cc(p.pid).get("listed")}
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
        if club["kind"] == "nation":
            continue
        squad = [career.players[q] for q in club["squad"]]
        median = sorted(P.best_overall(p) for p in squad)[len(squad) // 2] if squad else 80
        for p in squad:
            c = career.cc(p.pid)
            if int(c.get("contract", {}).get("until", season + 1)) > season:
                continue
            nxt = c.get("next")
            if nxt and nxt["club"] in career.clubs and nxt["club"] != cid:
                _joins(career, p, nxt, season)
                if cid == career.user_club:
                    leavers.append(p.name)
                continue
            if cid == career.user_club:
                leavers.append(p.name)
                move_player(career, p.pid, None)
                continue
            if club["kind"] == "guest":
                continue                      # renewed by cup.summer
            a = P.age(c, career.today)
            keep = (a <= 31 and P.best_overall(p) >= median - 4) or (a <= 24 and c.get("potential", 0) >= median)
            if keep and rng.random() < 0.85:
                c["contract"] = {"club": cid, "wage": P.wage(career, p, cid), "until": season + rng.randint(1, 3)}
            else:
                move_player(career, p.pid, None)
    for pid, p in career.players.items():
        c = p.components.get("career") or {}
        if c.get("abroad") and c.get("next") and c["next"]["club"] in career.clubs:
            _joins(career, p, c["next"], season)
        elif c.get("abroad") and int(c.get("contract", {}).get("until", season + 1)) <= season:
            c["contract"]["until"] = season + rng.randint(1, 3)
    return leavers
