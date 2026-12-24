"""
career/club.py — running a club: staff, facilities, stadium and pitch,
attendance and tickets, the four upgrade tracks, sponsors and finance.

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


# ── the four upgrade tracks ──────────────────────────────────────────────
# A club invests in four things, level 0..5. Everything the engine reads
# (staff skills, facility levels) is derived from them (apply_tracks), so
# the formulas of progression, injuries, the pitch and the crowd stay.
TRACKS = {
    "training": ("Training", "player growth"),
    "medical": ("Medical", "fewer injuries"),
    "academy": ("Academy", "young talent"),
    "stadium": ("Stadium", "pitch and crowd"),
}
TRACK_MAX = 5
STADIUM_SEATS = {3: 2500, 5: 2500}        # seats added when the stadium reaches these levels


def staff_wage(T, skill):
    return round(T["staff_wage_per_skill"] * skill * (1 + max(0, skill - 12) * 0.12))


def _skill(level):
    return round(6 + 2.4 * level)


def initial_tracks(club, rng=None):
    """Levels from the club's standing (reputation 70 -> 1, 90 -> 3)."""
    base = max(0, min(3, round((club["reputation"] - 66) / 8.0)))
    out = {}
    for key in TRACKS:
        jitter = rng.choice((-1, 0, 0, 1)) if rng else 0
        out[key] = max(0, min(4, base + jitter))
    return out


def apply_tracks(club, T=None):
    """club["staff"] and club["facilities"] from club["tracks"]."""
    tr = club.setdefault("tracks", {k: 1 for k in TRACKS})
    tl, ml, al, sl = (int(tr.get(k, 0)) for k in ("training", "medical", "academy", "stadium"))
    roles = {"head_coach": tl, "forwards": tl, "backs": tl, "fitness": (tl + ml) / 2.0, "medical": ml,
             "academy": al, "groundsman": sl, "commercial": sl}
    staff = {}
    for role, lvl in roles.items():
        sk = _skill(lvl)
        staff[role] = {"role": role, "skill": sk, "wage": staff_wage(T, sk) if T else 0}
    club["staff"] = staff
    fac = club.get("facilities") or {}
    third = lambda lvl: -(-lvl * 3 // 5)          # ceil(level x 3 / 5): 0..3
    fac.update({"training": third(tl), "medical": third(ml), "academy": third(al),
                "drainage": int(sl >= 1), "lights": int(sl >= 2), "irrigation": int(sl >= 3),
                "heating": int(sl >= 4), "hybrid": int(sl >= 4),
                "hospitality": int(sl >= 2) + int(sl >= 3) + int(sl >= 5)})
    fac.setdefault("spent", 0)
    fac.setdefault("building", [])
    fac["synthetic"] = 0
    club["facilities"] = fac
    return club


def skill(club, role) -> int:
    return int((club.get("staff") or {}).get(role, {}).get("skill", 8))


def track_cost(T, key, level):
    return round(T["track_cost"][key] * (1 + 0.5 * level))


def track_building(club, key):
    return any(j["key"] == key for j in (club.get("facilities") or {}).get("building", []))


def upgrade_track(career, cid, key):
    """One level up: paid now; the stadium's works finish over the summer."""
    club = career.clubs[cid]
    lvl = int(club.setdefault("tracks", {}).get(key, 0))
    if lvl >= TRACK_MAX or track_building(club, key):
        return {"ok": False, "text": "Not available."}
    cost = track_cost(career.T, key, lvl)
    if club["finance"]["cash"] < cost:
        return {"ok": False, "text": "Not enough funds."}
    career.ledger(cid, -cost, "facilities")
    fac = club["facilities"]
    fac["spent"] = fac.get("spent", 0) + cost
    name = TRACKS[key][0]
    if key == "stadium":
        fac.setdefault("building", []).append({"key": key, "ready": int(career.season) + 1})
        text = f"{name} works start: ready next season."
    else:
        club["tracks"][key] = lvl + 1
        apply_tracks(club, career.T)
        text = f"{name} upgraded to level {lvl + 1}."
    if cid == career.user_club:
        career.news(text, "facility", [cid])
    return {"ok": True, "text": text}


def finish_works(career, cid):
    """Season start: the stadium works paid for last season are done."""
    club = career.clubs[cid]
    fac = club.get("facilities") or {}
    for job in list(fac.get("building", [])):
        if job["ready"] <= int(career.season):
            fac["building"].remove(job)
            lvl = int(club["tracks"].get(job["key"], 0)) + 1
            club["tracks"][job["key"]] = lvl
            if job["key"] == "stadium":
                club["capacity"] = club.get("capacity", 15000) + STADIUM_SEATS.get(lvl, 0)
            apply_tracks(club, career.T)
            if cid == career.user_club:
                career.news(f"{TRACKS[job['key']][0]} works finished: level {lvl}.", "facility", [cid])


def auto_price(career, club):
    """Season start: the ticket price follows last season's crowds (+10 % when
    full, -10 % when half empty), between 0.8 and 1.3 times the fair price."""
    ref = career.T["ticket_reference"] * club.get("price_scale", 1.0)
    fills = club.pop("fills", [])
    price = club.get("ticket_price", ref)
    if fills:
        fill = sum(fills) / len(fills)
        price *= 1.1 if fill >= 0.95 else 0.9 if fill < 0.6 else 1.0
    club["ticket_price"] = round(max(0.8 * ref, min(1.3 * ref, price)), 1)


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

def demand(career, club, fixture, t, venue_capacity, price=None):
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
    return max(300.0, d), factors


def attendance(career, club, fixture, t, rng):
    """Spectators at a home match of `club`, with money in and out."""
    T = career.T
    sid = club.get("stadium_id")
    stadium = career.ds.stadiums.get(str(sid)) or {}
    cap = club.get("capacity", capacity_of(stadium))
    exp, factors = demand(career, club, fixture, t, cap)
    real = exp * rng.uniform(0.85, 1.15)
    att = int(min(cap, real))
    price = club.get("ticket_price", T["ticket_reference"])
    st_share = min(att, cap * T["season_ticket_share"] * min(1.0, club.get("popularity", 40) / 60))
    gate = ((att - st_share) * price + st_share * price * T["season_ticket_discount"]) / 1000.0
    hosp = att * T["hospitality_per_head"] * (club.get("facilities") or {}).get("hospitality", 0) / 1000.0
    costs = att * T["per_head_cost"] / 1000.0
    fill = att / float(cap)
    crowd = "full" if fill >= 0.85 else "busy" if fill >= 0.6 else "half" if fill >= 0.35 else "sparse"
    return {"attendance": att, "capacity": cap, "fill": round(fill, 3), "crowd": crowd,
            "stadium_id": str(sid), "stadium": stadium.get("name", str(sid)), "expected": int(exp),
            "turned_away": max(0, int(real - cap)), "price": price, "factors": factors,
            "gate": round(gate, 1), "hospitality": round(hosp, 1), "venue_cut": 0.0,
            "costs": round(costs, 1), "net": round(gate + hosp - costs, 1)}


def attendance_preview(career, club, fixture, t):
    import random
    return attendance(career, club, fixture, t, random.Random(0))


# ── sponsors ──────────────────────────────────────────────────────────────
SPONSOR_NAMES = ["Atlas Assurance", "Volta Energy", "Nordic Freight", "Crestline Bank", "Helix Telecom",
                 "Orbit Airlines", "Granite Build", "Solace Water", "Pinnacle Motors", "Ember Coffee",
                 "Quartz Software", "Harbour Logistics", "Meridian Health", "Silverline Rail", "Tidal Beer",
                 "Copperleaf Foods", "Aurora Mobile", "Vertex Sportswear", "Kestrel Bikes", "Bluefin Seafood",
                 "Oakridge Homes", "Lumen Lighting", "Falcon Security", "Riverstone Wines", "Zephyr Tyres"]
SLOT_NAMES = {"shirt": "Main sponsor", "kit_supplier": "Kit", "naming": "Stadium name", "boards": "Ad boards",
              "pitch_logo": "Pitch logo", "pads": "Post pads", "screen": "Big screen"}
MAIN_SLOT = "shirt"
BONUS_KINDS = {"win": "per win", "try_bonus": "per try bonus", "top6": "top 6 finish",
               "title": "league title", "home_sellout": "per home sell-out"}


def prestige(career, club) -> float:
    return club["reputation"] * 0.6 + club.get("popularity", 40) * 0.4


def sponsor_offers(career, club, rng, n=4, slot=None, bonus=True):
    """`n` offers for `slot` (else random free slots). Only the main
    sponsor's deal carries a bonus clause by default for the user's club."""
    T = career.T
    taken = {s["slot"] for s in club.get("sponsors", [])}
    free = [s for s in T["sponsor_slots"] if s not in taken] or list(T["sponsor_slots"])
    pres = prestige(career, club)
    market = club.get("price_scale", 1.0)
    out = []
    names = list(SPONSOR_NAMES)
    rng.shuffle(names)
    for i in range(n):
        sl = slot or rng.choice(free)
        base = T["sponsor_slots"][sl] * (pres / 70.0) ** 2.2 * market
        base *= 1 + 0.04 * (skill(club, "commercial") - 10)
        value = base * rng.uniform(0.8, 1.2)
        offer = {"id": f"o{career.season}_{rng.randint(0, 10 ** 9)}", "name": names[i % len(names)],
                 "slot": sl, "years": rng.choice((1, 2, 2, 3)), "bonus": None, "fixed": round(value)}
        if bonus:
            bonus_share = T["sponsor_bonus_share"] * rng.uniform(0.5, 1.4)
            offer["fixed"] = round(value * (1 - bonus_share))
            kind = rng.choice(list(BONUS_KINDS))
            if kind in ("win", "try_bonus", "home_sellout"):
                per = round(value * bonus_share / 12.0, 1)
            else:
                per = round(value * bonus_share * (3 if kind == "title" else 1.5))
            offer["bonus"] = {"kind": kind, "label": BONUS_KINDS[kind], "amount": per}
        out.append(offer)
    return out


def fill_sponsors(career, cid, rng):
    """Every free slot gets a deal (the user's main sponsor is chosen, not
    filled: a choice of three is put up instead)."""
    club = career.clubs[cid]
    club.setdefault("sponsors", [])
    user = cid == career.user_club
    taken = {s["slot"] for s in club["sponsors"]}
    for sl in career.T["sponsor_slots"]:
        if sl in taken:
            continue
        if user and sl == MAIN_SLOT:
            career.data["sponsor_choice"] = sponsor_offers(career, club, rng, 3, slot=MAIN_SLOT)
            continue
        o = sponsor_offers(career, club, rng, 1, slot=sl, bonus=not user)[0]
        o["until"] = int(career.season) + o["years"] - 1
        club["sponsors"].append(o)


def main_sponsor(club):
    return next((s for s in club.get("sponsors", []) if s["slot"] == MAIN_SLOT), None)


def choose_main_sponsor(career, offer_id=None):
    """The user signs one of the main-sponsor offers (None: the best)."""
    offers = career.data.get("sponsor_choice") or []
    if not offers:
        return {"ok": False, "text": "No offer."}
    o = next((x for x in offers if x["id"] == offer_id), None) if offer_id else \
        max(offers, key=lambda x: x["fixed"] + 10 * ((x.get("bonus") or {}).get("amount") or 0))
    if o is None:
        return {"ok": False, "text": "Gone."}
    club = career.clubs[career.user_club]
    o = dict(o, until=int(career.season) + o["years"] - 1)
    club["sponsors"] = [s for s in club.get("sponsors", []) if s["slot"] != MAIN_SLOT] + [o]
    career.data["sponsor_choice"] = []
    career.news(f"{o['name']} is the new main sponsor ({o['years']} season{'s' if o['years'] > 1 else ''}).",
                "sponsor", [career.user_club])
    return {"ok": True, "text": f"{o['name']} signed."}


# ── finance ───────────────────────────────────────────────────────────────

LEDGER_GROUPS = {
    "Matchday": ("matchday", "merchandise"),
    "TV & prizes": ("broadcast", "league merit", "prize money"),
    "Sponsors": ("sponsors", "sponsor bonus"),
    "Transfers": ("transfer fees",),
    "Wages & costs": ("wages & running costs", "travel", "signing & agent fees", "contract pay-offs",
                      "staff pay-offs", "facilities", "venue rental", "marketing", "scouting"),
}


def ledger_group(what):
    for group, kinds in LEDGER_GROUPS.items():
        if what in kinds:
            return group
    return "Other"


def grouped(lines):
    """{group: amount} of a season's {category: amount} (only groups used)."""
    out = {}
    for what, amount in (lines or {}).items():
        g = ledger_group(what)
        out[g] = round(out.get(g, 0) + amount)
    return out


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
