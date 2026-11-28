"""
career/club.py — running a club: staff, facilities, stadium and pitch,
attendance and tickets, venue rental, sponsors, finance and the board.

Every amount is in k (thousands of a neutral unit).
"""
import math

from app.tournament import weather

# ── stadium capacities (estimates; the data has none) ─────────────────────
CAPACITY = {
    "stade de france": 80000, "twickenham": 82000, "millennium stadium": 74500, "cardiff": 74500,
    "murrayfield": 67000, "aviva stadium": 51700, "lansdowne road": 51700, "stadio olimpico": 70600,
    "rome": 70600, "stade velodrome": 67400, "marseille": 67400, "stade pierre-mauroy": 50100,
    "lens": 38200, "ol stadium": 59000, "lyon": 35000, "stade de la beaujoire": 37500, "nantes": 37500,
    "stade geoffroy-guichard": 42000, "stade de nice": 36000, "stade de bordeaux": 42000,
    "stade chaban-delmas": 34000, "la defense arena": 30700, "stade de paris": 20000,
    "stade jean-bouin": 20000, "toulouse": 19500, "stade marcel michelin": 19000, "clermont": 19000,
    "stade marcel deflandre": 16700, "castres": 12500, "perpignan": 14600, "bourgoin": 9500,
    "le parc": 45000, "eden park": 50000, "auckland": 50000, "wellington": 34500, "christchurch": 18000,
    "dunedin": 30700, "hamilton": 25800, "johannesburg": 62500, "pretoria": 51700, "durban": 52000,
    "cape town": 55000, "bloemfontein": 46000, "sydney": 42500, "australia stadium": 83500,
    "brisbane": 52500, "melbourne": 30000, "perth": 20500, "canberra": 25000,
    "buenos aires": 49500, "estadio jose amalfitani": 49500, "japan national stadium": 68000,
    "welford road": 25800, "kingsholm": 16100, "kingsholm park": 16100, "franklin's gardens": 15200,
    "kingston park": 10200, "recreation ground": 14500, "memorial stadium": 12300, "ashton gate": 27000,
    "sandy park": 15600, "the stoop": 14800, "twickenham stoop": 14800, "salford city stadium": 12000,
    "brentford community stadium": 17250, "coventry arena": 32600, "barnet copthall": 5000,
    "madejski stadium": 24100, "vicarage road": 22200, "edgeley park": 10900, "worcester sixways": 11500,
    "thomond park": 25600, "rds arena": 18500, "leinster": 18500, "ravenhill stadium": 18200,
    "ulster": 18200, "galway": 8100, "irish park": 8100, "cardiff arms park": 12100,
    "parc y scarlets": 14900, "llanelli": 14900, "swansea": 21000, "west glamorgan": 21000,
    "newport": 8700, "edinburgh": 7800, "firhill arena": 10100, "northern park": 10000,
    "arena civica": 12000, "tblissi": 27000, "suva": 15000, "san francisco": 18000, "vancouver": 30000,
    "training ground": 2000,
}


def capacity_of(stadium) -> int:
    name = str((stadium or {}).get("name", "")).lower()
    if (stadium or {}).get("capacity"):
        return int(stadium["capacity"])
    return CAPACITY.get(name, 15000)


# ── staff ─────────────────────────────────────────────────────────────────
STAFF_ROLES = {
    "head_coach": "Head coach", "forwards": "Forwards coach", "backs": "Backs coach",
    "fitness": "Fitness / S&C", "medical": "Physio & doctor", "analyst": "Analyst & scout",
    "groundsman": "Groundsman", "commercial": "Commercial manager", "academy": "Academy director",
}
STAFF_EFFECT = {
    "head_coach": "morale, cohesion, mental progression",
    "forwards": "forwards' progression, set piece",
    "backs": "backs' progression, kicking",
    "fitness": "weekly recovery, physical decline, injury rate",
    "medical": "injury length",
    "analyst": "scouting accuracy, opposition preview, rental forecast",
    "groundsman": "pitch recovery and wear",
    "commercial": "sponsor offers, merchandise, rental forecast",
    "academy": "youth intake quality and size",
}


def staff_wage(T, skill):
    return round(T["staff_wage_per_skill"] * skill * (1 + max(0, skill - 12) * 0.12))


def make_staff(career, role, skill, rng):
    names = career.data.get("name_pool", {})
    first = rng.choice(names.get("first") or ["Alex"])
    last = rng.choice(names.get("last") or ["Martin"])
    return {"role": role, "name": f"{first} {last}", "skill": int(skill), "wage": staff_wage(career.T, skill),
            "age": rng.randint(32, 64), "until": int(career.season) + rng.randint(0, 2)}


def initial_staff(career, club, rng):
    base = 8 + (club["reputation"] - 75) / 3.0
    return {role: make_staff(career, role, max(3, min(18, round(base + rng.uniform(-3, 3)))), rng)
            for role in STAFF_ROLES}


def staff_pool(career, rng, n=14):
    out = []
    for i in range(n):
        role = rng.choice(list(STAFF_ROLES))
        out.append(dict(make_staff(career, role, rng.choice((6, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18)), rng),
                        id=f"s{career.data['season']}_{i}_{rng.randint(0, 99999)}"))
    return out


def skill(club, role) -> int:
    return int((club.get("staff") or {}).get(role, {}).get("skill", 8))


# ── facilities and pitch ──────────────────────────────────────────────────
FACILITIES = {
    "training": ("Training ground", 3, "progression of every player"),
    "medical": ("Medical centre", 3, "injury length"),
    "academy": ("Academy", 3, "youth intake"),
    "hospitality": ("Hospitality boxes", 3, "revenue per spectator"),
    "drainage": ("Drainage", 1, "less mud, less rain wear"),
    "irrigation": ("Irrigation", 1, "no hard summer pitch"),
    "heating": ("Under-soil heating", 1, "no frozen pitch"),
    "lights": ("Grow lights", 1, "winter pitch recovery"),
    "hybrid": ("Hybrid surface", 1, "half the wear"),
    "synthetic": ("Synthetic surface", 1, "no wear, no mud; fans dislike it"),
    "expansion": ("Stand expansion (+seats)", 4, "capacity, built over the off-season"),
}


def initial_facilities(club):
    lvl = 1 if club["reputation"] >= 80 else 0
    return {"training": lvl, "medical": lvl, "academy": lvl, "hospitality": lvl, "drainage": 1 if lvl else 0,
            "irrigation": 0, "heating": 0, "lights": 0, "hybrid": 0, "synthetic": 0, "expansion": 0,
            "building": [], "spent": 0}


def facility_cost(T, key, level):
    return round(T["facility_cost"][key] * (1 + 0.6 * level))


def surface(club):
    f = club.get("facilities") or {}
    return "synthetic" if f.get("synthetic") else "hybrid" if f.get("hybrid") else "grass"


def southern(country):
    return str(country or "").lower() in ("south africa", "new zealand", "australia", "americas", "argentina",
                                          "asia pacific")


def pitch_week(career, club):
    """Weekly growth of the home pitch."""
    T = career.T
    pitch = club.setdefault("pitch", {"health": 80.0})
    month = career.today.month
    if southern(club.get("country")):
        month = (month + 5) % 12 + 1
    grow = T["pitch_growth"][month - 1]
    f = club.get("facilities") or {}
    if f.get("lights") and month in (11, 12, 1, 2):
        grow += 2.5
    if month in (6, 7, 8) and not f.get("irrigation"):
        grow *= 0.6
    grow *= 1 + T["groundsman_effect"] * (skill(club, "groundsman") - 10)
    if surface(club) == "synthetic":
        pitch["health"] = 95.0
        return
    pitch["health"] = round(min(100.0, max(5.0, pitch["health"] + grow)), 1)


def pitch_wear(career, club, forecast):
    T = career.T
    pitch = club.setdefault("pitch", {"health": 80.0})
    s = surface(club)
    if s == "synthetic":
        return 0.0
    wear = T["pitch_wear"]
    if forecast.get("precip") == "rain":
        wear += T["pitch_wear_heavy"] if forecast.get("heavy") else T["pitch_wear_rain"]
        if (club.get("facilities") or {}).get("drainage"):
            wear -= 3
    wear *= 0.5 if s == "hybrid" else 1.0
    wear *= max(0.5, 1 - 0.04 * (skill(club, "groundsman") - 10))
    pitch["health"] = round(max(5.0, pitch["health"] - wear), 1)
    return wear


WET_STEPS = ["best", "norm", "soggy", "light_Mud", "muddy", "muddier"]
DRY_STEPS = ["best", "norm", "dry", "hard"]


def pitch_condition(club, forecast):
    """The weather's pitch condition moved by the turf's health and the
    club's surface (what the game's texture would be)."""
    cond = forecast.get("condition", "norm")
    if club is None:
        return cond
    s = surface(club)
    if s == "synthetic":
        return "best"
    health = (club.get("pitch") or {}).get("health", 80)
    f = club.get("facilities") or {}
    if cond in WET_STEPS:
        i = WET_STEPS.index(cond)
        if health >= 80:
            i -= 1
        elif health < 40:
            i += 2
        elif health < 60:
            i += 1
        if f.get("drainage") or s == "hybrid":
            i -= 1
        return WET_STEPS[max(0, min(len(WET_STEPS) - 1, i))]
    if cond in DRY_STEPS:
        i = DRY_STEPS.index(cond)
        if health < 50:
            i += 1
        if f.get("irrigation"):
            i -= 1
        return DRY_STEPS[max(0, min(len(DRY_STEPS) - 1, i))]
    if cond in ("frosty", "snow") and f.get("heating"):
        return "norm"
    return cond


def condition_effect(cond):
    """(rating multiplier for speed/agility/handling, injury multiplier)."""
    return {"muddier": (0.94, 1.0), "muddy": (0.96, 1.0), "light_Mud": (0.98, 1.0), "soggy": (0.98, 1.0),
            "hard": (1.0, 1.35), "dry": (1.0, 1.1), "frosty": (0.98, 1.3)}.get(cond, (1.0, 1.0))


def dirt_level(cond):
    return {"muddier": "Very_High", "muddy": "High", "light_Mud": "Medium", "soggy": "Medium"}.get(cond, "Low")


def texture_name(t, fixture, club, cond, ds=None):
    fc_stadium = weather.stadium_info(t, fixture, ds)
    region = weather.region_of(weather.climate_of(fc_stadium))
    env = weather.forecast(t, fixture, ds).get("environment", "day")
    if club is not None and surface(club) in ("synthetic", "hybrid"):
        return "Mod_08_synthetic_d" if surface(club) == "synthetic" else "Mod_08_hybrid_d"
    return weather.pitch_texture(cond, env, region, tuple(fc_stadium.get("pitches") or ()))


# ── attendance ────────────────────────────────────────────────────────────

def demand(career, club, fixture, t, venue_capacity, rental=None, presale_boost=0.0, price=None):
    """Expected spectators (before the capacity cap) and the factors."""
    T = career.T
    opp_id = fixture.away if fixture.home == club["id"] else fixture.home
    opp = career.clubs.get(opp_id) or {}
    base = T["base_support_per_pop"] * club.get("popularity", 40)
    factors = {}
    league = career.league
    pos = None
    if league is not None and t is league:
        from app.tournament import standings
        stage = league.stages[0]
        tab = standings.group_table(league, stage, stage.groups[0]) if stage.groups else []
        ids = [r.team_id for r in tab]
        if club["id"] in ids and any(f.played for f in league.fixtures):
            pos = ids.index(club["id"]) + 1
    form = 1.0
    if pos is not None:
        n = max(2, len(league.teams))
        form = 1.15 - 0.3 * (pos - 1) / (n - 1)
    factors["form"] = round(form, 2)
    of = 0.85 + 0.25 * max(0, (opp.get("reputation", 75) - 70)) / 25.0
    if opp.get("country") == club.get("country") and opp.get("region") == club.get("region") and opp.get("region"):
        of *= T["derby_bonus"]
    factors["opponent"] = round(of, 2)
    comp = T["final_bonus"] if fixture.final else T["knockout_bonus"] if fixture.knockout else 1.0
    factors["stakes"] = comp
    fc = weather.forecast(t, fixture, career.ds)
    wf = 1.0
    if fc.get("roof_closed"):
        wf = T["roof_bonus"]
    elif fc.get("precip") != "none":
        wf = T["rain_factor"]
    elif fc.get("temp", 12) < 5:
        wf = T["cold_factor"]
    factors["weather"] = wf
    ref = T["ticket_reference"] * club.get("price_scale", 1.0)
    price = price if price is not None else club.get("ticket_price", ref)
    ratio = price / ref
    e = T["price_elasticity"] if ratio <= 1.3 else T["price_elasticity_far"]
    pf = ratio ** (-e)
    factors["price"] = round(pf, 2)
    comfort = 1.0 + 0.03 * (club.get("facilities") or {}).get("hospitality", 0)
    if surface(club) == "synthetic":
        comfort *= 0.97
    factors["comfort"] = round(comfort, 2)
    d = base * form * of * comp * wf * pf * comfort
    if rental:
        far = T["rental_distance_same_country"] if rental.get("same_country", True) else T["rental_distance_abroad"]
        nov = T["rental_novelty"] * (T["rental_novelty_decay"] ** career.data.get("rental_count", 0))
        big = 1.0 + 0.6 * max(0, (opp.get("reputation", 75) - 80)) / 15.0 + (0.5 if fixture.knockout else 0)
        extra = max(0.0, nov - 1.0 + (big - 1.0) * T["rental_big_game_weight"]) * T["rental_event_weight"]
        d = d * far + base * extra
        factors.update({"distance": far, "novelty": round(nov, 2), "big_game": round(big, 2)})
    d *= 1.0 + presale_boost
    return max(300.0, d), factors


def attendance(career, club, fixture, t, rng):
    """Spectators at a home match of `club`, with money in and out."""
    T = career.T
    rental = career.data["rentals"].get(fixture.id)
    sid = rental["stadium_id"] if rental else club.get("stadium_id")
    stadium = career.ds.stadiums.get(str(sid)) or {}
    cap = rental["capacity"] if rental else club.get("capacity", capacity_of(stadium))
    boost = (rental or {}).get("presale_boost", 0.0)
    exp, factors = demand(career, club, fixture, t, cap, rental, boost,
                          price=(rental or {}).get("price"))
    real = exp * rng.uniform(0.85, 1.15)
    att = int(min(cap, real))
    price = (rental or {}).get("price", club.get("ticket_price", T["ticket_reference"]))
    st_share = 0.0 if rental else min(att, cap * T["season_ticket_share"] * min(1.0, club.get("popularity", 40) / 60))
    gate = ((att - st_share) * price + st_share * price * T["season_ticket_discount"]) / 1000.0
    hosp = att * T["hospitality_per_head"] * (club.get("facilities") or {}).get("hospitality", 0) / 1000.0
    if rental:
        venue_cut = gate * T["rental_gate_share"]
        costs = att * T["rental_per_head_cost"] / 1000.0 + rental["fee"] * (1 - T["rental_deposit_share"]) \
            + T["rental_logistics"]
        hosp *= 0.5
    else:
        venue_cut = 0.0
        costs = att * T["per_head_cost"] / 1000.0
    fill = att / float(cap)
    crowd = "full" if fill >= 0.85 else "busy" if fill >= 0.6 else "half" if fill >= 0.35 else "sparse"
    return {"attendance": att, "capacity": cap, "fill": round(fill, 3), "crowd": crowd,
            "stadium_id": str(sid), "stadium": stadium.get("name", str(sid)), "expected": int(exp),
            "turned_away": max(0, int(real - cap)), "price": price, "factors": factors,
            "gate": round(gate, 1), "hospitality": round(hosp, 1), "venue_cut": round(venue_cut, 1),
            "costs": round(costs, 1), "rental": bool(rental),
            "net": round(gate + hosp - venue_cut - costs, 1)}


def rental_forecast(career, club, fixture, t, stadium_id, price):
    T = career.T
    st = career.ds.stadiums.get(str(stadium_id)) or {}
    cap = capacity_of(st)
    rental = {"stadium_id": str(stadium_id), "capacity": cap,
              "same_country": str(st.get("country", "")).lower() == str(club.get("country", "")).lower(),
              "fee": round(T["rental_fee_per_seat"] * cap / 1000.0 * 10, 1), "price": price}
    exp, factors = demand(career, club, fixture, t, cap, rental, 0.0, price=price)
    width = max(0.08, 0.35 - 0.015 * (skill(club, "analyst") + skill(club, "commercial") - 20)
                - 0.03 * min(3, career.data.get("rental_count", 0)))
    net_per_head = price * (1 - T["rental_gate_share"]) / 1000.0 + T["hospitality_per_head"] * \
        (club.get("facilities") or {}).get("hospitality", 0) * 0.5 / 1000.0 - T["rental_per_head_cost"] / 1000.0
    fixed = rental["fee"] + T["rental_logistics"]
    breakeven = int(fixed / net_per_head) if net_per_head > 0 else None

    def profit(n):
        n = min(cap, n)
        return round(n * net_per_head - fixed, 1)

    own = attendance_preview(career, club, fixture, t)
    lo, hi = exp * (1 - width), exp * (1 + width)
    p_loss = None
    if breakeven is not None:
        # share of the band below break-even (uniform band)
        p_loss = 1.0 if breakeven >= hi else 0.0 if breakeven <= lo else (breakeven - lo) / (hi - lo)
    return {"stadium_id": str(stadium_id), "stadium": st.get("name"), "capacity": cap, "fee": rental["fee"],
            "same_country": rental["same_country"], "expected": int(min(cap, exp)),
            "low": int(min(cap, lo)), "high": int(min(cap, hi)), "breakeven": breakeven,
            "profit_expected": profit(exp), "profit_low": profit(lo), "profit_high": profit(hi),
            "loss_chance": round(p_loss, 2) if p_loss is not None else None,
            "home_net_expected": own["net"], "factors": factors, "deposit": round(rental["fee"] * T["rental_deposit_share"], 1)}


def attendance_preview(career, club, fixture, t):
    import random
    return attendance(career, club, fixture, t, random.Random(0))


# ── sponsors ──────────────────────────────────────────────────────────────
SPONSOR_NAMES = ["Atlas Assurance", "Volta Energy", "Nordic Freight", "Crestline Bank", "Helix Telecom",
                 "Orbit Airlines", "Granite Build", "Solace Water", "Pinnacle Motors", "Ember Coffee",
                 "Quartz Software", "Harbour Logistics", "Meridian Health", "Silverline Rail", "Tidal Beer",
                 "Copperleaf Foods", "Aurora Mobile", "Vertex Sportswear", "Kestrel Bikes", "Bluefin Seafood",
                 "Oakridge Homes", "Lumen Lighting", "Falcon Security", "Riverstone Wines", "Zephyr Tyres"]
SLOT_SURFACE = {"shirt": "kit chest (kit texture)", "kit_supplier": "kit style + merch",
                "naming": "stadium name, giant screen", "boards": "ad boards (adboards.py)",
                "pitch_logo": "pitch logo (pitch_logos.py)", "pads": "post pads (stadium_dressing.py)",
                "screen": "giant screen strip (stadium_screen.py)"}
BONUS_KINDS = {"win": "per win", "try_bonus": "per try-bonus point", "top6": "finish in the top 6",
               "title": "win the league", "home_sellout": "per sold-out home match"}


def prestige(career, club) -> float:
    return club["reputation"] * 0.6 + club.get("popularity", 40) * 0.4


def sponsor_offers(career, club, rng, n=4):
    T = career.T
    taken = {s["slot"] for s in club.get("sponsors", [])}
    free = [s for s in T["sponsor_slots"] if s not in taken] or list(T["sponsor_slots"])
    pres = prestige(career, club)
    market = club.get("price_scale", 1.0)
    out = []
    for i in range(n):
        slot = rng.choice(free)
        base = T["sponsor_slots"][slot] * (pres / 70.0) ** 2.2 * market
        base *= 1 + 0.04 * (skill(club, "commercial") - 10)
        value = base * rng.uniform(0.8, 1.2)
        bonus_share = T["sponsor_bonus_share"] * rng.uniform(0.5, 1.4)
        fixed = round(value * (1 - bonus_share))
        kind = rng.choice(list(BONUS_KINDS))
        if kind in ("win", "try_bonus", "home_sellout"):
            per = round(value * bonus_share / 12.0, 1)
        else:
            per = round(value * bonus_share * (3 if kind == "title" else 1.5))
        out.append({"id": f"o{career.season}_{rng.randint(0, 10 ** 9)}", "name": rng.choice(SPONSOR_NAMES),
                    "slot": slot, "surface": SLOT_SURFACE[slot], "fixed": fixed,
                    "bonus": {"kind": kind, "label": BONUS_KINDS[kind], "amount": per},
                    "years": rng.choice((1, 2, 2, 3)), "expires": career.data["date"]})
    return out


# ── finance ───────────────────────────────────────────────────────────────

def payroll(career, club_id) -> float:
    total = 0.0
    for pid in career.clubs[club_id]["squad"]:
        c = career.cc(pid)
        total += c.get("contract", {}).get("wage", 0)
    return round(total)


def cap_room(career, club_id) -> float:
    club = career.clubs[club_id]
    cap = club.get("cap", 0)
    academy = sum(1 for pid in club["squad"] if career.cc(pid).get("academy")
                  and int(career.today.year) - int(career.cc(pid).get("born", 2000)) <= 23)
    credit = min(6, academy) * career.T["academy_credit"]
    return round(cap + credit - payroll(career, club_id))


def staff_cost(club) -> float:
    return sum(s.get("wage", 0) for s in (club.get("staff") or {}).values())


def running_cost_week(career, club_id) -> float:
    club = career.clubs[club_id]
    upkeep = (club.get("facilities") or {}).get("spent", 0) * career.T["facility_upkeep"]
    return (payroll(career, club_id) + staff_cost(club) + upkeep) / 52.0


def merch_week(career, club) -> float:
    return career.T["merch_per_popularity"] * club.get("popularity", 40) / 52.0
