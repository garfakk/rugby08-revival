"""Quick DXT encoding (numpy) of the crowd's pictures: 4x4 blocks, each with
two colours and two steps between them. Texels are kept in planes, (16, n)
for n blocks: numpy is many times quicker along the first axis."""
import numpy as np

CHUNK = 2048                # blocks at a time: they stay in the processor's cache


def _planes(channel):
    """(h, w) -> (16, blocks)."""
    h, w = channel.shape
    return channel.reshape(h // 4, 4, w // 4, 4).transpose(1, 3, 0, 2).reshape(16, -1)


def _pack565(r, g, b):
    return ((np.clip(r, 0, 255) * (31 / 255) + 0.5).astype(np.uint32) << 11
            | (np.clip(g, 0, 255) * (63 / 255) + 0.5).astype(np.uint32) << 5
            | (np.clip(b, 0, 255) * (31 / 255) + 0.5).astype(np.uint32))


def _unpack565(v):
    return [(v >> 11) * np.float32(255 / 31), (v >> 5 & 63) * np.float32(255 / 63), (v & 31) * np.float32(255 / 31)]


#: a step (0 = second colour .. 3 = first one) to its DXT code, two bits
_STEP = np.array([1, 3, 2, 0], np.uint32)


def _colours(px):
    """[r, g, b], each (16, n) float32 -> two (n,) uint32: the colour halves of the blocks."""
    low, high = [c.min(0) for c in px], [c.max(0) for c in px]
    middle = [(a + b) / 2 for a, b in zip(low, high)]
    # the colours lie along one diagonal of their box: the one they follow, from the widest channel
    lead = np.array([b - a for a, b in zip(low, high)]).argmax(0)
    n = np.arange(lead.size)
    off = [c - m for c, m in zip(px, middle)]
    along = np.stack(off)[lead, :, n].T
    ends = []
    for c, a, b in zip(off, low, high):
        flip = np.einsum("ij,ij->j", c, along) < 0
        trim = (b - a) / 32
        ends.append((np.where(flip, a + trim, b - trim), np.where(flip, b - trim, a + trim)))
    first, second = _pack565(*[e[0] for e in ends]), _pack565(*[e[1] for e in ends])
    first, second = np.maximum(first, second), np.minimum(first, second)
    two = _unpack565(second)
    way = [a - b for a, b in zip(_unpack565(first), two)]
    size = np.maximum(way[0] * way[0] + way[1] * way[1] + way[2] * way[2], 1e-3) / 3
    step = sum((c - t) * (w / size) for c, t, w in zip(px, two, way))
    code = _STEP[np.clip(step + 0.5, 0, 3).astype(np.intp)]
    bits = np.zeros(lead.size, np.uint32)
    for k in range(16):
        bits |= code[k] << np.uint32(2 * k)
    bits[first == second] = 0
    return first | second << 16, bits


_ALPHA = np.array([1, 7, 6, 5, 4, 3, 2, 0], np.uint64)


def _alphas(a):
    """(16, n) float32 0..255 -> (n,) uint64: the alpha halves."""
    high, low = np.rint(a.max(0)), np.rint(a.min(0))
    code = _ALPHA[np.clip((a - low) * (7 / np.maximum(high - low, 1)) + 0.5, 0, 7).astype(np.intp)]
    bits = np.zeros(high.size, np.uint64)
    for k in range(16):
        bits |= code[k] << np.uint64(16 + 3 * k)
    bits[high == low] = 0
    return bits | high.astype(np.uint64) | low.astype(np.uint64) << np.uint64(8)


def _spread(mean, seen, rows, across):
    """The colour of the blocks nobody is in: their neighbours', for the
    smoothing at people's edges."""
    grid = [c.reshape(rows, across) for c in mean]
    have = seen.reshape(rows, across).astype(np.float32)
    total, count = [np.zeros_like(have) for _ in grid], np.zeros_like(have)
    for axis, way in ((0, 1), (0, -1), (1, 1), (1, -1)):
        for c, t in zip(grid, total):
            t += np.roll(c * have, way, axis)
        count += np.roll(have, way, axis)
    return [np.where(have > 0, c, t / np.maximum(count, 1)).ravel() for c, t in zip(grid, total)]


def dxt5(sheet):
    """(h, w, 4) float32 0..255, premultiplied -> DXT5 bytes. The game shows a
    texel or doesn't (from alpha 16 up): the alpha is made steeper so that
    the edge falls where half of the texel is covered."""
    h, w = sheet.shape[:2]
    *rgb, alpha = [_planes(sheet[..., k]) for k in range(4)]
    some = alpha.max(0) > 40
    weight = 255 / np.maximum(alpha.sum(0), 1e-3)
    mean = [np.minimum(c.sum(0) * weight, 255) for c in rgb]
    out = np.zeros((alpha.shape[1], 4), np.uint32)
    fill = _pack565(*_spread(mean, some, h // 4, w // 4))
    out[:, 2] = fill | fill << 16
    busy = np.flatnonzero(some)
    for start in range(0, len(busy), CHUNK):
        at = busy[start:start + CHUNK]
        a = alpha[:, at]
        seen, lift = a > 40, 255 / np.maximum(a, 1)
        px = [np.where(seen, np.minimum(c[:, at] * lift, 255), m[at]) for c, m in zip(rgb, mean)]
        sharp = _alphas(np.clip((a - 112) * (255 / 143), 0, 255))
        out[at, 0], out[at, 1] = sharp & np.uint64(0xFFFFFFFF), sharp >> np.uint64(32)
        out[at, 2], out[at, 3] = _colours(px)
    return out.astype("<u4").tobytes()


def _whole(image):
    image = np.asarray(image, np.float32)
    planes = [_planes(image[..., k]) for k in range(image.shape[2])]
    parts = [_colours([p[:, s:s + CHUNK] for p in planes[:3]]) for s in range(0, planes[0].shape[1], CHUNK)]
    return planes, np.concatenate([np.stack(p, 1) for p in parts])


def dxt1(image):
    """(h, w, 3+) 0..255 -> DXT1 bytes, no transparency."""
    return _whole(image)[1].astype("<u4").tobytes()


def dxt5_whole(image):
    """(h, w, 4) 0..255, a plain picture -> DXT5 bytes."""
    planes, colours = _whole(image)
    a = _alphas(planes[3])
    out = np.concatenate([np.stack([a & np.uint64(0xFFFFFFFF), a >> np.uint64(32)], 1).astype(np.uint32), colours], 1)
    return out.astype("<u4").tobytes()
