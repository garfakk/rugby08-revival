"""The people of the crowd's pictures: who sits where, and in what colours.

The game animates the stands with 16 pictures (Crowd.fsh): lo00-03 seated,
me01-02 getting up, hi00-09 cheering. They are drawn here from the mod's own
rugby supporters (assets/crowd, made by tools/crowd): a person has a small
picture per pose and season, with masks for the clothes (jersey or coat, second
colour, team colour of the scarf, the face paint), so every colour
is laid exactly on its cloth.

Everyone has a wardrobe of SETS outfits (outfits()): three as a home
supporter, two as a visitor, three as nobody's, each with its own shades,
skin and hair. A seat's person is one of the PEOPLE in one of the sets.

A picture is a sheet of four versions, one above the other (versions()): home
and away blocks, and either their half-empty ones or two more home ones.
Everyone keeps the same seat and clothes in all 16. The 3D crowd (crowd_3d.py)
seats the same people one by one.
"""
import json
import os
import struct
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image

from backend.crowd_panels import PICTURE, SEATS
from backend.team_colours import CLEAR, distance, plain
from shared.app_paths import assets_directory

W, H = 1024, 256                    # a version, as it is drawn
#: a sheet is stored this many times smaller. The game has 96 MB for everything
#: and crashes loading the match when they are full: 16 sheets of 1024x1024 take
#: 22 MB, too much with a big custom stadium and custom heads; 512x512, 5.6 MB.
SHRINK = 2
LEVELS = 3                          # smaller copies of a sheet, for the far stands
NAMES = tuple([f"lo{i:02d}" for i in range(4)] + ["me01", "me02"] + [f"hi{i:02d}" for i in range(10)])
VERSIONS = 4                        # in a sheet
SIDES = ("home", "away")
POSES = tuple([f"lo{i}" for i in range(4)] + [f"hi{i}" for i in range(10)])
#: whose supporters wear each of the sets
SETS = ("home", "home", "home", "away", "away", "", "", "")
HALF = 0.5                          # people left in a half-empty block
MARK = b"C3WD"                      # in a sheet's first, unseen block, then the picture's number (crowd_3d.py)
INSET = 4 / H                       # kept off a version's edges: the next one would show

PEOPLE = 30
PLACE = (0.5, 0.78)                 # where they are in their seat: front, back row
SIZE = 0.58                         # game units in a cm of a person: as tall next to the players as in life
SCALE = W / PICTURE * SIZE          # texels in one
LIFT = (0, 13)                      # game units the rows are lifted by: heads evenly spaced up the stand
SPRITE_W, SPRITE_H, LOWEST = 106, 212, 0.16     # a whole small picture, and the height (m) of its bottom
#: the height (m) a version's bottom edge cuts them at: (front, back), seated and standing
CUT = {"lo": (0.50, 0.17), "hi": (0.80, 0.49)}
UP = {"me01": 0.35, "me02": 0.75}   # share of the people already on their feet
STANDING = (10, 17, 23, 28)         # never sit down

#: what the supporters of no team wear: other clubs' jerseys, plain clothes
NEUTRALS = ((34, 44, 74), (228, 228, 224), (92, 96, 102), (24, 26, 30), (38, 84, 60), (120, 34, 44), (96, 132, 176),
            (188, 178, 152), (66, 72, 92), (200, 202, 206), (58, 52, 48), (150, 74, 52))
#: winter coats, the commonest first
COATS = ((38, 42, 56), (30, 30, 33), (74, 76, 82), (62, 66, 48), (92, 34, 42), (150, 122, 88), (56, 74, 104))


def known(names) -> bool:
    """True for a set of the game's pictures (any other is left alone)."""
    return set(names) >= set(NAMES)


# ── who and what ────────────────────────────────────────────────────────────

def versions(gaps):
    """The versions of the sheets, top to bottom: (side, half empty); gaps:
    whether some blocks are half empty."""
    return [("home", False), ("away", False)] + ([("home", True), ("away", True)] if gaps else [("home", False)] * 2)


def choose(side, share, people, rng):
    """The set of each of the `people` in a block of the side: its supporters'
    (`share` of them), else nobody's. Who holds a scarf up is a supporter."""
    people = np.asarray(people)
    fan = (rng.random(len(people)) < share) | (np.isin(people, SCARVES) & (share > 0))
    mine, none = ([k for k, s in enumerate(SETS) if s == name] for name in (side, ""))
    return np.where(fan, rng.choice(mine, len(people)), rng.choice(none, len(people)))


def missing(seats, rng):
    """Per seat of a half-empty row, True when nobody is there: ones, twos and threes."""
    out, seat = np.zeros(seats, bool), int(rng.integers(0, 3))
    while seat < seats:
        run = int(rng.integers(1, 4))
        out[seat:seat + run] = True
        seat += run + int(rng.integers(1, 4))
    return out


class Deck:
    """People drawn one after the other, everybody before anyone again."""

    def __init__(self, rng):
        self.rng, self.left = rng, []

    def take(self, n):
        while len(self.left) < n:
            more = self.rng.permutation(PEOPLE).tolist()
            near = set(self.left[-6:])                      # nobody close to himself
            self.left += [p for p in more if p not in near] + [p for p in more if p in near]
        out, self.left = self.left[:n], self.left[n:]
        return np.array(out, int)


def seating(version, gaps, supporters):
    """[front, back] rows of a version of the sheets: [(person, set) or None] by seat."""
    side, half = versions(gaps)[version]
    rng = np.random.default_rng(version + 21)
    people = Deck(rng).take(2 * SEATS)
    sets = choose(side, supporters[side], people, rng)
    rows = []
    for row in range(2):
        at = slice(row * SEATS, (row + 1) * SEATS)
        away = missing(SEATS, rng) if half else np.zeros(SEATS, bool)
        rows.append([None if gone else (int(p), int(k)) for p, k, gone in zip(people[at], sets[at], away)])
    return rows


def _second_share(colours, other):
    """How many supporters wear their team's second colour: fewer when
    it is white or black, none when it is the other side's main one."""
    if len(colours) < 2 or other and distance(colours[1], other[0]) < CLEAR:
        return 0.0
    if other and distance(colours[0], other[0]) < CLEAR:
        return 0.5
    return 0.15 if plain(colours[1]) else 0.25


def _contrast(colour):
    """White, or black on a light colour."""
    return (222, 222, 218) if distance(colour, (236, 236, 232)) > 45 else (30, 30, 34)


SCARVES = (12, 27)                          # the people holding a scarf up
GEARED = SCARVES + (2, 6, 11, 13, 20, 24)   # and with a painted face
#: the light on skin, hair and trousers: other people
SKINS = ((1.0, 1.0, 1.0), (1.06, 1.03, 0.99), (0.94, 0.92, 0.90), (1.02, 0.97, 0.92), (0.88, 0.84, 0.80),
         (1.04, 1.04, 1.04), (0.74, 0.65, 0.58))


def _shade(colour, by):
    """The colour of an older or a newer jersey."""
    return tuple(int(min(255, max(0, c * by + (by - 1) * 20))) for c in colour)


def outfits(home, away, winter=False):
    """Per set, per person: (jersey or coat, its second colour, scarf /
    face paint, light on the skin). home/away: the team's colours, main first
    ([]: nobody wears them)."""
    out = []
    for n, side in enumerate(SETS):
        rng = np.random.default_rng(n + 8)
        colours, other = {"home": (home, away), "away": (away, home)}.get(side, ((), ()))
        second, wear = _second_share(colours, other) if colours else 0, []
        for person in range(PEOPLE):
            coat = COATS[int(len(COATS) * rng.random() ** 1.6)]
            chance, by, skin = rng.random(), rng.uniform(0.80, 1.12), SKINS[(person * 3 + n) % len(SKINS)]
            shirt = NEUTRALS[int(rng.integers(len(NEUTRALS)))]
            band = _contrast(shirt) if rng.random() < 0.35 else tuple(int(c * 0.88) for c in shirt)
            team = NEUTRALS[int(rng.integers(len(NEUTRALS)))]
            if colours:
                main, trim = colours[0], colours[1] if len(colours) > 1 else _contrast(colours[0])
                if distance(main, trim) < 20:
                    trim = _contrast(main)
                team = main
                if chance > (0.65 if person in GEARED else 0.88):       # plain clothes, the team's scarf
                    band = _shade(main, by)
                else:
                    shirt, band = (trim, main) if chance < second else (main, trim)
                    shirt = _shade(shirt, by)
            if winter and rng.random() < (0.6 if colours else 1.0):
                shirt = coat
            wear.append((shirt, band, team, skin))
        out.append(wear)
    return out


# ── their small pictures ────────────────────────────────────────────────────

def folder():
    return os.path.join(assets_directory(), "crowd")


class Sprites:
    """The people's pictures of a season (assets/crowd/<season>.webp, its
    masks and its .json)."""

    def __init__(self, winter):
        name = os.path.join(folder(), "winter" if winter else "summer")
        with open(name + ".json", encoding="utf-8") as fh:
            self.where = json.load(fh)
        with Image.open(name + ".webp") as im:
            self.rgba = np.asarray(im.convert("RGBA"))
        with Image.open(name + "_masks.webp") as im:
            self.masks = np.asarray(im.convert("RGB"))

    def get(self, key, wear, gain=1.0, kept=None):
        """(premultiplied (h, w, 4) float32 0..255, left, top) of the picture
        `key`, dressed. kept: a dict that spares the work common to all its
        outfits."""
        x, y, w, h, left, top = self.where[key]
        parts = kept.get(key) if kept is not None else None
        if parts is None:
            parts = undress(self.rgba[y:y + h, x:x + w], self.masks[y:y + h, x:x + w])
            if kept is not None:
                kept[key] = parts
        return dress(parts, wear, gain), left, top


#: how light the white cloth of the pictures is (0..255)
CLOTH = 184.0


def undress(rgba, masks):
    """What a person's picture is made of, for dress(): alpha 0..1, the bare
    skin and hair by channel, the light on the cloth, the clothes' masks."""
    a = rgba[..., 3].astype(np.float32) / 255
    rgb = [rgba[..., k].astype(np.float32) for k in range(3)]
    parts = [masks[..., k].astype(np.float32) / 255 for k in range(3)]
    bare = np.maximum(1 - parts[0] - parts[1] - parts[2], 0)
    light = (rgb[0] + rgb[1] + rgb[2]) / (3 * CLOTH)
    return a, [c * bare for c in rgb], light, parts


def dress(picture, wear, gain=1.0):
    """A person's picture (undress()) in the outfit `wear` (outfits()), its
    colours on their masks: premultiplied, float32, 0..255."""
    a, bare, light, parts = picture
    out = np.empty(a.shape + (4,), np.float32)
    for k in range(3):
        # no colour is quite black or white under the light
        cloth = sum(part * np.float32(14 + colour[k] * 0.90) for part, colour in zip(parts, wear))
        out[..., k] = np.minimum(bare[k] * np.float32(wear[3][k]) + cloth * light, 255) * a * gain
    out[..., 3] = a * 255
    return out


# ── the sheets ──────────────────────────────────────────────────────────────

def pose_of(name, person):
    """The pose ("lo0".."hi9") of a person in the picture `name`."""
    n = int(name[2:])
    if name in UP:                                          # the end of a cheer: hi00 comes next
        standing = person in STANDING or (person * 7 + 3) % PEOPLE < UP[name] * PEOPLE
        return f"hi{7 + n}" if standing else f"lo{n - 1}"
    if name[:2] == "lo" and person in STANDING:             # their cheer, in the four seated pictures
        return ("hi0", "hi2", "hi5", "hi7")[n]
    return name[:2] + str(n)


def _paste(sheet, picture, left, top):
    """`picture` over the sheet, going round its sides."""
    h, w = picture.shape[:2]
    y0, y1 = max(0, top), min(H, top + h)
    if y0 >= y1:
        return
    picture = picture[y0 - top:y1 - top]
    left %= W
    first = min(w, W - left)
    for part, x in ((picture[:, :first], left), (picture[:, first:], 0)):
        if part.shape[1]:
            under = sheet[y0:y1, x:x + part.shape[1]]
            under *= 1 - part[..., 3:] / 255
            under += part


def draw(name, sprites, wear, gain=1.0, gaps=True, supporters=None):
    """The versions of the picture `name`: [(H, W, 4) float32, premultiplied]."""
    out, kept = [], {}
    for version in range(VERSIONS):
        sheet = np.zeros((H, W, 4), np.float32)
        rows = seating(version, gaps, supporters or {"home": 1, "away": 1})
        for row in (1, 0):
            for seat, who in enumerate(rows[row]):
                if who is None:
                    continue
                person, worn = who
                pose = pose_of(name, person)
                picture, dx, dy = sprites.get(f"{person}{pose}", wear[worn][person], gain, kept)
                left = round((seat + PLACE[row]) * W / SEATS) - SPRITE_W // 2 + dx
                _paste(sheet, picture, left, round(H - (LOWEST - CUT[pose[:2]][row]) * 100 * SCALE - LIFT[row] * W / PICTURE) - SPRITE_H + dy)
        out.append(sheet)
    return out


def smaller(sheet):
    return (sheet[::2, ::2] + sheet[1::2, ::2] + sheet[::2, 1::2] + sheet[1::2, 1::2]) / 4


def sheets(wear, sprites, gain=1.0, gaps=True, supporters=None, calm=False):
    """{name: DXT5 bytes of the picture's sheet, SHRINK times smaller than
    drawn, smaller copies after it}; calm: less movement (behind the 3D crowd,
    only seen when the DLL can't draw it)."""
    from backend.crowd_dxt import dxt5

    def make(name):
        drawn, levels = [smaller(v) for v in draw(name, sprites, wear, gain, gaps, supporters)], []
        for level in range(LEVELS + 1):
            levels.append(b"".join(dxt5(v) for v in drawn))
            if level < LEVELS:
                drawn = [smaller(v) for v in drawn]
        return b"".join(levels)
    alike = {name: name if not calm else "lo00" if name < "lo02" else name[:2].replace("me", "lo") + "02" for name in NAMES}
    with ThreadPoolExecutor(2) as pool:                     # more only wait for each other
        made = dict(zip(sorted(set(alike.values())), pool.map(make, sorted(set(alike.values())))))
    return {name: bytes(8) + MARK + struct.pack("<I", k) + made[alike[name]][16:] for k, name in enumerate(NAMES)}
