"""
career/looks.py — what each player wears in the game for a match.

  winter baselayers              the forecast's shares (weather.forecast): none
                                 when mild, most of the team when it freezes;
                                 the same players feel the cold each time,
                                 more for wingers, fewer for props and for
                                 players from warm countries. In the colours of
                                 the kit worn (sleeves, shorts, socks): a team
                                 all wears one, or two or three of them (its
                                 habit of the season, team_style), a player
                                 always the same one; bottoms below 5 °C, mostly in
                                 the shorts' colour. A few don't care (habit_of):
                                 a neutral one, or the home kit's under the away
                                 shirt and the other way round
  gloves                         up to the 2010 season only (GLOVES_UNTIL)
  straps                         after an injury, on the injured part and side, for a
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

#: the last season players wear gloves by themselves (set on a player: kept)
GLOVES_UNTIL = 2010
#: the zones of a kit picture (left, top, right, bottom; shares of its size)
KIT_ZONES = {"sleeves": (0.19, 0.03, 0.42, 0.24), "shorts": (0.05, 0.29, 0.95, 0.48),
             "socks": (0.50, 0.10, 0.98, 0.24), "shirt": (0.15, 0.55, 0.85, 0.98)}
DISTINCT = 75                           # two colours closer than this look the same
#: how many of the team wear its first, second, third baselayer colour
STYLES = {"one": (1.0,), "two": (0.65, 0.35), "three": (0.5, 0.3, 0.2)}
#: a very few wear a neutral one of their own
NEUTRALS, NEUTRAL_SHARE = ("white", "grey", "black"), 0.07
#: and a few put on the same layer every week: the home kit's, or the away kit's
ALWAYS = (("home", 0.05), ("away", 0.03))
STYLE_ODDS = {"club": (0.25, 0.5, 0.25), "nation": (0.5, 0.4, 0.1)}
NAMES = {"white": (240, 240, 240), "black": (16, 16, 16), "grey": (125, 125, 125), "navy": (20, 30, 75),
         "blue": (30, 70, 180), "sky blue": (120, 180, 230), "red": (200, 20, 30), "maroon": (90, 25, 40),
         "green": (10, 100, 60), "yellow": (240, 205, 20), "orange": (240, 120, 30), "pink": (215, 70, 140),
         "purple": (90, 40, 120)}
LIBRARY = {"white": (240, 240, 241), "black": (16, 16, 16)}      # the pack's own textures are used for these
WARM = {"fiji", "samoa", "tonga", "south africa", "argentina", "australia", "japan", "namibia", "uruguay"}
FORWARDS_TIGHT = ("loosehead_prop", "tighthead_prop", "hooker", "second_row")
OUTSIDE_BACKS = ("winger", "fullback")
HANDLERS = ("winger", "fullback", "centre", "fly_half", "scrum_half")
STRAP_PARTS = ("above_knee", "below_knee", "knee", "arm", "wrist", "elbow")
BASELAYERS = "players/baselayers"
STRAPS = "players/straps"
_FORECASTS = {}
_KIT_COLOURS = {}


def hex_rgb(hexcol):
    try:
        h = str(hexcol).lstrip("#")
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except (ValueError, TypeError):
        return None


def _hex(rgb):
    return "#" + "".join("%02x" % v for v in rgb)


def _apart(a, b):
    return sum((x - y) ** 2 for x, y in zip(a, b)) ** 0.5


def colour_name(hexcol):
    rgb = hex_rgb(hexcol) or (16, 16, 16)
    return min(NAMES, key=lambda k: _apart(NAMES[k], rgb))


# ── the kit's colours ─────────────────────────────────────────────────────

def zone_colours(path):
    """{zone: (r, g, b)}: the main colour of each part of a kit picture; {}
    when it can't be read. Cached."""
    try:
        key = (path, os.path.getmtime(path))
    except (OSError, TypeError):
        return {}
    if key not in _KIT_COLOURS:
        from PIL import Image

        from backend.crowd import _common
        try:
            with Image.open(path) as im:
                im = im.convert("RGB")
        except (OSError, ValueError):
            return {}
        w, h = im.size
        _KIT_COLOURS[key] = {z: _common(im.crop((int(l * w), int(u * h), int(r * w), int(d * h))))[0][1]
                             for z, (l, u, r, d) in KIT_ZONES.items()}
    return _KIT_COLOURS[key]


def layer_colours(zones, fallback="#000000"):
    """(the colours a team's baselayers come in, most worn first; the
    bottoms' colour), from the kit's zones. A kit of one colour gets black
    or white beside it."""
    found = [zones[z] for z in ("sleeves", "shorts", "socks", "shirt") if z in zones] or \
            [hex_rgb(fallback) or (16, 16, 16)]
    # white cloth is shaded in the picture
    white = lambda c: NAMES["white"] if min(c) > 170 and max(c) - min(c) < 20 else c     # noqa: E731
    found = [white(c) for c in found]
    out = []
    for c in found:
        if all(_apart(c, o) >= DISTINCT for o in out):
            out.append(c)
    if len(out) == 1:
        out.append(NAMES["white"] if sum(out[0]) < 240 else NAMES["black"])
    return [_hex(c) for c in out[:3]], _hex(white(zones.get("shorts", found[0])))


def kit_of(career, t, fixture, team_id):
    """The kit a team wears unless another is picked: home, or away."""
    entry = t.teams[team_id]
    kits = list((career.ds.team_season(team_id, entry.season, entry.variant) or {}).get("kits", {}).values())
    return kits[0 if team_id == fixture.home or len(kits) < 2 else 1] if kits else {}


def kit_layers(career, t, fixture, team_id, kit=None):
    kit = kit if kit is not None else kit_of(career, t, fixture, team_id)
    folder = getattr(career.ds, "teams_folder_path", {}).get(str(team_id)) or ""
    front = kit.get("frontKitFile") or ""
    club = career.clubs.get(team_id, {})
    return layer_colours(zone_colours(os.path.join(folder, front)) if front else {},
                         kit.get("color") or club.get("kit_color") or "#000000")


def team_style(career, team_id):
    """The team's habit of the season: "one", "two" or "three" colours."""
    kind = "nation" if career.clubs.get(team_id, {}).get("kind") == "nation" else "club"
    return career.rng("layers", team_id, career.season).choices(list(STYLES), STYLE_ODDS[kind])[0]


def habit_of(career, p):
    """What a player wears whatever the kit, for a season: "neutral", "home",
    "away", or None (the kit's colours, as nearly everybody)."""
    roll = career.rng("layer habit", p.pid, career.season).random()
    for habit, share in (("neutral", NEUTRAL_SHARE), *ALWAYS):
        if roll < share:
            return habit
        roll -= share
    return None


def _kit_number(career, t, team_id, i):
    entry = t.teams[team_id]
    kits = list((career.ds.team_season(team_id, entry.season, entry.variant) or {}).get("kits", {}).values())
    return kits[i] if len(kits) > i else None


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


def decide(career, t, fixture, team_id, p, record=None, kit=None):
    """{"baselayer": None | {"own"} | {"colour", "bottom": colour or None}, "gloves",
    "own_gloves", "straps": [{"part", "side", "why", "matches_left"}], "scrum_cap"}."""
    record = record if record is not None else p.base
    fc = _forecast(career, t, fixture)
    rng = career.rng("look", fixture.id, p.pid)
    pos = p.base.get("position1", "")
    share = 0.0 if fc.get("roof_closed") else float(fc.get("baselayers", 0) or 0)
    share *= 0.6 if str(p.base.get("nationality", "")).lower() in WARM else 1.0
    share *= 0.7 if pos in FORWARDS_TIGHT else 1.2 if pos in OUTSIDE_BACKS else 1.0
    out = {"baselayer": None, "gloves": False, "straps": [], "scrum_cap": False,
           "own_gloves": bool(record.get("gloves"))}
    # mostly the player, a little the day
    roll = 0.8 * career.rng("cold", p.pid).random() + 0.2 * rng.random()
    if _own(record, "baselayers"):
        out["baselayer"] = {"own": True}
    elif roll < share:
        always = habit_of(career, p)
        if always in ("home", "away"):
            kit = _kit_number(career, t, team_id, 0 if always == "home" else 1) or kit
        colours, shorts = kit_layers(career, t, fixture, team_id, kit)
        habit = career.rng("layer colour", p.pid, career.season)
        shares = STYLES[team_style(career, team_id)][:len(colours)]
        colour = habit.choices(colours[:len(shares)], shares)[0]
        if always == "neutral":
            colour = shorts = _hex(NAMES[habit.choice(NEUTRALS)])
        temp = fc.get("temp", 10)
        bottoms = habit.random() < (0.8 if temp <= 0 else 0.5 if temp <= 4 else 0.0)
        out["baselayer"] = {"brand": always != "neutral", "colour": colour, "bottom": (shorts if habit.random() < 0.75 else colour) if bottoms else None}
    gloves_share = float(fc.get("gloves", 0) or 0) * (1.5 if pos in HANDLERS else 0.6)
    out["gloves"] = (int(career.season) <= GLOVES_UNTIL and rng.random() < gloves_share
                     and not out["own_gloves"])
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


def _brand_mark(zone, dark):
    """The Canterbury mark of a baselayer, from the library's own; None
    without it. `dark`: the black mark (on a light layer)."""
    from PIL import Image, ImageChops

    from shared.config import config
    name = "white" if dark else "black"
    files = [os.path.join(config.mod_data_directory, BASELAYERS, f"baselayer_{zone}_{n}.png")
             for n in (f"canterbury_{name}", name)]
    if not all(os.path.isfile(f) for f in files):
        return None
    marked, plain = (Image.open(f).convert("L") for f in files)
    if marked.size != plain.size:
        return None
    mask = ImageChops.difference(marked, plain).point(lambda v: 0 if v < 24 else min(255, round(v * 1.15)))
    return Image.merge("RGBA", (*[Image.new("L", mask.size, 14 if dark else 242)] * 3, mask))


def baselayer_image(career, zone, colour, brand=True):
    """The baselayer picture for the match builder: the library's black or
    white, or one made in the colour (kept in the career's folder; an
    absolute path). `brand`: with the Canterbury mark."""
    from shared.config import config
    rgb = hex_rgb(colour) or LIBRARY["black"]
    for name, near in LIBRARY.items():
        rel = f"{BASELAYERS}/baselayer_{zone}_{'canterbury_' if brand else ''}{name}.png"
        if _apart(rgb, near) <= 35 and os.path.isfile(os.path.join(config.mod_data_directory, rel)):
            return rel
    out = os.path.join(_career_dir(career), "looks",
                       f"baselayer_{zone}_{'canterbury_' if brand else ''}{_hex(rgb)[1:]}.png")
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
    mark = _brand_mark(zone, 0.3 * rgb[0] + 0.59 * rgb[1] + 0.11 * rgb[2] > 150) if brand else None
    if mark is not None and mark.size == made.size:
        made.alpha_composite(mark)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    made.save(out)
    return out


def strap_image(part, side):
    from shared.config import config
    rel = f"{STRAPS}/{part}_{side}.png"
    return rel if os.path.isfile(os.path.join(config.mod_data_directory, rel)) else None


def dress(career, t, fixture, team_id, p, record, kit=None):
    """Write the match's look into `record` (the game's copy of the player).
    Dressed again, in another kit, it starts from his own layers."""
    from app import appearance
    record["skin_overlay"] = record.setdefault("_own_layers", record.get("skin_overlay"))
    record["_look_pid"] = p.pid
    d = decide(career, t, fixture, team_id, p, record, kit)
    layers = appearance.overlay_list(record["skin_overlay"])
    added = []
    b = d["baselayer"]
    if b and not b.get("own"):
        for zone, colour in (("top", b["colour"]), ("bottom", b["bottom"])):
            img = colour and baselayer_image(career, zone, colour, b.get("brand", True))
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


def wear_kits(career, t, fixture, cfg):
    """At kick-off: baselayers in the colours of the kits picked on the
    presentation screen."""
    for slot in (cfg.home, cfg.away):
        kit = slot.kit(career.ds.store)
        for record in (slot.players or {}).values():
            p = t.players.get(record.get("_look_pid"))
            if p is not None:
                dress(career, t, fixture, slot.team_id, p, record, kit)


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
        items.append(f"baselayer ({colour_name(b['colour'])})" + (" + bottoms" if b["bottom"] else ""))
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
