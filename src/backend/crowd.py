"""The crowd of a match: how full the stands are, supporters in the teams'
colours, and a quieter atmosphere.

The game draws the crowd as flat panels over the seats: the meshes tagged
rwh0..rwh3 in a scene pack's Stadium.o (every stock stadium; the exe also
binds rwa0-3 and rwn0-3, never used). Each panel is its own 4-vertex quad,
textured with the 16 pictures of the pack's Crowd.fsh (512x128 DXT5, lo00-03
seated, me01-02, hi00-09 cheering), animated by the game.

- colours: the people's shirts repainted, each seat the same in every picture
  (crowd_fans.py). The pictures become sheets of four versions, home and away
  blocks, full and half empty; each panel shows one of them.
- size: full blocks, half-empty blocks, then panels taken away, and the crowd
  painted on the stands themselves replaced by empty seats (crowd_seats.py).
- mood "quiet": Xml/Sound/crowd.xml modifiers and crowdconst.xml excitement
  rates scaled down (loose copies next to the exe).
"""
import re
import struct

import numpy as np
from PIL import Image

from backend import crowd_fans, crowd_seats
from shared.log import get_logger
from shared.omodel.bigfile import BigArchive, pack_big

log = get_logger(__name__)

#: The crowd choices (quick match, tournament options), shown in expert mode
#: only (outside it: the game's own crowd in every match). False switches
#: them off for everyone.
OPTIONS_ENABLED = True

SIZES = {"full": 100, "busy": 75, "half": 50, "sparse": 25}   # % of the seats taken
MOODS = ("normal", "quiet")
CROWD_TAGS = ("rwh", "rwa", "rwn")
SOUND_EVENTS = "xml/sound/crowd.xml"
SOUND_CONSTANTS = "xml/sound/crowdconst.xml"

# share of fans in home colours / away colours (the rest keep their own)
HOME_SHARE, AWAY_SHARE = 0.55, 0.30
MAX_PANEL = 1500.0   # longest edge of a crowd panel (game units, cm)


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


# ── frames ──────────────────────────────────────────────────────────────────

def _dxt5_alpha_blocks(alpha):
    """alpha: (n, 16) uint8 -> (n, 8) bytes of DXT5 alpha blocks."""
    a0 = alpha.max(1).astype(np.int32)
    a1 = alpha.min(1).astype(np.int32)
    lut = np.empty((len(alpha), 8), np.int32)
    lut[:, 0], lut[:, 1] = a0, a1
    for k in range(1, 7):
        lut[:, k + 1] = ((7 - k) * a0 + k * a1) // 7
    flat = a0 == a1
    lut[flat] = a0[flat, None]
    idx = np.abs(alpha[:, :, None].astype(np.int32) - lut[:, None, :]).argmin(2).astype(np.uint64)
    bits = (idx << (np.arange(16, dtype=np.uint64) * 3)).sum(1, dtype=np.uint64)
    out = np.zeros((len(alpha), 8), np.uint8)
    out[:, 0], out[:, 1] = a0, a1
    for b in range(6):
        out[:, 2 + b] = (bits >> np.uint64(8 * b)) & np.uint64(255)
    return out


def _565(c):
    c = c.astype(np.int32)
    return ((c[..., 0] >> 3) << 11) | ((c[..., 1] >> 2) << 5) | (c[..., 2] >> 3)


def _un565(v):
    r = (v >> 11) & 31
    g = (v >> 5) & 63
    b = v & 31
    return np.stack([(r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2)], -1)


def _dxt_colour_blocks(rgb):
    """rgb: (n, 16, 3) uint8 -> (n, 8) bytes of 4-colour DXT blocks."""
    px = rgb.astype(np.int32)
    lum = px @ np.array([3, 6, 1])
    hi = px[np.arange(len(px)), lum.argmax(1)]
    lo = px[np.arange(len(px)), lum.argmin(1)]
    c0, c1 = _565(hi), _565(lo)
    swap = c0 < c1
    c0, c1 = np.where(swap, c1, c0), np.where(swap, c0, c1)
    e0, e1 = _un565(c0), _un565(c1)
    cols = np.stack([e0, e1, (2 * e0 + e1) // 3, (e0 + 2 * e1) // 3], 1)      # (n, 4, 3)
    d = ((px[:, :, None, :] - cols[:, None, :, :]) ** 2).sum(3)                # (n, 16, 4)
    idx = d.argmin(2).astype(np.uint32)
    idx[c0 == c1] = 0
    bits = (idx << (np.arange(16, dtype=np.uint32) * 2)).sum(1, dtype=np.uint32)
    out = np.zeros((len(px), 8), np.uint8)
    out[:, 0:2] = np.frombuffer(c0.astype("<u2").tobytes(), np.uint8).reshape(-1, 2)
    out[:, 2:4] = np.frombuffer(c1.astype("<u2").tobytes(), np.uint8).reshape(-1, 2)
    out[:, 4:8] = np.frombuffer(bits.astype("<u4").tobytes(), np.uint8).reshape(-1, 4)
    return out


def dxt5_encode(rgba):
    """(h, w, 4) uint8 -> DXT5 bytes (blocks row by row, as the game reads)."""
    h, w = rgba.shape[:2]
    blocks = rgba.reshape(h // 4, 4, w // 4, 4, 4).transpose(0, 2, 1, 3, 4).reshape(-1, 16, 4)
    out = np.concatenate([_dxt5_alpha_blocks(blocks[:, :, 3]), _dxt_colour_blocks(blocks[:, :, :3])], 1)
    return out.tobytes()


def dxt1_encode(rgb):
    """(h, w, 3) uint8 -> DXT1 bytes, no transparency."""
    h, w = rgb.shape[:2]
    return _dxt_colour_blocks(rgb.reshape(h // 4, 4, w // 4, 4, 3).transpose(0, 2, 1, 3, 4).reshape(-1, 16, 3)).tobytes()


def paint_crowd(blob, home, away, supporters):
    """Crowd.fsh bytes with its pictures turned into sheets of VERSIONS
    (backend/crowd_fans.py); None when they aren't the game's own."""
    from backend.mod_utils import build_fsh, fsh_entries
    from shared.omodel.fshlib import Fsh
    pictures = {e.name: np.array(e.decode()) for e in Fsh(blob).entries if e.code == 0x62}
    if not crowd_fans.known(pictures, {(a.shape[1], a.shape[0]) for a in pictures.values()}):
        return None
    people, shirts = crowd_fans.read(pictures)
    versions = crowd_fans.outfits(home, away, supporters)
    drawn, out = {}, []
    for tag, block in fsh_entries(blob):
        source = crowd_fans.STAND_INS.get(tag, tag)
        if source in people:
            if source not in drawn:
                sheet = crowd_fans.sheet(people[source], shirts, versions)
                drawn[source] = (sheet.shape, dxt5_encode(sheet))
            (h, w, _), pixels = drawn[source]
            block = struct.pack("<IHH", 0x62, w, h) + bytes(8) + pixels
        out.append((tag, block))
    return build_fsh(blob[12:16], out)


# ── stands ──────────────────────────────────────────────────────────────────

def _quads(mesh):
    """Lists of vertex indices, one per crowd panel (vertices joined by a
    triangle)."""
    parent = list(range(len(mesh.positions)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    pos = np.array(mesh.positions, np.float32)
    for a, b, c in mesh.triangles:
        # the strip's joins between panels: one long thin triangle, no panel
        if max(np.linalg.norm(pos[a] - pos[b]), np.linalg.norm(pos[b] - pos[c]),
               np.linalg.norm(pos[a] - pos[c])) > MAX_PANEL:
            continue
        ra, rb, rc = find(a), find(b), find(c)
        parent[rb] = ra
        parent[rc] = ra
    groups = {}
    for i in range(len(parent)):
        groups.setdefault(find(i), []).append(i)
    return [g for g in groups.values() if len(g) >= 3]


def _pitch_axes(meshes):
    """(half length, half width, length axis 0=x/2=z) of the pitch, from the
    crowd's own spread when the stadium has no pitch mesh here."""
    pts = np.array([p for m in meshes for p in m.positions], np.float32)
    ex, ez = np.abs(pts[:, 0]).max(), np.abs(pts[:, 2]).max()
    return (ez, ex, 2) if ez >= ex else (ex, ez, 0)


def stands(meshes) -> set:
    """The textures the crowd's panels stand on (shape names)."""
    crowd = [m for m in meshes if (m.shapename or "")[:3] in CROWD_TAGS]
    feet = [np.array([m.positions[i] for i in q], np.float32).mean(0) for m in crowd for q in _quads(m)]
    spots, names = [], []
    for m in meshes:
        if not m.triangles or m in crowd or not m.shapename:
            continue
        tri = np.array(m.positions, np.float32)[np.array(m.triangles)]
        for w in ((1 / 3, 1 / 3, 1 / 3), (0.6, 0.2, 0.2), (0.2, 0.6, 0.2), (0.2, 0.2, 0.6)):
            spots.append(np.einsum("i,nij->nj", np.array(w, np.float32), tri))
            names += [m.shapename] * len(tri)
    if not feet or not spots:
        return set()
    spots = np.concatenate(spots)
    count = {}
    pick = np.random.default_rng(0).choice(len(feet), min(150, len(feet)), False)
    for i in pick:
        name = names[int(((spots - feet[i]) ** 2).sum(1).argmin())]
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
        pixels = dxt1_encode(a[..., :3]) if entry.code == 0x60 else dxt5_encode(a)
        data[at:at + len(pixels)] = pixels
        at, w, h = at + len(pixels), w // 2, h // 2


def empty_seats(blob, meshes):
    """Textures.fsh bytes with the crowds painted on the stands replaced by
    empty seats (backend/crowd_seats.py); None when there are none."""
    from shared.omodel.fshlib import Fsh
    fsh = Fsh(blob)
    under, changed = stands(meshes), False
    for e in fsh.entries:
        if e.name in under and e.code in (0x60, 0x62):
            image = e.decode()
            if crowd_seats.crowded(image):
                _write_levels(fsh.blob, e, crowd_seats.empty(image))
                changed = True
    return bytes(fsh.blob) if changed else None


def share_out(fill):
    """(full, half empty) shares of the panels that leave the stands `fill`
    (0..1) full; the other panels are taken away."""
    fill = max(0.05, min(1.0, fill))
    half = min((1 - fill) / (1 - crowd_fans.HALF), 0.5, fill / crowd_fans.HALF)
    return fill - half * crowd_fans.HALF, half


def seat_crowd(blob, fill, away=0.0, sheets=True, seed=5):
    """Stadium.o bytes with the stands `fill` (0..1) full: full blocks near
    halfway and low, then half-empty ones, the ends and the upper tiers empty
    first. `away`: the share of the crowd in the visitors' blocks, together
    at one end. `sheets`: the pictures are sheets of VERSIONS, each panel is
    given its own."""
    from shared.omodel.olib import parse_o
    meshes = [m for m in parse_o(blob) if (m.shapename or "")[:3] in CROWD_TAGS]
    if not meshes:
        return blob
    half_len, half_wid, axis = _pitch_axes(meshes)
    other = 0 if axis == 2 else 2
    ys = np.array([p[1] for m in meshes for p in m.positions], np.float32)
    ymin, ymax = float(ys.min()), float(max(ys.max(), ys.min() + 1))
    rng = np.random.default_rng(seed)
    wave = rng.uniform(0, 2 * np.pi, 4)
    panels = []
    for m in meshes:
        uv = np.array(m.uvs, np.float32)
        for q in _quads(m):
            c = np.array([m.positions[i] for i in q], np.float32).mean(0)
            angle = float(np.arctan2(c[other], c[axis]))
            along, height = abs(c[axis]) / max(half_len, 1.0), (c[1] - ymin) / (ymax - ymin)
            # neighbours together: groups, not a random sprinkling
            group = np.sin(5 * angle + wave[0]) + np.sin(11 * angle + 6 * height + wave[1]) + \
                np.sin(23 * angle - 9 * height + wave[2])
            score = 0.55 * along + 0.35 * height + 0.09 * group + 0.12 * rng.random()
            panels.append((score, float(np.ptp(uv[q, 0])) or 1.0, angle, m, q))
    panels.sort(key=lambda p: p[0])
    total = sum(p[1] for p in panels)
    full, half = (share * total for share in share_out(fill))
    taken, seated = 0.0, []
    data = bytearray(blob)
    for _score, people, angle, m, q in panels:
        if taken < full or not seated:
            seated.append((people, angle, 0, m, q))
        elif taken < full + half:
            seated.append((people * crowd_fans.HALF, angle, 1, m, q))
        else:
            x, y, z = m.positions[q[0]]
            for i in q:
                struct.pack_into("<3f", data, m.vertex_offset + i * m.stride, x, y, z)
        taken += people
    if not sheets:
        return bytes(data)
    # the visitors' corner: from one end round to the side
    seated.sort(key=lambda p: (p[1] - 0.35) % (2 * np.pi))
    visitors, versions = away * sum(p[0] for p in seated), len(crowd_fans.VERSIONS)
    inset = 0.5 / (crowd_fans.H * versions)
    for people, _angle, half_empty, m, q in seated:
        side = "away" if visitors > 0 else "home"
        visitors -= people
        k = crowd_fans.VERSIONS.index((side, bool(half_empty)))
        us = [m.uvs[i][0] for i in q]
        turn = rng.random() < 0.5                       # half the panels mirrored
        for i in q:
            u, v = m.uvs[i]
            v = min(max((min(max(v, 0.0), 1.0) + k) / versions, k / versions + inset), (k + 1) / versions - inset)
            struct.pack_into("<2f", data, m.vertex_offset + i * m.stride + m.uv_offset,
                             max(us) + min(us) - u if turn else u, v)
    return bytes(data)


# ── scene pack ──────────────────────────────────────────────────────────────

LOYAL = 0.85         # supporters in their colours, in their own blocks


def apply(path, size="full", home=None, away=None, fill=None, shares=None):
    """Rewrite the scene pack at `path`: its stands `size` (SIZES) full, or
    exactly `fill` (0..1), with empty seats where nobody is, and, given the
    teams' colours, supporters wearing them (`shares`: how many wear the home
    and the away ones). False when nothing changed."""
    from shared.omodel.olib import parse_o
    if fill is None:
        fill = SIZES.get(size, 100) / 100
    colours = bool(home or away)
    if fill >= 1 and not colours:
        return False
    with open(path, "rb") as fh:
        archive = BigArchive(fh.read())
    names = {n: archive.find(n) for n in ("Stadium.o", "Crowd.fsh", "Textures.fsh")}
    if not names["Stadium.o"] or not names["Crowd.fsh"]:
        return False
    stadium = archive.read(names["Stadium.o"])
    home_share, away_share = shares or (HOME_SHARE, AWAY_SHARE)
    # the visitors' blocks, and how many wear the colours in each side's
    corner = min(1.0, away_share / LOYAL) if colours else 0.0
    supporters = {"home": min(1.0, home_share / max(0.05, 1 - corner)), "away": LOYAL}
    changed = {}
    pictures = paint_crowd(archive.read(names["Crowd.fsh"]), home or [], away or [], supporters)
    if pictures:
        changed[names["Crowd.fsh"]] = pictures
    changed[names["Stadium.o"]] = seat_crowd(stadium, fill, corner, sheets=bool(pictures))
    if fill < 1 and names["Textures.fsh"]:
        seats = empty_seats(archive.read(names["Textures.fsh"]), parse_o(stadium))
        if seats:
            changed[names["Textures.fsh"]] = seats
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
