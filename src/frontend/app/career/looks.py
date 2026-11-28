"""
career/looks.py — what each player wears in the game for a match.

  winter baselayers and gloves   the forecast's shares (weather.forecast),
                                 more for wingers, fewer for props and for
                                 players from warm countries; bottoms too
                                 below 5 °C; in the team's colour
  national baselayer             a national team's players wear one made in
                                 its colour (generated, kept in the save)
  straps                         after an injury, on the injured part, for a
                                 few matches (a torn ACL: for good)
  scrum cap                      the season after a concussion

Decided per fixture and player from the career's seed, so the same match
always looks the same. Same rule as app/appearance.py: a baselayer or
gloves the player has set himself are kept; automatic dressing only adds to
players with none, baselayers under the straps.

decide() is the decision, dress() writes it into the record the game gets
(through tournament effects.register_look_modifier), for_match() is the
text the screens show.
"""
import os

from app.tournament import weather
from app.tournament.effects import register_look_modifier

PALETTE = {"white": (240, 240, 240), "black": (20, 20, 20), "grey": (120, 120, 120),
           "light_grey": (190, 190, 190), "canterbury_blue": (30, 60, 160), "canterbury_cyan": (40, 170, 210),
           "canterbury_marine": (20, 30, 70), "canterbury_pink": (230, 110, 170), "canterbury_red": (190, 25, 35)}
WARM = {"fiji", "samoa", "tonga", "south africa", "argentina", "australia", "japan", "namibia", "uruguay"}
FORWARDS_TIGHT = ("loosehead_prop", "tighthead_prop", "hooker", "second_row")
OUTSIDE_BACKS = ("winger", "fullback")
HANDLERS = ("winger", "fullback", "centre", "fly_half", "scrum_half")
STRAP_PARTS = ("above_knee", "below_knee", "knee", "arm", "wrist", "elbow")
BASELAYERS = "players/baselayers"
STRAPS = "players/straps"
_FORECASTS = {}


def hex_rgb(hexcol):
    try:
        h = str(hexcol).lstrip("#")
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except (ValueError, TypeError):
        return None


def nearest_colour(hexcol):
    rgb = hex_rgb(hexcol)
    if rgb is None:
        return "black"
    return min(PALETTE, key=lambda k: sum((a - b) ** 2 for a, b in zip(PALETTE[k], rgb)))


def _own(record, kind):
    from app import appearance
    return any(f"/{kind}" in str(x).replace("\\", "/") for x in appearance.overlay_list(record.get("skin_overlay")))


def _forecast(career, t, fixture):
    key = (t.id, fixture.id, fixture.date, fixture.stadium_id)
    if key not in _FORECASTS:
        if len(_FORECASTS) > 64:
            _FORECASTS.clear()
        _FORECASTS[key] = weather.forecast(t, fixture, career.ds)
    return _FORECASTS[key]


def decide(career, t, fixture, team_id, p, record=None):
    """{"baselayer": None | {"own"} | {"colour", "bottom", "national"}, "gloves",
    "own_gloves", "straps": [{"part", "side", "why", "matches_left"}], "scrum_cap"}."""
    record = record if record is not None else p.base
    fc = _forecast(career, t, fixture)
    club = career.clubs.get(team_id, {})
    national = club.get("kind") == "nation"
    rng = career.rng("look", fixture.id, p.pid)
    pos = p.base.get("position1", "")
    share = 0.0 if fc.get("roof_closed") else float(fc.get("baselayers", 0) or 0)
    share *= 0.6 if str(p.base.get("nationality", "")).lower() in WARM else 1.0
    share *= 0.7 if pos in FORWARDS_TIGHT else 1.2 if pos in OUTSIDE_BACKS else 1.0
    policy = career.data["setup"].get("uniform", "team") if team_id in career.human_ids() else "team"
    out = {"baselayer": None, "gloves": False, "straps": [], "scrum_cap": False,
           "own_gloves": bool(record.get("gloves"))}
    roll = rng.random()
    if _own(record, "baselayers"):
        out["baselayer"] = {"own": True}
    elif roll < share:
        colour = club.get("kit_color", "#000000")
        if not national and policy != "team":
            colour = "#%02x%02x%02x" % PALETTE[rng.choice(list(PALETTE))]
        out["baselayer"] = {"colour": colour, "bottom": fc.get("temp", 10) <= 4, "national": national}
    gloves_share = float(fc.get("gloves", 0) or 0) * (1.5 if pos in HANDLERS else 0.6)
    out["gloves"] = rng.random() < gloves_share and not out["own_gloves"]
    look = (p.components.get("career") or {}).get("look") or {}
    for s in look.get("straps", []):
        if s.get("part") in STRAP_PARTS and (s.get("matches_left") is None or s["matches_left"] > 0):
            out["straps"].append(s)
    out["scrum_cap"] = look.get("headgear_season") == career.season
    return out


# ── into the game ─────────────────────────────────────────────────────────

def _career_dir(career):
    from .model import Career
    return Career.directory(career.id)


def baselayer_image(career, zone, colour, national):
    """The baselayer picture for the match builder: the library's one
    nearest the colour, or for a national team one made in its own colour
    (kept in the career's folder; an absolute path)."""
    from shared.config import config
    if not national:
        rel = f"{BASELAYERS}/baselayer_{zone}_{nearest_colour(colour)}.png"
        return rel if os.path.isfile(os.path.join(config.mod_data_directory, rel)) else None
    rgb = hex_rgb(colour) or (20, 20, 20)
    out = os.path.join(_career_dir(career), "looks", f"baselayer_{zone}_{''.join('%02x' % v for v in rgb)}.png")
    if os.path.isfile(out):
        return out
    src = os.path.join(config.mod_data_directory, BASELAYERS, f"baselayer_{zone}_white.png")
    if not os.path.isfile(src):
        return None
    from PIL import Image, ImageChops
    with Image.open(src) as im:
        base = im.convert("RGBA")
    shaded = ImageChops.multiply(base.convert("RGB"), Image.new("RGB", base.size, rgb))
    made = Image.merge("RGBA", (*shaded.split(), base.getchannel("A")))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    made.save(out)
    return out


def strap_image(part, side):
    from shared.config import config
    rel = f"{STRAPS}/{part}_{side}.png"
    return rel if os.path.isfile(os.path.join(config.mod_data_directory, rel)) else None


def dress(career, t, fixture, team_id, p, record):
    """Write the match's look into `record` (the game's copy of the player)."""
    from app import appearance
    d = decide(career, t, fixture, team_id, p, record)
    layers = appearance.overlay_list(record.get("skin_overlay"))
    added = []
    b = d["baselayer"]
    if b and not b.get("own"):
        for zone in ("top", "bottom") if b["bottom"] else ("top",):
            img = baselayer_image(career, zone, b["colour"], b["national"])
            if img:
                added.append(img)
    straps = [s for s in (strap_image(s["part"], s["side"]) for s in d["straps"]) if s and s not in layers]
    if added or straps:
        # skin layers (tattoos), then the baselayer over them, then straps on top
        own_straps = [x for x in layers if "/straps/" in str(x).replace("\\", "/")
                      or "/tapes/" in str(x).replace("\\", "/")]
        under = [x for x in layers if x not in own_straps]
        record["skin_overlay"] = under + added + own_straps + straps
    if d["gloves"]:
        record["gloves"] = "yes"
    if d["scrum_cap"]:
        try:
            has_cap = int(record.get("headgear") or 0)
        except (TypeError, ValueError):
            has_cap = 0
        if not has_cap:
            record["headgear"] = 1
    return d


def _modifier(t, player, record, ctx):
    from .features import career_of
    career = career_of(t)
    if career is None or ctx is None or ctx.fixture is None or not ctx.team_id:
        return
    dress(career, t, ctx.fixture, ctx.team_id, player, record)


register_look_modifier("career_looks", _modifier, priority=50)


# ── for the screens ───────────────────────────────────────────────────────

def describe(d, p):
    items = []
    b = d["baselayer"]
    if b and b.get("own"):
        items.append("own baselayer")
    elif b:
        what = ("national baselayer" if b["national"]
                else f"baselayer ({nearest_colour(b['colour']).replace('canterbury_', '').replace('_', ' ')})")
        items.append(what + (" + bottoms" if b["bottom"] else ""))
    if d["gloves"]:
        items.append("gloves")
    for s in d["straps"]:
        items.append(f"{s['part'].replace('_', ' ')} strap ({s['side']})"
                     + ("" if s.get("matches_left") is None else f", {s['matches_left']} more")
                     + f" — {s.get('why')}")
    if d["scrum_cap"]:
        items.append("scrum cap")
    c = p.components.get("career") or {}
    if c.get("boot_deal"):
        items.append(f"boots: {c['boot_deal']}")
    return items


def for_match(career, t, fixture, team_id):
    """{"forecast", "players": {pid: [what he wears]}} for the team's selection."""
    fc = _forecast(career, t, fixture)
    entry = t.teams[team_id]
    roles = entry.selection.get("roles") or {}
    out = {}
    for pid in entry.selection.get("players", []):
        p = t.players.get(pid)
        if p is None:
            continue
        items = describe(decide(career, t, fixture, team_id, p), p)
        if roles.get("captain") == pid:
            items.append("captain")
        out[pid] = items
    return {"forecast": fc.get("summary"), "players": out}
