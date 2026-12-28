"""The crowd of a match: how full the stands are, supporters in the teams'
colours, and a quieter atmosphere.

The game draws the crowd as flat panels over the seats: the meshes tagged
rwh0..rwh3 in a scene pack's Stadium.o (every stock stadium; the exe also
binds rwa0-3 and rwn0-3, never used), textured with the 16 pictures of the
pack's Crowd.fsh (lo00-03 seated, me01-02, hi00-09 cheering), animated by the
game.

- people: the game's pictures give way to the mod's rugby supporters in the
  teams' colours (crowd_fans.py), sheets of four versions, home and away
  blocks; each block of seats (crowd_panels.py) shows one
  of them.
- size: full blocks, half-empty blocks, then blocks taken away, and the crowd
  painted on the stands themselves replaced by empty seats (crowd_seats.py).
- flags: Crowd.bin says where the flags wave, and whose; they are planted again
  among each side's supporters.
- mood "quiet": Xml/Sound/crowd.xml modifiers and crowdconst.xml excitement
  rates scaled down (loose copies next to the exe).
"""
from concurrent.futures import ThreadPoolExecutor
import re
import struct

import numpy as np
from PIL import Image

from backend import crowd_3d, crowd_dxt, crowd_fans, crowd_panels, crowd_seats
from shared.log import get_logger
from shared.omodel.bigfile import BigArchive, pack_big

log = get_logger(__name__)

#: The crowd choices (quick match, tournament options), shown in expert mode
#: only (outside it: a full ground). False switches
#: them off for everyone.
OPTIONS_ENABLED = True

SIZES = {"full": 100, "busy": 75, "half": 50, "sparse": 25}   # % of the seats taken
NEUTRALS = (75, 50, 25, 10, 0)                                # % of neutral fans
MOODS = ("normal", "quiet")
SOUND_EVENTS = "xml/sound/crowd.xml"
SOUND_CONSTANTS = "xml/sound/crowdconst.xml"

NEUTRAL = 25         # % of neutral fans, unless chosen
VISITORS = 1 / 6     # of the supporters, the visitors' (a full neutral-free ground: one corner)


# ── kit colours ─────────────────────────────────────────────────────────────

def _common(im, n=8):
    """[(count, (r, g, b))] of `im`, most common first."""
    q = im.resize((64, 64)).quantize(n, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette()
    return [(c, tuple(pal[i * 3:i * 3 + 3])) for c, i in sorted(q.getcolors(), reverse=True)]


def kit_colours(path):
    """[(r, g, b), (r, g, b)]: the main colour of the kit texture at `path`
    (front of the shirt = its lower half) and the next clearly different one
    of the whole kit (shorts, trims); [] when it can't be read."""
    try:
        im = Image.open(path).convert("RGB")
    except (OSError, ValueError):
        return []
    w, h = im.size
    main = _common(im.crop((0, h // 2, w, h)))[0][1]
    for _n, c in _common(im):
        if sum((a - b) ** 2 for a, b in zip(c, main)) > 100 ** 2:
            return [main, c]
    return [main]


# ── pictures ────────────────────────────────────────────────────────────────

NIGHT = 0.62         # the game's dimmer pictures (every light but the sun's), next to the day's


def _light(entries):
    """1 for the game's daylight pictures, NIGHT for its other set."""
    rgba = np.array(entries["lo00"].decode())
    return 1.0 if rgba[..., :3][rgba[..., 3] > 128].mean() > 84 else NIGHT


def paint_crowd(blob, wear, sprites, gaps=True, supporters=None, calm=False):
    """(Crowd.fsh bytes, light) with the mod's supporters in its 16 pictures
    (crowd_fans.sheets), in the outfits `wear`; (None, 1) when they aren't
    the game's own pictures."""
    from backend.mod_utils import build_fsh, fsh_entries
    from shared.omodel.fshlib import Fsh
    entries = {e.name: e for e in Fsh(blob).entries if e.code == 0x62}
    if not crowd_fans.known(entries):
        return None, 1.0
    light, by = _light(entries), crowd_fans.SHRINK
    drawn = crowd_fans.sheets(wear, sprites, light, gaps, supporters, calm)
    shape = struct.pack("<HH6xH", crowd_fans.W // by, crowd_fans.H * crowd_fans.VERSIONS // by, crowd_fans.LEVELS << 12)

    def dressed_block(tag, block):
        # What follows the game's own pixels goes with the new ones: it keeps
        # the picture's texture there. Without it, it makes and uploads the
        # texture again at every use, four times a frame (6 ms of CPU).
        size = struct.unpack_from("<I", block)[0] >> 8
        after = block[size:] if size else b""
        pixels = drawn[tag]
        return struct.pack("<I", 0x62 | (16 + len(pixels) << 8 if after else 0)) + shape + pixels + after
    return build_fsh(blob[12:16], [(tag, dressed_block(tag, block) if tag in drawn else block)
                                   for tag, block in fsh_entries(blob)]), light


# ── stands ──────────────────────────────────────────────────────────────────

def stands(meshes, blocks) -> set:
    """The textures the crowd's blocks stand on (shape names)."""
    crowd = {id(q[0]) for b in blocks for q in b.quads}
    pick = np.random.default_rng(0).choice(len(blocks), min(150, len(blocks)), False)
    feet = [blocks[i].centre for i in pick]
    spots, names = [], []
    for m in meshes:
        if not m.triangles or id(m) in crowd or not m.shapename:
            continue
        tri = np.array(m.positions, np.float32)[np.array(m.triangles)]
        for w in ((1 / 3, 1 / 3, 1 / 3), (0.6, 0.2, 0.2), (0.2, 0.6, 0.2), (0.2, 0.2, 0.6)):
            spots.append(np.einsum("i,nij->nj", np.array(w, np.float32), tri))
            names.append(m.shapename)
    if not feet or not spots:
        return set()
    ends = np.cumsum([len(s) for s in spots])
    x, y, z = np.ascontiguousarray(np.concatenate(spots).T)         # by axis: ten times quicker
    count, away, axis = {}, np.empty_like(x), np.empty_like(x)
    for foot in np.array(feet, np.float32):
        np.subtract(x, foot[0], away)
        away *= away
        for line, at in ((y, foot[1]), (z, foot[2])):
            np.subtract(line, at, axis)
            axis *= axis
            away += axis
        name = names[int(np.searchsorted(ends, away.argmin(), "right"))]
        count[name] = count.get(name, 0) + 1
    return {n for n, k in count.items() if k >= 0.02 * len(pick)}


def _write_levels(data, entry, image):
    """`image` over a texture of an FSH, with its smaller copies (how many:
    the top 4 bits of the block's header) when it has some."""
    levels, at, (w, h) = data[entry.pixofs - 1] >> 4, entry.pixofs, image.size
    for _ in range(levels + 1):
        if min(w, h) < 4:
            break
        a = np.asarray(image.resize((w, h), Image.BOX))
        pixels = crowd_dxt.dxt1(a) if entry.code == 0x60 else crowd_dxt.dxt5_whole(a)
        data[at:at + len(pixels)] = pixels
        at, w, h = at + len(pixels), w // 2, h // 2


def empty_seats(blob, meshes, blocks):
    """Textures.fsh bytes with the crowds painted on the stands replaced by
    empty seats (backend/crowd_seats.py); None when there are none."""
    from shared.omodel.fshlib import Fsh
    fsh = Fsh(blob)
    under, changed = stands(meshes, blocks), False
    for e in fsh.entries:
        if e.name in under and e.code in (0x60, 0x62):
            image = e.decode()
            if crowd_seats.crowded(image):
                _write_levels(fsh.blob, e, crowd_seats.empty(image))
                changed = True
    return bytes(fsh.blob) if changed else None


def share_out(fill):
    """(full, half empty) shares of the seats that leave the stands `fill`
    (0..1) full; the other blocks are taken away."""
    fill = max(0.05, min(1.0, fill))
    half = min((1 - fill) / (1 - crowd_fans.HALF), 0.5, fill / crowd_fans.HALF)
    return fill - half * crowd_fans.HALF, half


def seat_crowd(blob, blocks, fill, away=0.0, seed=5):
    """(Stadium.o bytes, [(block, (side, half empty))]): its stands (`blocks`,
    crowd_panels.blocks) `fill` (0..1) full: full blocks near halfway and low,
    then half-empty ones, the ends and the upper tiers empty first. `away`: the
    share of the crowd in the visitors' blocks, together at one end. Every
    block shows a version of the crowd's pictures for it (crowd_fans.versions),
    from any seat on, some of them mirrored."""
    if not blocks:
        return blob, []
    centres = np.array([b.centre for b in blocks])
    ex, ez = np.abs(centres[:, 0]).max(), np.abs(centres[:, 2]).max()
    axis, other = (2, 0) if ez >= ex else (0, 2)
    ymin, high = centres[:, 1].min(), max(1.0, np.ptp(centres[:, 1]))
    rng = np.random.default_rng(seed)
    wave = rng.uniform(0, 2 * np.pi, 4)
    order, removed = [], [b for b in blocks if b.spare]
    for b in blocks:
        if b.spare:
            continue
        angle = float(np.arctan2(b.centre[other], b.centre[axis]))
        along, height = abs(b.centre[axis]) / max(ex, ez, 1.0), (b.centre[1] - ymin) / high
        # neighbours together: groups, not a random sprinkling
        group = np.sin(5 * angle + wave[0]) + np.sin(11 * angle + 6 * height + wave[1]) + \
            np.sin(23 * angle - 9 * height + wave[2])
        order.append((0.55 * along + 0.35 * height + 0.09 * group + 0.12 * rng.random(), angle, b))
    order.sort(key=lambda p: p[0])
    total = sum(b.seats for b in blocks if not b.spare)
    full, half = (share * total for share in share_out(fill))
    taken, seated, data = 0.0, [], bytearray(blob)
    for _score, angle, b in order:
        if taken < full or not seated:
            seated.append((b.seats, angle, False, b))
        elif taken < full + half:
            seated.append((b.seats * crowd_fans.HALF, angle, True, b))
        else:
            removed.append(b)
        taken += b.seats
    kept = {(id(m), i) for _n, _a, _e, b in seated for m, ids, _t, _s in b.quads for i in ids}
    for b in removed:
        crowd_panels.collapse(data, b, kept)
    # the visitors' corner: from one end round to the side
    seated.sort(key=lambda p: (p[1] - 0.35) % (2 * np.pi))
    visitors, out = away * sum(p[0] for p in seated), []
    versions = crowd_fans.versions(any(p[2] for p in seated))
    for people, _angle, empty, b in seated:
        version = "away" if visitors > 0 else "home", empty
        k = int(rng.choice([i for i, v in enumerate(versions) if v == version]))
        visitors -= people
        first, way = int(rng.integers(0, crowd_panels.SEATS)), 1 if rng.random() < 0.5 else -1
        top, bottom = ((k + v) / len(versions) for v in (crowd_fans.INSET, 1 - crowd_fans.INSET))
        for mesh, ids, tops, ends in b.quads:
            for i, is_top, seat in zip(ids, tops, ends):
                crowd_panels.write(data, mesh, i, (first + way * seat) / crowd_panels.SEATS, top if is_top else bottom)
        out.append((b, version))
    return bytes(data), out


# ── flags ───────────────────────────────────────────────────────────────────

METRE = 52.493                      # game units in one of Crowd.bin's
FLAG_TYPES = {"home": 1, "away": 2}      # the game knows no other: it crashes
FANS_PER_FLAG, FEWEST = 170, 40
MOST = 120               # of both sides: the game crashes with some 200 in view (134 in its own fullest ground)


def plant_flags(blob, seated, supporters, seed=11):
    """Crowd.bin bytes: u32 count, 12 bytes, then a flag each, f32 x y z, u32
    whose (FLAG_TYPES), f32 1, r, g, b (its light); u32 count, 12 bytes and f32
    x y z 1 for each camera flash. Each side's flags, as many as it has
    supporters (`supporters`: their share of its blocks), over its own seats,
    and the flashes over everyone's."""
    count = struct.unpack_from("<I", blob)[0]
    old = np.frombuffer(blob, "<f4", count * 8, 16).reshape(-1, 8)
    flashes = struct.unpack_from("<I", blob, 16 + 32 * count)[0] if len(blob) >= 32 + 32 * count else 0
    rng = np.random.default_rng(seed)
    light = old[:, 5:].mean(0) if count else np.full(3, 0.6)
    lights = {id(b): crowd_3d.light_of(b) for b, _v in seated}
    usual = max(1e-3, float(np.mean(list(lights.values())))) if lights else 1.0

    def spots(blocks, n):
        """`n` places over the blocks, evenly spread by their seats: [(block, x y z)]."""
        ends = np.cumsum([b.seats for b in blocks])
        out = []
        for at in (np.arange(n) + rng.random(n)) * (ends[-1] / n):
            b = blocks[min(int(np.searchsorted(ends, at, "right")), len(blocks) - 1)]
            quad = b.quads[int(rng.integers(len(b.quads)))]
            edges = crowd_panels.corners(quad)
            if edges is None:
                out.append((b, b.centre))
                continue
            (b0, t0), _e0, (b1, t1), _e1 = edges
            along = rng.uniform(0.1, 0.9)
            low, high = b0 + (b1 - b0) * along, t0 + (t1 - t0) * along
            out.append((b, low + (high - low) * rng.uniform(0.4, 0.7) - b.facing * 20))
        return out

    fans = {side: supporters[side] * sum(2 * b.seats * (crowd_fans.HALF if v[1] else 1) for b, v in seated if v[0] == side)
            for side in FLAG_TYPES}
    wanted = {side: max(n / FANS_PER_FLAG, FEWEST if side == "home" else FEWEST / 3) if n >= 1 else 0
              for side, n in fans.items()}
    room, flags = min(1.0, MOST / max(1, sum(wanted.values()))), []
    for side, whose in FLAG_TYPES.items():
        if not wanted[side]:
            continue
        # round the ground
        mine = sorted((b for b, v in seated if v[0] == side), key=lambda b: np.arctan2(b.centre[0], b.centre[2]))
        for b, at in spots(mine, max(1, int(wanted[side] * room))):
            shade = np.clip(light * lights[id(b)] / usual, 0.15, 1.5)
            flags.append(struct.pack("<3fI4f", *(at / METRE), whose, 1.0, *shade))
    flags = [flags[i] for i in rng.permutation(len(flags))]         # they wave in four groups, by their order
    out = [struct.pack("<I12x", len(flags)), *flags, struct.pack("<I12x", flashes if seated else 0)]
    if flashes and seated:
        out += [struct.pack("<4f", *(at / METRE), 1.0) for _b, at in spots([b for b, _v in seated], flashes)]
    return b"".join(out)


# ── scene pack ──────────────────────────────────────────────────────────────

def attendance(spec) -> float:
    """How full (0..1) a match's stands are; `spec`: match_data["crowd"],
    None = the game's own full crowd."""
    if not spec:
        return 1.0
    fill = spec.get("fill")
    return SIZES.get(spec.get("size"), 100) / 100 if fill is None else fill


def fan_shares(neutral):
    """(home, away) shares of the crowd, `neutral` % of it for no team."""
    fans = 1 - max(0, min(100, neutral)) / 100
    return fans * (1 - VISITORS), fans * VISITORS


def dressed(path) -> bool:
    """True for a scene pack already wearing the mod's crowd: its pictures are
    larger than any of the game's. apply() can't change it any more."""
    with open(path, "rb") as fh:
        archive = BigArchive(fh.read())
    name = archive.find("Crowd.fsh")
    if not name:
        return False
    blob = archive.read(name)
    height = struct.unpack_from("<H", blob, struct.unpack_from("<I", blob, 20)[0] + 6)[0]
    return height >= crowd_fans.H * crowd_fans.VERSIONS // crowd_fans.SHRINK


def apply(path, size="full", home=None, away=None, fill=None, shares=None, winter=False, near=None):
    """Put the mod's crowd in the scene pack at `path`: its stands `size`
    (SIZES) full, or exactly `fill` (0..1), with seats instead of a painted
    crowd, and, given the teams' colours, supporters wearing them and waving
    their flags (`shares`: how many are the home and the away team's, the
    others are neutral). winter: coats. near: where to write the 3D crowd's
    file (backend/crowd_3d.py), None = no 3D. False when nothing changed."""
    from shared.omodel.olib import parse_o
    if fill is None:
        fill = SIZES.get(size, 100) / 100
    with open(path, "rb") as fh:
        archive = BigArchive(fh.read())
    names = {n: archive.find(n) for n in ("Stadium.o", "Crowd.fsh", "Crowd.bin", "Textures.fsh")}
    if not names["Stadium.o"] or not names["Crowd.fsh"]:
        return False
    stadium = archive.read(names["Stadium.o"])
    meshes = parse_o(stadium)
    blocks = crowd_panels.blocks(stadium, meshes)
    if not blocks:
        return False
    home_share, away_share = shares or fan_shares(NEUTRAL)
    # the visitors' blocks, and how many wear the colours in each side's
    loyal = 1 - max(0.0, 1 - home_share - away_share) / 2
    corner = min(1.0, away_share / loyal) if home or away else 0.0
    supporters = {"home": min(1.0, home_share / max(0.05, 1 - corner)) if home else 0.0, "away": loyal if away else 0.0}
    seats, seated = seat_crowd(stadium, blocks, fill, corner)
    wear, sprites = crowd_fans.outfits(home or [], away or [], winter), crowd_fans.Sprites(winter)
    with ThreadPoolExecutor(1) as pool:                     # the stands' own texture meanwhile
        painting = pool.submit(paint_crowd, archive.read(names["Crowd.fsh"]), wear, sprites,
                               any(v[1] for _b, v in seated), supporters, bool(near))
        # the painted crowd shows between the rows
        bare = empty_seats(archive.read(names["Textures.fsh"]), meshes, blocks) if names["Textures.fsh"] else None
        pictures, light = painting.result()
    if not pictures:
        return False
    changed = {names["Crowd.fsh"]: pictures, names["Stadium.o"]: seats}
    if near:
        with open(near, "wb") as fh:
            fh.write(crowd_3d.build(meshes, seats, seated, wear, supporters, winter, light))
    if names["Crowd.bin"]:
        changed[names["Crowd.bin"]] = plant_flags(archive.read(names["Crowd.bin"]), seated, supporters)
    if bare:
        changed[names["Textures.fsh"]] = bare
    entries = [(n, changed.get(n) or archive.read(n)) for n in archive.entries]
    with open(path, "wb") as fh:
        fh.write(pack_big(entries))
    return True


# ── sound ───────────────────────────────────────────────────────────────────

QUIET = 0.5          # crowd reactions at half strength
QUIET_DECAY = 1.6    # and dying away faster


def quiet_events(xml):
    """crowd.xml bytes with every reaction's modifier scaled by QUIET."""
    def scale(m):
        return m.group(1) + f"{float(m.group(2)) * QUIET:.2f}".encode() + m.group(3)
    return re.sub(rb'(modifier=")([0-9.]+)(")', scale, xml)


def quiet_constants(xml):
    """crowdconst.xml bytes: excitement builds slower and decays faster."""
    def scale(m):
        name, value = m.group(2).decode(), float(m.group(4))
        if name.startswith("m_rExciteRate") or name.endswith("Bonus") and value > 0:
            value *= QUIET
        elif "Decay" in name and "Threshold" not in name:
            value *= QUIET_DECAY
        else:
            return m.group(0)
        return m.group(1) + m.group(2) + m.group(3) + f"{value:.4g}".encode() + m.group(5)
    return re.sub(rb'(name=")([A-Za-z_]+)(" value=")([-0-9.]+)(")', scale, xml)
