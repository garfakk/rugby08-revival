"""Empty seats under the crowd.

Every stock stadium paints a full crowd on its stands (one or two textures of
Textures.fsh, repeated all over), behind the panels of moving people: where
the panels are taken away, painted people are left. empty() gives the same
picture with rows of empty seats instead, in the seats' own colour, which
shows between the painted people; aisles and exits are kept.
"""
import numpy as np
from PIL import Image

BLOCK = 8                       # texels: the picture is judged by blocks
GREY = (118, 122, 130)


def _busy(rgb, size=BLOCK):
    """Per block, True where it looks like people: strong contrasts in both
    directions, many colours."""
    h, w = rgb.shape[0] // size * size, rgb.shape[1] // size * size
    b = rgb[:h, :w].astype(np.float32).reshape(h // size, size, w // size, size, 3).swapaxes(1, 2)
    lum = b.mean(-1)
    dx, dy = np.abs(np.diff(lum, axis=3)).mean((2, 3)), np.abs(np.diff(lum, axis=2)).mean((2, 3))
    chroma = (b - lum[..., None]).reshape(b.shape[:2] + (-1, 3)).std(2).sum(-1)
    return (np.minimum(dx, dy) > 9) & (chroma > 12)


def crowded(image) -> bool:
    """True for a picture of a crowd (of a texture the crowd sits on: some
    adverts are as busy)."""
    rgba = np.asarray(image.convert("RGBA"))
    if min(rgba.shape[:2]) < 64 or (rgba[..., 3] < 200).mean() > 0.02:
        return False
    return _busy(rgba[..., :3]).mean() > 0.4


def _strong(px, least=0.02):
    """The strong red, blue or green there is most of in `px` (n, 3), or None."""
    top, low = px.max(1), px.min(1)
    sat = (top - low) / np.maximum(top, 1)
    r, g, b = px.T
    best, found = least, None
    for mask in ((r == top) & (np.abs(g - b) < 0.16 * r) & (sat > 0.45),          # not skin
                 (b == top) & (b > g + 14) & (sat > 0.42), (g == top) & (sat > 0.35) & (g > r * 1.08)):
        mask = mask & (top > 40) & (top < 190)
        if mask.mean() > best:
            best, found = mask.mean(), np.median(px[mask], 0)
    return found


def seat_colour(rgb):
    """The colour of the seats seen round and between the people, else grey."""
    px = rgb.astype(np.float32)
    edge = np.concatenate([px[:2].reshape(-1, 3), px[-2:].reshape(-1, 3), px[:, :2].reshape(-1, 3),
                           px[:, -2:].reshape(-1, 3)])
    middle = np.median(edge, 0)
    if middle.max() - middle.min() > 0.3 * middle.max():        # the picture ends on its seats
        found = middle
    else:
        found = _strong(px.reshape(-1, 3))
    if found is None:
        return np.array(GREY, np.float32)
    return found * 140 / max(found.max(), 1)


def _row_height(rgb):
    """Texels from one row of seats to the next (the picture's own rows)."""
    line = rgb.astype(np.float32).mean((1, 2))
    line = line - np.convolve(np.pad(line, 20, "wrap"), np.ones(41) / 41, "valid")
    h = len(line)
    power = np.abs(np.fft.rfft(line)) ** 2
    low, high = max(4, h // 40), max(6, h // 8)
    return h / (low + int(power[low:high + 1].argmax()))


def _seats(w, h, rows, colour, seed=4):
    """(h, w, 3): `rows` rows of tip-up seats seen from the pitch."""
    rng = np.random.default_rng(seed)
    k = 2                                               # drawn larger, then reduced
    across = max(4, round(w / (h / rows) * 1.75))
    H, W = h * k, w * k
    y = (np.arange(H) * rows / H)[:, None]
    x = (np.arange(W) * across / W)[None, :]
    fy, fx = y % 1, x % 1
    concrete = np.where(fy > 0.86, 0.62, np.where(fy > 0.78, 0.22, 0.34))[..., None] * np.array([205, 203, 196.])
    out = np.broadcast_to(concrete, (H, W, 3)).copy()
    # back: rounded at the top; seat: folded up in front of it
    dx = np.abs(fx - 0.5)
    back = (dx < 0.41 - 0.12 * np.clip((0.2 - fy) / 0.12, 0, 1) ** 2) & (fy > 0.08) & (fy < 0.72)
    light = np.where(fy < 0.44, 0.95 - 0.35 * fy, 0.62 + 0.5 * (fy - 0.44)) * (1 - 0.5 * dx)
    light = np.where(np.abs(fy - 0.44) < 0.025, 0.4, light)
    each = rng.normal(1, 0.05, (rows, across))[(y.astype(int) % rows)[:, 0]][:, (x.astype(int) % across)[0]]
    out = np.where(back[..., None], np.asarray(colour)[None, None] * (light * each * 1.12)[..., None], out)
    small = Image.fromarray(np.clip(out, 0, 255).astype(np.uint8)).resize((w, h), Image.LANCZOS)
    return np.asarray(small).astype(np.float32)


def _grass(w, h, colour, seed=4):
    rng = np.random.default_rng(seed)
    out = np.zeros((h, w), np.float32)
    for step, much in ((1, 0.10), (4, 0.10), (16, 0.08)):
        noise = rng.normal(0, much, (-(-h // step), -(-w // step)))
        out += np.kron(noise, np.ones((step, step)))[:h, :w]
    return np.asarray(colour)[None, None] * (0.85 + out)[..., None]


def _patches(mask, least):
    """`mask` (blocks) without the patches smaller than `least` blocks."""
    out, seen = np.zeros_like(mask), np.zeros_like(mask)
    h, w = mask.shape
    for start in zip(*np.nonzero(mask)):
        if seen[start]:
            continue
        patch, todo = [], [start]
        seen[start] = True
        while todo:
            y, x = todo.pop()
            patch.append((y, x))
            for q in (((y + 1) % h, x), ((y - 1) % h, x), (y, (x + 1) % w), (y, (x - 1) % w)):
                if mask[q] and not seen[q]:
                    seen[q] = True
                    todo.append(q)
        if len(patch) >= least:
            for q in patch:
                out[q] = True
    return out


def _aisles(rgb, step=4):
    """(h, w) True on the aisles and exits: large patches without the sharp
    side-to-side contrasts of people."""
    h, w = rgb.shape[:2]
    lum = rgb.astype(np.float32).mean(-1)
    edges = np.pad(np.abs(lum - np.roll(lum, 1, 1)), 4, "wrap")
    edges = np.lib.stride_tricks.sliding_window_view(edges, (9, 9))[::step, ::step].mean((2, 3))
    plain = _patches(edges < 0.55 * np.median(edges), 0.02 * edges.size)
    return np.kron(plain, np.ones((step, step), bool))[:h, :w]


def empty(image):
    """The picture of a crowd with its seats empty."""
    rgba = np.asarray(image.convert("RGBA")).copy()
    rgb = rgba[..., :3]
    h, w = rgb.shape[:2]
    rows = _row_height(rgb)
    mask = ~_aisles(rgb)
    colour = seat_colour(rgb)
    if colour[1] == colour.max() and colour[1] > 1.35 * colour[2]:          # a grass bank
        seats = _grass(w, h, colour * 0.75)
    else:
        seats = _seats(w, h, max(2, round(h / rows)), colour)
    # as light as the people were
    level = rgb[mask].mean() / 118.0 if mask.any() else 1.0
    rgba[..., :3] = np.where(mask[..., None], np.clip(seats * np.clip(level, 0.45, 1.25), 0, 255), rgb)
    return Image.fromarray(rgba)
