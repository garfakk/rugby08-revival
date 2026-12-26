"""The people of Crowd.fsh: who sits where, their clothes, empty seats.

Every stadium has the same 16 pictures (512x128, one light for the day and
one for the rest): 14 people in front, 14 behind, the same ones in the same
places seated (lo00-03) and cheering (hi00-09); only me01-02 show others, so
two cheering pictures stand in for them. Each seat gets its colour once and
wears it in all the pictures: nobody changes shirt when the crowd reacts.

sheet() stacks four versions of a picture in one (512x512): home and away
supporters, each in a full and a half-empty block. backend/crowd.py deals the
panels of the stands between them.
"""
import numpy as np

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


def _people(rgba, faces, shirts):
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
        head = (np.abs(xs - x) <= 6) & (ys >= y - 11) & (ys <= y + 6)
        clothes &= ~(mine & (head | (ys > y + WAIST)))
    return owner, clothes


def read(pictures):
    """{name: (rgba, owner, clothes)} and the shirts of the 16 pictures
    {name: (128, 512, 4) uint8}."""
    faces = {n: _faces(a, n[:2]) for n, a in pictures.items() if n[:2] in ROWS}
    shirts = _shirts([(pictures[n], f) for n, f in faces.items()])
    out = {n: (pictures[n],) + _people(pictures[n], f, shirts) for n, f in faces.items()}
    for name, other in STAND_INS.items():
        out[name] = out[other]
    return out, shirts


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


def outfits(home, away, supporters, seed=8):
    """[({seat: colour}, empty seats)] of the VERSIONS. home/away: the team's
    colours, main first ([] keeps the people's own clothes); supporters: the
    share of each side's block wearing them."""
    rng = np.random.default_rng(seed)
    out = []
    for side, half in VERSIONS:
        colours = {"home": home, "away": away}[side]
        wear = {}
        if colours:
            for n, seat in enumerate(rng.permutation(28)):
                if n < round(28 * supporters[side]):
                    wear[int(seat)] = colours[1] if len(colours) > 1 and n % 5 == 4 else colours[0]
        out.append((wear, _empty(rng) if half else set()))
    return out


def dress(picture, shirts, wear, gone):
    """One version of a picture (read()'s entry)."""
    rgba, owner, clothes = picture
    out = rgba.copy()
    rgb = rgba[..., :3].astype(np.float32)
    light = _lum(shirts[14 + WHITE[1]]) / 215.0
    for seat, colour in wear.items():
        m = (owner == seat) & clothes
        if not m.any():
            continue
        shade = np.clip(_lum(rgb[m]) / max(12.0, _lum(shirts[seat])), 0.35, 1.45)
        out[..., :3][m] = np.clip(np.asarray(colour, np.float32) * light * shade[:, None], 0, 255)
    if gone:
        out[np.isin(owner, list(gone))] = 0
        coarse = (out[..., 3] > 40).reshape(H // 2, 2, W // 2, 2).any((1, 3))
        out[np.kron(_scraps(coarse), np.ones((2, 2), bool))] = 0
    return out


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


def sheet(picture, shirts, versions):
    """The versions of a picture, stacked: (512, 512, 4)."""
    return np.concatenate([dress(picture, shirts, wear, gone) for wear, gone in versions])
