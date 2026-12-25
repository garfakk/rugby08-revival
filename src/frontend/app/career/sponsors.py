"""
career/sponsors.py — who pays to be seen at your ground.

Every spot is one the match shows: the ad boards (the main sponsor's and
three more), the pitch logos, placed by you, the post pads, the ball. The centre of the
pitch is the competition's own logo. A popular club has room for more pitch
sponsors, four at most. A free spot earns nothing and stays blank in the game. Three offers wait for each one,
new every month:

  steady   a fixed fee, the highest
  bonus    less, and more with what you win
  long     three seasons, a part paid at once

LED boards (ground.py) make the ad boards worth more. The AI clubs' spots
fill by themselves.

club["sponsors"]: [{slot, name, fixed, until, years, bonus, now}];
club["pitch_spots"]: {slot: {x, z, angle}}, metres from the halfway spot.
"""
from . import brands
from . import club as C

MAIN = C.MAIN_SLOT
SPOTS = {MAIN: "Main sponsor", "board_1": "Ad boards", "board_2": "Ad boards", "board_3": "Ad boards",
         "pitch_1": "Pitch logo", "pitch_2": "Pitch logo", "pitch_3": "Pitch logo", "pitch_4": "Pitch logo",
         "pads": "Post pads", "ball": "Match ball"}
BOARDS = (MAIN, "board_1", "board_2", "board_3")
PITCH = {"pitch_1": {"x": 0.0, "z": 28.0, "angle": 0.0}, "pitch_2": {"x": 0.0, "z": -28.0, "angle": 0.0},
         "pitch_3": {"x": -20.0, "z": 0.0, "angle": 0.0}, "pitch_4": {"x": 20.0, "z": 0.0, "angle": 0.0}}
LONG, SHORT = 10.0, 5.0                 # a logo on the grass, metres
CENTRE = 14.0                           # the competition's, on the halfway spot
#: the popularity a spot asks for
NEEDS = {"pitch_1": 0, "pitch_2": 45, "pitch_3": 60, "pitch_4": 75, "ball": 35}
HALF_WIDTH, HALF_LENGTH = 34.0, 49.0
KINDS = ("steady", "bonus", "long")
#: the spots of the saves from before they were all in the match
OLD_SPOTS = {"boards": "board_1", "kit_supplier": "board_2", "naming": "board_3", "pitch_logo": "pitch_1",
             "screen": "pitch_2"}


def ensure(career):
    """Older saves: every deal goes on, at a spot of today."""
    for club in career.clubs.values():
        for s in club.get("sponsors", []):
            s["slot"] = OLD_SPOTS.get(s["slot"], s["slot"])
    career.data.pop("sponsor_choice", None)


def deal(club, spot):
    return next((s for s in club.get("sponsors", []) if s["slot"] == spot), None)


def locked(club, spot):
    return club.get("popularity", 40) < NEEDS.get(spot, 0)


def free(career):
    club = career.clubs.get(career.user_club) or {}
    return [s for s in SPOTS if deal(club, s) is None and not locked(club, s)] if club else []


def worth(career, club, spot):
    """k a season of a spot for the club, before an offer's own terms."""
    k = career.T["sponsor_spots"][spot] * (C.prestige(career, club) / 70.0) ** 2.2 * club.get("price_scale", 1.0)
    if spot in BOARDS[1:] and (club.get("ground") or {}).get("led"):
        k *= career.T["led_boards"]
    return k * (1 + 0.04 * (C.skill(club, "commercial") - 10))


def _offer(career, spot, kind, name, value, rng):
    o = {"slot": spot, "kind": kind, "name": name, "years": rng.choice((1, 2)), "bonus": None, "now": 0,
         "fixed": round(value)}
    if kind == "bonus":
        what = rng.choice(("win", "try_bonus", "home_sellout"))
        o["fixed"] = round(value * 0.65)
        o["bonus"] = {"kind": what, "label": C.BONUS_KINDS[what], "amount": max(1, round(value * 0.6 / 12.0))}
    elif kind == "long":
        o.update(years=3, fixed=round(value * 0.8), now=round(value * 0.4))
    return o


def offers(career, spot):
    """The three offers of the month for a spot, the same until it ends."""
    club = career.clubs[career.user_club]
    if spot not in SPOTS or deal(club, spot) or locked(club, spot):
        return []
    rng = career.rng("sponsor", career.user_club, spot, career.data["date"][:7])
    here = {s["name"] for s in club.get("sponsors", [])}
    names = [n for n in brands.names_for(club, rng) if n not in here]
    value = worth(career, club, spot)
    return [_offer(career, spot, kind, names[i], value * rng.uniform(0.9, 1.1), rng) for i, kind in enumerate(KINDS)]


def sign(career, spot, kind):
    o = next((x for x in offers(career, spot) if x["kind"] == kind), None)
    if o is None:
        return {"ok": False, "text": "Gone."}
    club = career.clubs[career.user_club]
    o["until"] = int(career.season) + o["years"] - 1
    club.setdefault("sponsors", []).append(o)
    if spot in PITCH:
        club.setdefault("pitch_spots", {})[spot] = open_place(club, spot)
    if o["now"]:
        career.ledger(career.user_club, o["now"], "sponsors")
    career.news(f"{o['name']} signs: {SPOTS[spot].lower()}.", "sponsor", [career.user_club])
    return {"ok": True, "text": f"{o['name']} signed."}


def sign_all(career):
    """The best fixed fee for every free spot (a season played by itself)."""
    for spot in free(career):
        sign(career, spot, "steady")


def fill(career, cid, rng):
    """An AI club's free spots get a deal. Yours stay free."""
    club = career.clubs[cid]
    club.setdefault("sponsors", [])
    if cid == career.user_club:
        return
    here = {s["name"] for s in club["sponsors"]}
    names = [n for n in brands.names_for(club, rng) if n not in here]
    for i, spot in enumerate(s for s in SPOTS if deal(club, s) is None and not locked(club, s)):
        o = _offer(career, spot, "steady", names[i], worth(career, club, spot) * rng.uniform(0.85, 1.15), rng)
        o["until"] = int(career.season) + rng.choice((0, 1, 1, 2))
        club["sponsors"].append(o)


def season_start(career, cid, rng, poor=False):
    """Deals that ended go; a poor season makes AI clubs lose some more.
    Returns the names of yours that left."""
    club = career.clubs[cid]
    user, kept, left = cid == career.user_club, [], []
    for s in club.get("sponsors", []):
        if int(s.get("until", 0)) >= int(career.season) and (user or not (poor and rng.random() < 0.4)):
            kept.append(s)
        else:
            left.append(s["name"])
    club["sponsors"] = kept
    if user and left:
        career.news(f"Sponsors leaving: {', '.join(left)}.", "sponsor", [cid])
    fill(career, cid, rng)
    return left if user else []


# ── on the pitch ──────────────────────────────────────────────────────────

def place_of(club, spot):
    return {**PITCH[spot], **((club.get("pitch_spots") or {}).get(spot) or {})}


def footprint(angle):
    """Half a logo's reach (across, along) the pitch, metres."""
    return (LONG / 2, SHORT / 2) if round(angle / 90.0) % 2 else (SHORT / 2, LONG / 2)


def fit(x, z, angle):
    """A place inside the field, on the metre, a quarter turn at a time."""
    across, along = footprint(angle)
    x = max(across - HALF_WIDTH, min(HALF_WIDTH - across, float(round(x))))
    z = max(along - HALF_LENGTH, min(HALF_LENGTH - along, float(round(z))))
    return {"x": x, "z": z, "angle": float(round(angle / 90.0) * 90 % 360)}


def clash(club, spot, x, z, angle):
    """The place would paint a logo over the competition's or another one."""
    across, along = footprint(angle)
    boxes = [(0.0, 0.0, CENTRE / 2, CENTRE / 2)]
    for s in PITCH:
        if s != spot and deal(club, s):
            p = place_of(club, s)
            boxes.append((p["x"], p["z"], *footprint(p["angle"])))
    return any(abs(x - bx) < across + bw and abs(z - bz) < along + bl for bx, bz, bw, bl in boxes)


def open_place(club, spot):
    """Where a new logo starts: its usual place, or the nearest free one."""
    p = place_of(club, spot)
    if not clash(club, spot, **p):
        return p
    spots = [(float(x), float(z)) for x in range(-30, 31, 5) for z in range(-44, 45, 4)]
    x, z = min((q for q in spots if not clash(club, spot, *q, 0.0)),
               key=lambda q: (q[0] - p["x"]) ** 2 + (q[1] - p["z"]) ** 2, default=(p["x"], p["z"]))
    return {"x": x, "z": z, "angle": 0.0}


def place(career, spot, x, z, angle=0.0):
    club = career.clubs[career.user_club]
    if spot not in PITCH:
        return {"ok": False, "text": "Not available."}
    p = fit(x, z, angle)
    if clash(club, spot, **p):
        return {"ok": False, "text": "Too close to another logo."}
    club.setdefault("pitch_spots", {})[spot] = p
    return {"ok": True, "text": "Logo placed."}


def layout(club, centre=False):
    """The match's pitch logos (backend/pitch_logos): the competition's in
    the middle (`centre`) and the sold ones, each its own cell of the sheet."""
    out = [{"kind": "centre", "x": 0.0, "z": 0.0, "size": CENTRE, "angle": 0.0}] if centre else []
    for i, spot in enumerate(PITCH):
        if deal(club, spot):
            out.append({"kind": "side_a", "size": LONG, **place_of(club, spot), "cell": cell(i)})
    return out


def cell(i):
    """The part of the sponsors' sheet (512 x 512) of pitch logo `i`: a 2:1 box."""
    left, top = 0.5 * (i % 2), 0.25 * (i // 2)
    return (left, top, left + 0.5, top + 0.25)


def view(career):
    club = career.clubs[career.user_club]
    rows = []
    for spot, label in SPOTS.items():
        d = deal(club, spot)
        rows.append({"spot": spot, "label": label, "deal": d, "pitch": spot in PITCH,
                     "worth": round(worth(career, club, spot), -1),
                     "needs": NEEDS[spot] if d is None and locked(club, spot) else None})
    return {"spots": rows, "signed": sum(1 for r in rows if r["deal"]),
            "income": sum(r["deal"]["fixed"] for r in rows if r["deal"]), "colour": club.get("kit_color") or "#202428"}
