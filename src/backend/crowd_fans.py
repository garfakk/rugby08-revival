"""The people of Crowd.fsh: who sits where, their clothes, empty seats.

Every stadium has the same 16 pictures (512x128, one light for the day and
one for the rest): 14 people in front, 14 behind, the same ones in the same
places seated (lo00-03) and cheering (hi00-09); only me01-02 show others, so
two cheering pictures stand in for them. Each seat gets its colour once and
wears it in all the pictures: nobody changes shirt when the crowd reacts.

backend/crowd.py stacks four versions of a picture in one (512x512, VERSIONS):
home and away supporters, each in a full and a half-empty block, and deals
the panels of the stands between them.
"""
import hashlib
import os

import numpy as np
from PIL import Image

from backend.team_colours import CLEAR, distance, plain
from shared.app_paths import assets_directory

W, H = 512, 128
#: where the faces are (x), front and back row, give or take REACH texels
FRONT = (20, 54, 87, 122, 157, 194, 231, 262, 297, 330, 367, 402, 437, 474)
BACK = (32, 70, 107, 138, 175, 207, 246, 277, 313, 349, 386, 418, 451, 488)
REACH = 9
#: rows the faces are in: (back, front) of the seated and cheering pictures
ROWS = {"lo": ((26, 54), (62, 80)), "hi": ((12, 42), (44, 70))}
WAIST = 36                 # the shirt ends this far under the face
STAND_INS = {"me01": "hi06", "me02": "hi02"}
WHITE = (0, 11)            # front-row fan 11 wears white: the picture's light

#: the versions in a sheet, top to bottom: (side, half empty)
VERSIONS = (("home", False), ("away", False), ("home", True), ("away", True))
HALF = 0.5                 # people left in a half-empty block

#: the pictures painted, in seat_map()'s order, and its flags
PAINTED = tuple(f"lo{i:02d}" for i in range(4)) + tuple(f"hi{i:02d}" for i in range(10))
NOBODY, SHIRT, GAPS = 31, 32, (64, 128)          # gaps: of the home, the away blocks
SLEEVE, SCARF = 1, 2                             # the third channel: bare arms, the neck

#: winter coats, the commonest first
COATS = ((38, 42, 56), (30, 30, 33), (74, 76, 82), (62, 66, 48), (92, 34, 42), (150, 122, 88), (56, 74, 104))


def known(names, sizes) -> bool:
    """True for the game's own set of pictures (a custom stadium may bring others)."""
    wanted = {f"lo{i:02d}" for i in range(4)} | {f"hi{i:02d}" for i in range(10)} | set(STAND_INS)
    return set(names) >= wanted and set(sizes) == {(W, H)}


def _lum(rgb):
    return rgb @ np.array([0.30, 0.59, 0.11])


def _skin(rgba):
    r, g, b = (rgba[..., i].astype(np.float32) for i in range(3))
    return (rgba[..., 3] > 100) & (r - g >= 14) & (r - b >= 28) & (g - b >= -6) & (_lum(rgba[..., :3].astype(np.float32)) > 45)


def _faces(rgba, kind):
    """[(x, y)] of the 28 faces: back row then front row."""
    skin = np.pad(_skin(rgba).astype(np.float32), ((5, 5), (3, 3)))
    score = np.lib.stride_tricks.sliding_window_view(skin, (11, 7)).mean((2, 3))
    out = []
    for seats, (top, bottom) in zip((BACK, FRONT), ROWS[kind]):
        for x in seats:
            part = score[top:bottom, x - REACH:x + REACH + 1].copy()
            part -= 0.012 * np.abs(np.arange(part.shape[1]) - REACH)      # nearer its place, likelier
            y, dx = np.unravel_index(part.argmax(), part.shape)
            out.append((x - REACH + dx, top + y) if part[y, dx] > 0.3 else (x, (top + bottom) // 2))
    return out


def _shirts(pictures):
    """The 28 people's own shirt colours, from all the pictures."""
    seen = [[] for _ in range(28)]
    for rgba, faces in pictures:
        skin = _skin(rgba)
        for i, (x, y) in enumerate(faces):
            box = (slice(y + 11, y + 18), slice(max(0, x - 5), x + 6))
            ok = (rgba[box][..., 3] > 100) & ~skin[box]
            if ok.sum() > 12:
                seen[i].append(np.median(rgba[box][..., :3][ok], 0))
    return np.array([np.median(s, 0) if s else (90, 90, 90) for s in seen], np.float32)


def _chest(x, y):
    return slice(y + 10, y + WAIST - 6), slice(max(0, x - 8), x + 9)


def _striped(pictures):
    """The people whose shirt has skin-like stripes: most of their pictures
    show "skin" on the chest."""
    seen = np.array([[_skin(rgba)[_chest(x, y)].mean() for x, y in faces] for rgba, faces in pictures])
    return set(np.flatnonzero(np.median(seen, 0) > 0.25).tolist())


def _people(rgba, faces, shirts, striped=()):
    """(owner, clothes): whose every texel is (0-27, -1 nobody's) and whether
    it belongs to his shirt."""
    ys, xs = np.mgrid[:H, :W].astype(np.float32)
    rgb = rgba[..., :3].astype(np.float32)
    seen = rgba[..., 3] > 40
    cost = np.full((28, H, W), 1e6, np.float32)
    level = np.sort([y for _x, y in faces[14:]])[7]          # the front row's faces
    for i, (x, y) in enumerate(faces):
        front = i >= 14
        dx, dy = np.abs(xs - x), ys - y
        c = np.abs(rgb - shirts[i]).sum(-1) * 0.35 + dx * 2.0
        if front:
            c = np.where((dx <= 11) & (dy > 6), dx * 0.2, c)            # his chest, his legs
            c = np.where((dx <= 6) & (np.abs(dy) <= 10), 0, c)          # his head
            c = np.where((dy > 0) & (dx > 18) | (dy < -30) | (dx > 22), 1e5 + dx, c)
        else:
            c = np.where((dx <= 7) & (np.abs(dy) <= 10), 1, c)
            c = np.where(dx > 24, 1e5 + dx, c)
            c = np.where(ys > level + WAIST, c + 60, c)
        cost[i] = c
    owner = np.where(seen, cost.argmin(0), -1)
    clothes = seen & ~_skin(rgba)
    for i, (x, y) in enumerate(faces):
        mine = owner == i
        if i in striped:
            clothes |= mine & seen & (np.abs(xs - x) <= 10) & (ys > y + 8)
        head = (np.abs(xs - x) <= 6) & (ys >= y - 11) & (ys <= y + 6)
        clothes &= ~(mine & (head | (ys > y + WAIST)))
    return owner, clothes


def read(pictures):
    """{name: (rgba, owner, clothes)}, the shirts and the faces of the 16
    pictures {name: (128, 512, 4) uint8}."""
    faces = {n: _faces(a, n[:2]) for n, a in pictures.items() if n[:2] in ROWS}
    shirts = _shirts([(pictures[n], f) for n, f in faces.items()])
    striped = _striped([(pictures[n], f) for n, f in faces.items()])
    out = {n: (pictures[n],) + _people(pictures[n], f, shirts, striped) for n, f in faces.items()}
    for name, other in STAND_INS.items():
        out[name] = out[other]
    return out, shirts, faces


def _empty(rng):
    """The seats (0-27) left empty in a half-empty block: runs of front
    seats with the ones behind them, and a few behind only."""
    gone = set()
    while 28 - len(gone) > 28 * HALF:
        i = int(rng.integers(0, 14))
        if rng.random() < 0.35:
            gone.add(i)
            continue
        for k in range(i, min(14, i + int(rng.integers(1, 4)))):
            gone |= {14 + k, k} | ({k - 1} if k else set())
    return gone


def _gaps(rgba, owner, gone):
    """(H, W) True on what goes with the seats `gone`: the people in them and
    the scraps they leave."""
    out = np.isin(owner, list(gone))
    left = (rgba[..., 3] > 40) & ~out
    return out | np.kron(_scraps(left.reshape(H // 2, 2, W // 2, 2).any((1, 3))), np.ones((2, 2), bool))


def _scraps(seen, least=40):
    """The small bits (an elbow, a hand) left of people taken out."""
    label = np.where(seen, np.arange(seen.size).reshape(seen.shape), -1)
    while True:                                 # each patch takes its highest number
        new = label.copy()
        for axis in (0, 1):
            for way in (False, True):
                run = np.flip(new, axis) if way else new
                run = run.copy()
                lines = run if axis == 0 else run.T
                for k in range(1, len(lines)):
                    lines[k] = np.where(lines[k] >= 0, np.where(lines[k - 1] >= 0, np.maximum(lines[k], lines[k - 1]),
                                                                lines[k]), -1)
                new = np.flip(run, axis) if way else run
        if (new == label).all():
            break
        label = new
    values, inverse, counts = np.unique(label, return_inverse=True, return_counts=True)
    return seen & (counts[inverse].reshape(seen.shape) < least)


def _winter(rgba, owner, faces):
    """(sleeves, scarf): the bare arms a coat covers, up to the hands, and the
    strip under the face a scarf takes."""
    ys, xs = np.mgrid[:H, :W]
    skin = _skin(rgba)
    sleeves, scarf = np.zeros((H, W), bool), np.zeros((H, W), bool)
    for i, (x, y) in enumerate(faces):
        mine = owner == i
        head = (np.abs(xs - x) <= 6) & (ys >= y - 11) & (ys <= y + 6)
        arms = mine & skin & ~head & (ys <= y + WAIST)
        raised = arms & (ys < y)
        if raised.any():
            arms &= ~raised | (ys > ys[raised].min() + 5)        # the hands stay bare
        sleeves |= arms
        scarf |= mine & (np.abs(xs - x) <= 6) & (ys > y + 5) & (ys <= y + 11)
        scarf |= mine & (xs - x >= 1) & (xs - x <= 4) & (ys > y + 11) & (ys <= y + 21)     # its end, hanging
    return sleeves, scarf


def draw_map(pictures, seed=8):
    """(14 x H, W, 3) uint8, the PAINTED pictures one under the other: flags
    (whose the texel is, SHIRT, the GAPS of the half-empty blocks), how light
    the cloth is there (128 = the plain colour), and SLEEVE, SCARF."""
    people, shirts, faces = read(pictures)
    rng = np.random.default_rng(seed)
    gone = [_empty(rng) for _ in GAPS]
    light = _lum(shirts[14 + WHITE[1]]) / 215.0
    own = np.append(np.maximum(12.0, _lum(shirts)), 1.0)
    out = []
    for name in PAINTED:
        rgba, owner, clothes = people[name]
        flags = np.where(owner < 0, NOBODY, owner).astype(np.uint8)
        flags |= np.where(clothes & (owner >= 0), SHIRT, 0).astype(np.uint8)
        for bit, seats in zip(GAPS, gone):
            flags |= np.where(_gaps(rgba, owner, seats), bit, 0).astype(np.uint8)
        shade = np.clip(_lum(rgba[..., :3].astype(np.float32)) / own[owner], 0.35, 1.45) * light * 128
        source = STAND_INS.get(name, name)
        sleeves, scarf = _winter(rgba, owner, faces[source])
        arm = np.clip(_lum(rgba[..., :3].astype(np.float32)) / 150.0, 0.45, 1.2) * light * 128
        shade = np.where(flags & SHIRT, shade, np.where(sleeves | scarf, arm, 0))
        out.append(np.stack([flags, np.clip(shade, 0, 255).astype(np.uint8),
                             (sleeves * SLEEVE + scarf * SCARF).astype(np.uint8)], -1))
    return np.concatenate(out)


def seat_map(blob, pictures):
    """draw_map() of a Crowd.fsh: ready in assets/crowd for the game's two
    (tools/make_crowd_maps.py), drawn here (slow) for any other."""
    path = os.path.join(assets_directory(), "crowd", hashlib.md5(blob).hexdigest()[:8] + ".png")
    if os.path.isfile(path):
        with Image.open(path) as im:
            if im.mode == "RGB" and im.size == (W, H * len(PAINTED)):
                return np.array(im)
    return draw_map(pictures)


def _second_share(colours, other):
    """How many supporters wear their team's second colour: fewer when
    it is white or black, none when it is the other side's main one."""
    if len(colours) < 2 or other and distance(colours[1], other[0]) < CLEAR:
        return 0.0
    if other and distance(colours[0], other[0]) < CLEAR:
        return 0.5
    return 0.15 if plain(colours[1]) else 0.25


def outfits(home, away, supporters, winter=False, seed=8):
    """[{seat: (clothes, scarf)}] of the home and the away blocks, None = as
    in the picture. home/away: the team's colours, main first ([]: nobody
    wears them); supporters: the share of each side's block wearing them.
    winter: coats, a scarf in the team's colours on many supporters."""
    rng = np.random.default_rng(seed)
    out = []
    for side, colours, other in (("home", home, away), ("away", away, home)):
        seats = [int(s) for s in rng.permutation(28)]
        fans = round(28 * supporters[side]) if colours else 0
        second = round(fans * _second_share(colours, other)) if colours else 0
        # apart from each other: evenly along the rows
        row = sorted(seats[:fans], key=lambda s: ((s % 14) * 2 + (s >= 14)) * 17 % 28)
        trimmed = {row[int((k + 0.5) * fans / second)] for k in range(second)}
        wear = {}
        for n, seat in enumerate(seats):
            coat = COATS[int(len(COATS) * rng.random() ** 1.6)] if winter else None
            if n >= fans:
                wear[seat] = (coat, None)
                continue
            main, trim = colours[0], colours[1] if len(colours) > 1 else colours[0]
            if seat in trimmed:
                main, trim = trim, main
            if winter and n % 5 in (1, 3):                      # his coat, the team's scarf
                wear[seat] = (coat, main if distance(main, coat) > 25 else trim)
            else:
                wear[seat] = (main, trim if winter and n % 5 != 0 else None)
        out.append({s: w for s, w in wear.items() if w != (None, None)})
    return out
