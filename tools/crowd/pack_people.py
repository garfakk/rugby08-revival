"""Packs the rendered supporters (render_people.py) in src/assets/crowd:
<season>.webp (every small picture, trimmed), <season>_masks.webp, <season>.json
(where each one is), <season>_3d* (the 3D people of crowd_3d.py) and
<season>_small* (their pictures from afar).

    python tools/crowd/pack_people.py SPRITES_FOLDER
"""
import json
import os
import sys

import numpy as np
from PIL import Image

sys.path[:0] = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "src")]
from backend import crowd_3d as c3, crowd_fans as cf                            # noqa: E402

ACROSS = 4096
COARSE = 300                # triangles of the 3D people far away, at most
CELL = (128, 256)           # a front or a back of the 3D people


def _sized(planes, size):
    """(h, w, n) float planes at (w, h) `size`, each texel the mean of what it covers."""
    return np.stack([np.asarray(Image.fromarray(planes[..., k]).resize(size, Image.BOX)) for k in range(planes.shape[2])], -1)


def _load(path, size):
    """(rgba, masks) of a render at (w, h) `size`, whatever is transparent left out."""
    a = np.asarray(Image.open(path + ".png").convert("RGBA")).astype(np.float32)
    a[..., :3] *= a[..., 3:] / 255
    a = _sized(a, size)
    a[..., :3] *= 255 / np.maximum(a[..., 3:], 1)
    rgba = np.clip(a + 0.5, 0, 255).astype(np.uint8)
    masks = _sized(np.asarray(Image.open(path + "m.png").convert("RGB")).astype(np.float32), size)
    masks = np.clip(masks / (np.maximum(rgba[..., 3:].astype(np.float32), 1) / 255), 0, 255)
    return rgba, np.where(rgba[..., 3:] > 0, (masks / 51 + 0.5).astype(np.uint8) * 51, 0).astype(np.uint8)


def _small(a):
    """Half precision: a millimetre."""
    return a.astype(np.float16) if a.dtype.kind == "f" else a


def _coarse(v, faces, bones, weights, most=COARSE):
    """The shape with corners close to each other made one, `most` triangles left."""
    for cell in np.arange(0.03, 0.12, 0.004):
        key = np.c_[np.floor(v / cell + 0.5).astype(int), bones[:, 0] // 2]
        _k, first, at = np.unique(key, axis=0, return_index=True, return_inverse=True)
        at = at.reshape(-1)
        count = np.bincount(at)
        f = at[faces]
        f = f[(f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])]
        f = f[np.unique(np.sort(f, 1), axis=0, return_index=True)[1]]
        if len(f) <= most:
            break
    spots = np.stack([np.bincount(at, v[:, k]) / count for k in range(3)], 1)
    return spots, f, bones[first], weights[first]


def _shapes(z):
    """What the program keeps of a render's .npz: per detail its corners,
    triangles, bones and weights, and which triangles face front."""
    out = {k: z[k] for k in ("m", "frames", "hv", "hw", "hc") if k in z.files}
    for detail in (0, 1):
        v, f, b, w = (z[f"{k}{detail}"] for k in "vfbw")
        used, f = np.unique(f, return_inverse=True)
        f = f.reshape(-1, 3)
        v, b, w = v[used].astype(np.float64), b[used], w[used]
        if detail and len(f) > COARSE:
            v, f, b, w = _coarse(v, f, b, w)
        normal = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
        out.update({f"v{detail}": v, f"f{detail}": f.astype(np.uint16), f"b{detail}": b, f"w{detail}": w[:, 0],
                    f"front{detail}": normal[:, 1] < 0})
    return {k: _small(a) for k, a in out.items()}


def _reduced(sprites):
    """{pose: (rgba, masks)} of everybody's small pictures side by side: c3.SMALL_TALL metres of each from the foot of the back row's panel."""
    tall, wide = round(c3.SMALL_TALL * 100 * cf.SCALE), cf.SPRITE_W
    out = {}
    for pose in cf.POSES:
        both = np.zeros((c3.SMALL_H, cf.PEOPLE * c3.SMALL_W, 7), np.float32)
        foot = cf.SPRITE_H - round((cf.CUT[pose[:2]][1] - cf.LOWEST) * 100 * cf.SCALE)
        for person in range(cf.PEOPLE):
            x, y, w, h, left, top = sprites.where[f"{person}{pose}"]
            cut = np.zeros((tall, wide, 7), np.uint8)
            first, last = max(0, top - foot + tall), min(tall, top - foot + tall + h)
            rows = slice(y + first - (top - foot + tall), y + last - (top - foot + tall))
            cut[first:last, left:left + w, :4] = sprites.rgba[rows, x:x + w]
            cut[first:last, left:left + w, 4:] = sprites.masks[rows, x:x + w]
            seen = cut[..., 3:4].astype(np.float32) / 255
            flat = np.concatenate([cut[..., :3] * seen, cut[..., 3:4], cut[..., 4:] * seen], -1)
            for k in range(7):
                both[:, person * c3.SMALL_W:(person + 1) * c3.SMALL_W, k] = \
                    Image.fromarray(flat[..., k]).resize((c3.SMALL_W, c3.SMALL_H), Image.BOX)
        lift = 255 / np.maximum(both[..., 3:4], 1)
        out[pose] = (np.concatenate([both[..., :3] * lift, both[..., 3:4]], -1), both[..., 4:] * lift)
    return out


def pack_small(season, target):
    """<season>_small.webp and its masks: the far crowd's pictures, a pose a row."""
    each = _reduced(cf.Sprites(season == "winter"))
    name = os.path.join(target, season + "_small")
    for k, end, options in ((0, "", {"quality": 92, "alpha_quality": 95}), (1, "_masks", {"lossless": True})):
        rows = np.concatenate([each[pose][k] for pose in cf.POSES])
        Image.fromarray(np.clip(rows + 0.5, 0, 255).astype(np.uint8)).save(name + end + ".webp", method=6, **options)


def pack(source, season, target):
    letter = season[0]
    shelves, where = [], {}
    x = y = tall = 0
    for person in range(cf.PEOPLE):
        for pose in cf.POSES:
            rgba, masks = _load(os.path.join(source, f"{letter}{person:02d}{pose}"), (cf.SPRITE_W, cf.SPRITE_H))
            ys, xs = np.nonzero(rgba[..., 3] > 3)
            box = slice(ys.min(), ys.max() + 1), slice(xs.min(), xs.max() + 1)
            rgba, masks = rgba[box], masks[box]
            h, w = rgba.shape[:2]
            if x + w > ACROSS:
                x, y, tall = 0, y + tall + 2, 0
            where[f"{person}{pose}"] = [x, y, w, h, int(xs.min()), int(ys.min())]
            shelves.append((x, y, rgba, masks))
            x, tall = x + w + 2, max(tall, h)
    size = (y + tall, ACROSS)
    everyone, marks = np.zeros(size + (4,), np.uint8), np.zeros(size + (3,), np.uint8)
    for x, y, rgba, masks in shelves:
        h, w = rgba.shape[:2]
        everyone[y:y + h, x:x + w], marks[y:y + h, x:x + w] = rgba, masks
    name = os.path.join(target, season)
    Image.fromarray(everyone).save(name + ".webp", quality=86, alpha_quality=90, method=6)
    Image.fromarray(marks).save(name + "_masks.webp", lossless=True, quality=100, method=4)
    with open(name + ".json", "w", encoding="utf-8") as fh:
        json.dump(where, fh, separators=(",", ":"))
    # the 3D people: the fronts and backs in one picture (a row each: rgba, masks), and their shapes
    cells = np.zeros((cf.PEOPLE * CELL[1], 2 * CELL[0], 4), np.uint8)
    marks = np.zeros(cells.shape[:2] + (3,), np.uint8)
    shapes = {}
    for person in range(cf.PEOPLE):
        for k, side in enumerate("fb"):
            rgba, masks = _load(os.path.join(source, f"{letter}{person:02d}t{side}"), CELL)
            at = slice(person * CELL[1], (person + 1) * CELL[1]), slice(k * CELL[0], (k + 1) * CELL[0])
            cells[at], marks[at] = rgba, masks
        with np.load(os.path.join(source, f"{letter}{person:02d}.npz")) as z:
            shapes.update({f"{person}_{k}": a for k, a in _shapes(z).items()})
    Image.fromarray(cells).save(name + "_3d.webp", quality=88, alpha_quality=90, method=6)
    Image.fromarray(marks).save(name + "_3d_masks.webp", lossless=True, quality=100, method=4)
    np.savez_compressed(name + "_3d.npz", **shapes)
    pack_small(season, target)


if __name__ == "__main__":
    folder = cf.folder()
    os.makedirs(folder, exist_ok=True)
    for one in sys.argv[2:] or ("summer", "winter"):
        pack(sys.argv[1], one, folder)
    for one in sorted(os.listdir(folder)):
        print(one, os.path.getsize(os.path.join(folder, one)) // 1024, "KB")
