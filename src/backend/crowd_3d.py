"""The 3D crowd of a match: crowd3d.dat, read by rugby08patches.dll
(crowd3d.cpp, [patches] crowd3d = 1).

Every seat has its own person, outfit (crowd_fans.outfits), size and shade,
the same from anywhere: the DLL draws them in 3D (two details) near the camera
and as small pictures, one each, far from it. Little-endian:

    head        "C3D4", then u32: PEOPLE, 16 pictures, BONES, 2 details, SETS,
                texture width, height, smaller copies, the same of the small
                pictures, meshes, blocks, seats
    texture     DXT1, its smaller copies after it: a set above the other
    small       DXT5, its smaller copies after it: the 16 pictures one above the
                other, everybody in every set in each
    bones       f32 [person][picture][bone][3][4]
    shapes      per detail, per person: u32 vertices, u32 indices,
                f32 [8] a vertex (x y z, bone, bone, weight of the first, u, v), u16 indices
    meshes      u32 vertices, u32 indices, first block, blocks, f32 [3][3] its first, middle
                and last vertex, to know it from another of the same size
    blocks      f32 centre x y z, radius, facing x z, size, light; u32 first seat, seats
    seats       f32 x y z; u8 person, set, a turn (i8), and bits: 0-2 shade, 3-5 size, 7 front row
"""
import os
import struct
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image

from backend import crowd_dxt, crowd_fans, crowd_panels

FILE = "crowd3d.dat"
MAGIC = b"C3D4"
BONES = 14
LEGS = slice(8, 12)
CELL_W, CELL_H = 128, 256                   # the front or the back of a person
ACROSS, WIDTH, HEIGHT = 32, 4096, 4096      # cells across; a set every HEIGHT / 8
SMALL_W, SMALL_H, SMALL_WIDTH = 32, 64, 4096    # a small picture, and all of them
SMALL_LEVELS, SMALL_TALL = 3, 1.75          # its smaller copies; what it shows of a person's height, in metres
LEVELS = 4
WIDE, LOW, HIGH = 0.80, 0.30, 1.82          # what a cell shows of a person, in metres
PATCH = 10                                  # texels in a cell's lower corners: the held scarf's two colours
BEHIND = (22.0, 52.0)                       # the rows, behind their panel: elbows stay on the stand's side of a board
#: a person's axes (x to the right, y away, z up, metres) to the stadium's (right, up, forward)
AXES = np.array([[100.0, 0, 0, 0], [0, 0, 100.0, 0], [0, -100.0, 0, 0], [0, 0, 0, 1]])


def _spread(image):
    """The picture's colours over what is transparent round them."""
    if min(image.shape[:2]) < 2:
        return image[..., :3] / np.maximum(image[..., 3:], 1e-3) * 255
    far = _spread(crowd_fans.smaller(image)).repeat(2, 0).repeat(2, 1)
    share = np.clip(image[..., 3:] / 255, 0, 1)
    return image[..., :3] + far * (1 - share)


def texture(wear, winter, gain):
    """DXT1 bytes: everybody's front and back in every set."""
    name = os.path.join(crowd_fans.folder(), ("winter" if winter else "summer") + "_3d")
    with Image.open(name + ".webp") as im:
        rgba = np.asarray(im.convert("RGBA"))
    with Image.open(name + "_masks.webp") as im:
        masks = np.asarray(im.convert("RGB"))

    def make(worn):
        sheet, out = np.zeros((HEIGHT // len(wear), WIDTH, 3), np.float32), []
        for person in range(crowd_fans.PEOPLE):
            rows = slice(person * CELL_H, (person + 1) * CELL_H)
            colours = wear[worn][person]
            for back in (0, 1):
                part = rows, slice(back * CELL_W, (back + 1) * CELL_W)
                cell = _spread(crowd_fans.dress(crowd_fans.undress(rgba[part], masks[part]), colours, gain))
                for k, x in ((2, 0), (1, CELL_W - PATCH)):
                    cell[-PATCH:, x:x + PATCH] = np.array(colours[k], np.float32) * 0.92 * gain
                x, y = _cell(person, back)
                sheet[y:y + CELL_H, x:x + CELL_W] = cell
        for _level in range(LEVELS + 1):
            out.append(crowd_dxt.dxt1(sheet))
            h, w = sheet.shape[:2]
            sheet = sheet.reshape(h // 2, 2, w // 2, 2, 3).mean((1, 3))
        return out
    with ThreadPoolExecutor(2) as pool:
        sets = list(pool.map(make, range(len(wear))))
    return b"".join(one[level] for level in range(LEVELS + 1) for one in sets)


def _reduced(winter):
    """{pose: (rgba, masks)}: everybody's small pictures side by side."""
    name = os.path.join(crowd_fans.folder(), ("winter" if winter else "summer") + "_small")
    with Image.open(name + ".webp") as im:
        rgba = np.asarray(im.convert("RGBA"))
    with Image.open(name + "_masks.webp") as im:
        masks = np.asarray(im.convert("RGB"))
    return {pose: (rgba[k * SMALL_H:(k + 1) * SMALL_H], masks[k * SMALL_H:(k + 1) * SMALL_H])
            for k, pose in enumerate(crowd_fans.POSES)}


def small_pictures(wear, winter, gain):
    """(DXT5 bytes, height): everybody in every set, in each of the 16 pictures."""
    each = SMALL_WIDTH // SMALL_W
    rows = -(-len(wear) * crowd_fans.PEOPLE // each)
    reduced = _reduced(winter)

    def make(pose):
        """Per level, the picture's DXT blocks (rows, blocks across, 16 bytes)."""
        rgba, masks = reduced[pose]
        strip, out = np.zeros((rows * SMALL_H, SMALL_WIDTH, 4), np.float32), []
        for worn, set_ in enumerate(wear):
            for person in range(crowd_fans.PEOPLE):
                x, y = _small_cell(person, worn)
                at = slice(person * SMALL_W, (person + 1) * SMALL_W)
                strip[y:y + SMALL_H, x:x + SMALL_W] = crowd_fans.dress(
                    crowd_fans.undress(rgba[:, at], masks[:, at]), set_[person], gain)
        for _level in range(SMALL_LEVELS + 1):
            out.append(np.frombuffer(crowd_dxt.dxt5(strip), np.uint8).reshape(strip.shape[0] // 4, -1, 16))
            strip = crowd_fans.smaller(strip)
        return out
    with ThreadPoolExecutor(2) as pool:
        poses = dict(zip(crowd_fans.POSES, pool.map(make, crowd_fans.POSES)))
    out = []
    for level in range(SMALL_LEVELS + 1):
        w, h = SMALL_W >> level, SMALL_H >> level
        for name in crowd_fans.NAMES:
            who = [crowd_fans.pose_of(name, person) for person in range(crowd_fans.PEOPLE)]
            if len(set(who)) == 1:
                out.append(poses[who[0]][level].tobytes())
                continue
            strip = poses[who[0]][level].copy()             # some up, some seated
            for worn in range(len(wear)):
                for person in range(crowd_fans.PEOPLE):
                    x, y = (v >> level for v in _small_cell(person, worn))
                    at = slice(y // 4, (y + h) // 4), slice(x // 4, (x + w) // 4)
                    strip[at] = poses[who[person]][level][at]
            out.append(strip.tobytes())
    return b"".join(out), rows * SMALL_H * len(crowd_fans.NAMES)


def _small_cell(person, worn):
    n, each = worn * crowd_fans.PEOPLE + person, SMALL_WIDTH // SMALL_W
    return n % each * SMALL_W, n // each * SMALL_H


def _cell(person, back):
    n = person * 2 + back
    return n % ACROSS * CELL_W, n // ACROSS * CELL_H


def _corner_uv(person, colour):
    x, y = _cell(person, 0)
    x += PATCH / 2 if colour == 0 else CELL_W - PATCH / 2
    return x / WIDTH, (y + CELL_H - PATCH / 2) / HEIGHT


def _shape(z, person, detail):
    """(vertices (n, 8) float32, indices) of a person; `z`: the season's shapes."""
    def get(name):
        return z.get(f"{person}_{name}")
    v, faces, front = get(f"v{detail}").astype(np.float64), get(f"f{detail}").astype(int), get(f"front{detail}")
    n = len(v)
    used, index = np.unique(np.where(front[:, None], faces, faces + n), return_inverse=True)
    back = used >= n
    at = used % n
    x = np.clip(np.where(back, -1, 1) * v[at, 0] / WIDE + 0.5, 0.02, 0.98)
    y = np.clip((HIGH - v[at, 2]) / (HIGH - LOW), 0.01, 0.99)
    corner = np.array([_cell(person, 0), _cell(person, 1)])[back.astype(int)]
    uv = (corner + np.stack([x * CELL_W, y * CELL_H], 1)) / (WIDTH, HEIGHT)
    place = (v[at] @ AXES[:3, :3].T)
    out = np.concatenate([place, get(f"b{detail}")[at], get(f"w{detail}")[at][:, None], uv], 1)
    held = get("hv")
    if held is not None:                                    # the scarf held up
        weight = get("hw")[:, None]
        colour = np.array([_corner_uv(person, c) for c in get("hc").tolist()])
        extra = np.concatenate([held @ AXES[:3, :3].T, np.full((len(held), 1), 12), np.full((len(held), 1), 13),
                                weight, colour], 1)
        index = np.concatenate([index.reshape(-1), len(out) + np.arange(len(held))])
        out = np.concatenate([out, extra])
    return out.astype("<f4"), index.reshape(-1).astype("<u2")


def shapes(winter):
    """(bones, shapes) bytes of the file."""
    with np.load(os.path.join(crowd_fans.folder(), ("winter" if winter else "summer") + "_3d.npz")) as z:
        z = {k: z[k] for k in z.files}
    back = np.linalg.inv(AXES)
    bones = np.zeros((crowd_fans.PEOPLE, len(crowd_fans.NAMES), BONES, 3, 4), "<f4")
    for person in range(crowd_fans.PEOPLE):
        poses = z[f"{person}_frames"].tolist()
        for n, name in enumerate(crowd_fans.NAMES):
            pose = crowd_fans.pose_of(name, person)
            moves = np.zeros((BONES, 4, 4))
            moves[:, :3], moves[:, 3, 3] = z[f"{person}_m"][poses.index(pose)], 1
            moves = AXES @ moves @ back
            moves[:, 1, 3] -= 100 * crowd_fans.CUT[pose[:2]][1]
            if pose[:2] == "lo":                            # knees don't go through the board in front
                moves[LEGS, 2] *= 0.3
            bones[person, n] = moves[:, :3]
    out = [bones.tobytes()]
    for detail in (0, 1):
        for person in range(crowd_fans.PEOPLE):
            vertices, index = _shape(z, person, detail)
            out.append(struct.pack("<II", len(vertices), len(index)) + vertices.tobytes() + index.tobytes()
                       + b"\0" * (index.nbytes % 4))
    return b"".join(out)


def light_of(block):
    """The light (0..1) the stadium's maker put on the block."""
    c = np.array([m.colors[i] for m, ids, _t, _e in block.quads for i in ids], np.uint32)
    return float(np.stack([c >> 16 & 255, c >> 8 & 255, c & 255], -1).mean()) / 255


def _seats(block, version, share, decks, rng):
    """(positions, (person, set, turn, bits)), size of the block's people."""
    side, half = version
    places, marks, sizes = [], [], []
    people = [deck.take(block.seats) for deck in decks]
    sets = [crowd_fans.choose(side, share, who, rng) for who in people]
    gone = [crowd_fans.missing(block.seats, rng) if half else np.zeros(block.seats, bool) for _row in (0, 1)]
    for quad in block.quads:
        ends = crowd_panels.corners(quad)
        if ends is None:
            continue
        (b0, t0), e0, (b1, t1), e1 = ends
        sizes.append(np.linalg.norm((t0 + t1 - b0 - b1) / 2) * crowd_fans.SCALE / crowd_fans.H)
        for row in (0, 1):
            seats = np.arange(max(0, int(np.ceil(min(e0, e1) - crowd_fans.PLACE[row] - 1e-6))), block.seats)
            seats = seats[(seats + crowd_fans.PLACE[row] < max(e0, e1) - 1e-6) & ~gone[row][seats]]
            at = seats + crowd_fans.PLACE[row] + rng.uniform(-0.08, 0.08, len(seats))
            places.append(b0 + (b1 - b0) * ((at - e0) / (e1 - e0))[:, None] - block.facing * BEHIND[row]
                          + (0, crowd_fans.LIFT[row], 0))
            turn = rng.integers(-20, 21, len(seats)).astype(np.int8).view(np.uint8)
            bits = rng.integers(0, 64, len(seats)) | (128 if row == 0 else 0)
            marks.append(np.stack([people[row][seats], sets[row][seats], turn, bits], 1).astype(np.uint8))
    if not places:
        return np.zeros((0, 3)), np.zeros((0, 4), np.uint8), 1.0
    return np.concatenate(places), np.concatenate(marks), float(np.clip(np.mean(sizes) / crowd_fans.SIZE, 0.85, 1.2)) * crowd_fans.SIZE


def build(meshes, blob, seated, wear, supporters, winter=False, gain=1.0):
    """The bytes of crowd3d.dat. meshes: parse_o of the Stadium.o; blob: its
    bytes once seated; seated: what crowd.seat_crowd put where; wear:
    crowd_fans.outfits; supporters: their share of each side's blocks."""
    rng = np.random.default_rng(3)
    decks = crowd_fans.Deck(rng), crowd_fans.Deck(rng)
    drawn, blocks, seats, marks, first_seat = [], [], [], [], 0
    for mesh in crowd_panels.crowd_meshes(meshes):
        mine = [(b, version) for b, version in seated if b.quads[0][0] is mesh]
        # going round the ground: the ones in view together
        mine.sort(key=lambda s: np.arctan2(s[0].centre[0], s[0].centre[2]))
        n = len(mesh.positions)
        probe = [c for i in (0, n // 2, n - 1) for c in struct.unpack_from("<3f", blob, mesh.vertex_offset + i * mesh.stride)]
        drawn.append((n, len(mesh.indices), len(blocks), len(mine), *probe))
        for b, version in mine:
            corners = np.array([mesh.positions[i] for q in b.quads for i in q[1]])
            places, who, size = _seats(b, version, supporters[version[0]], decks, rng)
            radius = np.linalg.norm(corners - b.centre, axis=1).max() + 90
            blocks.append(struct.pack("<8f2I", *b.centre, radius, b.facing[0], b.facing[2], size,
                                      light_of(b), first_seat, len(places)))
            first_seat += len(places)
            seats.append(places)
            marks.append(who)
    spots = np.zeros(first_seat, np.dtype([("at", "<f4", 3), ("who", "u1", 4)]))
    if first_seat:
        spots["at"], spots["who"] = np.concatenate(seats), np.concatenate(marks)
    small, tall = small_pictures(wear, winter, gain)
    head = struct.pack("<14I", crowd_fans.PEOPLE, len(crowd_fans.NAMES), BONES, 2, len(wear), WIDTH, HEIGHT, LEVELS,
                       SMALL_WIDTH, tall, SMALL_LEVELS, len(drawn), len(blocks), first_seat)
    return b"".join([MAGIC, head, texture(wear, winter, gain), small, shapes(winter),
                     b"".join(struct.pack("<4I9f", *d) for d in drawn), b"".join(blocks), spots.tobytes()])
