"""
shared/shirt23.py — the "23" of a kit whose back numbers stop at 22
====================================================================
A back is the same shirt but for the number, so the kit's own images hold all
a 23 needs: the shirt without a number (what the 22 backs agree on), a "2"
and a "3" (cut from 22 and 13, or shirts 2 and 3 whole) and where the kit
puts two digits (12, 13 and 22). Same font, size, spacing and fabric. Each
way of lifting the digits is judged by redoing the 12, 13 and 22 the kit
really has; the best one makes the 23.

compose(frames) returns the image; tools/make_shirt23.py adds it to the data
pack's sheets, kit_files builds it on the fly for a kit that still has 22.
"""
import warnings

import numpy as np
from PIL import Image

INK = 60            # how far from the shirt (0-255) a pixel is surely a digit


def _dilate(mask, r):
    out = mask.copy()
    for _ in range(r):
        grown = out.copy()
        grown[1:] |= out[:-1]
        grown[:-1] |= out[1:]
        grown[:, 1:] |= out[:, :-1]
        grown[:, :-1] |= out[:, 1:]
        out = grown
    return out


def _blank_shirt(stack, unit, inks=None):
    """The shirt with no number, from the backs `stack` (n, h, w, 3)."""
    n, h, w = stack.shape[:3]
    first = np.median(stack, axis=0)
    # Where few backs cover a pixel the median already is the shirt; where the
    # digits win the vote, the backs that don't agree with them decide.
    off = np.abs(stack - first).max(axis=3)
    touched = _dilate((off > 12).any(axis=0), 2)
    blank = first.copy()
    if not touched.any():
        return blank, touched
    inks, outlined = (inks, False) if inks else _inks(stack, first, off, touched, unit)
    ys, xs = np.nonzero(touched)
    px = stack[:, ys, xs]                                   # (n, k, 3)
    near = np.min([np.abs(px - ink).max(axis=2) for ink in inks], axis=0) < INK
    grid = np.zeros((n, h, w), bool)
    grid[:, ys, xs] = near
    # in the digits' colour on every back: the shirt itself (a stripe, a
    # panel, seen past the number too), or a spot under every number
    always = np.zeros((h, w), bool)
    always[ys, xs] = near.all(axis=0)
    beyond = ~touched & (np.min([np.abs(first - ink).max(axis=2) for ink in inks], axis=0) < INK)
    always = _reach(beyond, always | beyond)[ys, xs]
    if outlined:                # the inside of the digits is the shirt's own colour
        grid = np.stack([g | _inside(g) for g in grid])
    grid = np.stack([_dilate(g, 2 * unit) for g in grid])
    covered = grid[:, ys, xs] & ~always
    values = np.where(covered[..., None], np.nan, px)
    some = ~covered.all(axis=0)
    picked = first[ys, xs]
    with np.errstate(all="ignore"):
        picked[some] = np.nanmedian(values[:, some], axis=0)
    blank[ys, xs] = picked
    holes = np.zeros((h, w), bool)
    holes[ys[~some], xs[~some]] = True
    return _fill(blank, holes), touched


def _blank_by_rows(stack, area, unit):
    """The shirt with no number when its colours are the shirt's too: each row
    across the number is guessed from the cloth on both sides (stripes, plain
    shirts), then taken from the backs that show about that."""
    ys, xs = np.nonzero(area)
    x0, x1 = max(1, xs.min() - unit), min(area.shape[1] - 1, xs.max() + unit)
    first = np.median(stack, axis=0)
    guess = first.copy()
    side = 4 * unit
    left = np.median(first[:, max(0, x0 - side):x0], axis=1)[:, None]
    right = np.median(first[:, x1:x1 + side], axis=1)[:, None]
    t = np.linspace(0.0, 1.0, x1 - x0)[None, :, None]
    guess[:, x0:x1] = left * (1.0 - t) + right * t
    near = np.abs(stack - guess).max(axis=3) < 30
    # not the smoothed edge of a digit that happens to pass by the cloth's colour
    near = np.stack([_erode(n, 1) for n in near])
    some = near.any(axis=0)
    values = np.where(near[..., None], stack, np.nan)
    with np.errstate(all="ignore"):
        guess[some] = np.nanmedian(values[:, some], axis=0)
    return np.where(area[..., None], guess, first)


def _without_leftovers(blank, stack, area, unit):
    """`blank` cleaned of the digits' bits left where nearly every number has
    ink: spots in the numbers' colour that the cloth on both sides hasn't."""
    ink = np.abs(stack - blank).max(axis=3) > INK
    if ink.sum() < 100:
        return blank
    colour = np.median(stack[ink], axis=0)
    cloth = _blank_by_rows(stack, area, unit)
    left = area & (np.abs(blank - colour).max(axis=2) < 45) & (np.abs(cloth - colour).max(axis=2) > INK)
    left = _dilate(_erode(left, unit), 3 * unit) & area
    if not left.any() or left.sum() > 0.12 * area.sum():        # a pattern, not a bit of digit
        return blank
    return np.where(left[..., None], cloth, blank)


def _inks(stack, first, off, touched, unit):
    """(the number's colours, True when it also has the shirt's own): the "2"
    shirts 20 to 22 share, where the other backs show the bare shirt (all of
    them if possible: a "1" would outvote it)."""
    twos, bare = (off[19:22] > INK).all(axis=0), (off[:19] < 12).sum(axis=0)
    for votes, thin in ((18, 1), (16, 1), (14, 1), (18, 0), (15, 0), (12, 0)):
        shared = twos & (bare >= votes)
        shared = _erode(shared, 1) if thin else shared
        if shared.sum() >= 20 * unit * unit:
            break
    else:
        raise ValueError("no two-digit numbers found")
    inks = _main_colours(stack[19:22][:, shared].reshape(-1, 3))
    around = first[_dilate(touched, 8 * unit) & ~_dilate(touched, 2 * unit)]
    if not len(around):
        return inks, False

    def share(ink):
        return (np.abs(around - ink).max(axis=1) < 24).mean()
    if len(inks) == 1:
        # big digits can win the vote, the smaller 22 then showing the shirt
        others = _main_colours(first[shared])
        if share(inks[0]) > 0.3 and max(share(ink) for ink in others) < share(inks[0]) / 4:
            return others, False
        return inks, False
    own = [ink for ink in inks if share(ink) < 0.3]
    return (own, True) if own and len(own) < len(inks) else (inks, False)


def _inside(mask):
    """What `mask` closes in."""
    outside = np.zeros(mask.shape, bool)
    outside[0], outside[-1], outside[:, 0], outside[:, -1] = True, True, True, True
    return ~mask & ~_reach(outside & ~mask, ~mask)


def _number_area(stack, unit, rows=False):
    """The mask of the part of the backs the numbers take: the biggest patch
    that differs on several of them. A logo that moved on some doesn't count.
    `rows`: with the smaller ones above and below it."""
    first = np.median(stack, axis=0)
    off = np.abs(stack.astype(np.int16) - first).max(axis=3) > (INK // 2 if rows else INK)
    seen = off.sum(axis=0)
    spots = seen >= 3
    near = _dilate(spots, 3 * unit)
    patches = []
    left = near.copy()
    while left.any():
        seed = np.zeros(left.shape, bool)
        ys, xs = np.nonzero(left)
        seed[ys[0], xs[0]] = True
        patch = _reach(seed, left)
        left &= ~patch
        n = (patch & spots).sum()
        if n > 20 * unit * unit:
            patches.append((n, patch))
    if not patches:
        raise ValueError("no numbers found")
    patches.sort(key=lambda p: -p[0])
    best = patches[0][1]
    # a stripe in the digits' colour cuts the numbers in several patches; a
    # logo that moved doesn't change with every number as they do
    for _n, patch in patches[1:] if rows else ():
        ys, xs = np.nonzero(best)
        py, px = np.nonzero(patch)
        apart = max(ys.min() - py.max(), py.min() - ys.max())
        middle = xs.min() - 6 * unit < px.min() and px.max() < xs.max() + 6 * unit
        if middle and apart < 20 * unit:
            kinds = len(np.unique(off[:, patch & spots].T, axis=0))
            if kinds >= 5:
                best = best | patch
                room = np.zeros(best.shape, bool)       # and the stripe between
                room[min(ys.min(), py.min()):max(ys.max(), py.max()) + 1, xs.min():xs.max() + 1] = True
                best |= room & (seen == 0) & ~_dilate(~room, 1)
    # and what only one or two backs show next to it (the edge of a wide digit)
    ys, xs = np.nonzero(best)
    room = np.zeros(best.shape, bool)
    room[max(0, ys.min() - 2 * unit):ys.max() + 2 * unit, max(0, xs.min() - 30 * unit):xs.max() + 30 * unit] = True
    best = _reach(best, best | (_dilate(seen > 0, 3 * unit) & room))
    return best | _inside(best)


def _reach(seed, area):
    """The part of `area` connected to `seed`."""
    out = seed & area
    while True:
        grown = _dilate(out, 3) & area
        grown = _dilate(grown, 1) & area
        if (grown == out).all():
            return out
        out = grown


def _erode(mask, r):
    return ~_dilate(~mask, r)


def _main_colours(px, limit=3):
    """The few flat colours most of `px` (k, 3) has."""
    out = []
    left = px
    while len(left) and len(out) < limit:
        keys, counts = np.unique((left // 16).astype(int), axis=0, return_counts=True)
        centre = keys[counts.argmax()] * 16 + 8
        close = np.abs(left - centre).max(axis=1) < 24
        if not close.any() or close.sum() < 0.12 * len(px):
            break
        out.append(np.median(left[close], axis=0))
        left = left[~close]
    return out or [np.median(px, axis=0)]


def _fill(img, holes):
    """`holes` from the pixels around, a ring at a time."""
    img, holes = img.copy(), holes.copy()
    while holes.any():
        known = ~holes
        total, count = np.zeros_like(img), np.zeros(holes.shape)
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            k = np.roll(known, (dy, dx), (0, 1))
            total += np.roll(img, (dy, dx), (0, 1)) * k[..., None]
            count += k
        ring = holes & (count > 0)
        if not ring.any():
            break
        img[ring] = total[ring] / count[ring][:, None]
        holes &= ~ring
    return img


def _seam(solid):
    """A two-digit number's pixels `solid` cut between its digits: the mask
    of what is left of the line that crosses the least ink (it may lean, as
    slanted digits do)."""
    h, w = solid.shape
    ys, xs = np.nonzero(solid)
    if not len(ys):
        raise ValueError("no number found")
    x0, x1 = np.percentile(xs, 1), np.percentile(xs, 99)
    lo, hi = int(x0 + 0.12 * (x1 - x0)), int(x1 - 0.25 * (x1 - x0))
    y0, y1 = ys.min(), ys.max() + 1
    # ink costs most, then hugging a digit, then leaning
    cost = solid * 1.0 + _dilate(solid, 1) * 0.05 + _dilate(solid, 3) * 0.02 + 0.001
    cost = cost[y0:y1, lo:hi]
    total = cost.copy()
    back = np.zeros(cost.shape, int)
    for y in range(1, len(cost)):
        prev = np.pad(total[y - 1], 1, constant_values=1e9)
        ways = np.stack([prev[1:-1], prev[:-2] + 0.004, prev[2:] + 0.004])
        back[y] = np.array([0, -1, 1])[ways.argmin(axis=0)]
        total[y] += ways.min(axis=0)
    ends = np.nonzero(total[-1] <= total[-1].min() + 0.02)[0]
    x = int(ends[len(ends) // 2])
    left = np.zeros((h, w), bool)
    left[y1:, :lo + x] = True
    for y in range(len(cost) - 1, -1, -1):
        left[y0 + y, :lo + x] = True
        x += back[y, x]
    left[:y0, :lo + x] = True
    return left


def _slivers(solid, unit):
    """What is left of the other digit's outline after the cut: thin upright
    pieces apart from the digit."""
    out = np.zeros(solid.shape, bool)
    left, total = solid.copy(), solid.sum()
    while left.any():
        seed = np.zeros(left.shape, bool)
        ys, xs = np.nonzero(left)
        seed[ys[0], xs[0]] = True
        piece = _touching(seed, left)
        left &= ~piece
        ys, xs = np.nonzero(piece)
        if np.ptp(xs) + 1 <= 6 * unit and len(xs) < 0.15 * total:
            out |= piece
    return _dilate(out, 2 * unit) & ~_dilate(solid & ~out, unit)


def _touching(seed, area):
    """As _reach, without its jumps over small gaps."""
    out = seed & area
    while True:
        grown = _dilate(out, 1) & area
        if (grown == out).all():
            return out
        out = grown


class _Glyph:
    """A digit lifted off a back: the one it is alone on, or (`side` 0 left,
    1 right) one digit of a two-digit number."""

    def __init__(self, back, blank, unit, side=None, filled=False):
        self.unit = unit
        diff = np.abs(back - blank).max(axis=2)
        if side is not None:
            left = _seam(diff > INK)
            diff = np.where(left if side == 0 else ~left, diff, 0.0)
            diff = np.where(_slivers(diff > INK, unit), 0.0, diff)
        solid = diff > INK
        self.mask = _dilate(solid, 2 * unit) & (diff > 4)
        if filled:          # on a pattern in its own colours it has holes: lifted with the cloth in them
            self.mask = _erode(_dilate(solid, 3 * unit), 3 * unit) | solid
            self.mask |= _inside(self.mask)
        ys, xs = np.nonzero(self.mask)
        if not len(ys):
            raise ValueError("no digit found")
        self.y0, self.y1 = ys.min(), ys.max() + 1
        self.x0, self.x1 = xs.min(), xs.max() + 1
        box = (slice(self.y0, self.y1), slice(self.x0, self.x1))
        self.mask = self.mask[box]
        self.px, self.under = back[box], blank[box]
        self.alpha = self._coverage(diff[box])
        if filled:
            self.alpha = np.where(_erode(np.pad(self.mask, 1), 1)[1:-1, 1:-1], 1.0, self.alpha)

    def _coverage(self, diff):
        """How much of each pixel the digit hides: 1 inside, less on the
        smoothed edge (against the digit's colour next to it)."""
        delta = self.px - self.under
        solid = _erode(diff > INK, 1)
        if not solid.any():
            solid = diff > INK
        full, seen = np.where(solid[..., None], delta, 0.0), solid.copy()
        for _ in range(8):                      # the inside's colour carried outwards
            total, count = np.zeros_like(full), np.zeros(seen.shape)
            pf, ps = np.pad(full, ((1, 1), (1, 1), (0, 0))), np.pad(seen, 1)
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    s = ps[1 + dy:1 + dy + seen.shape[0], 1 + dx:1 + dx + seen.shape[1]]
                    total += pf[1 + dy:1 + dy + seen.shape[0], 1 + dx:1 + dx + seen.shape[1]] * s[..., None]
                    count += s
            ring = ~seen & (count > 0)
            full[ring] = total[ring] / count[ring][:, None]
            seen |= ring
        a = (delta * full).sum(axis=2) / np.maximum((full * full).sum(axis=2), 1.0)
        a = np.where(solid, 1.0, np.clip(a, 0.0, 1.0))
        return np.where(self.mask, a, 0.0)

    def find(self, back, blank, side):
        """(dy, dx) of this digit in the two-digit `back`: its left digit
        (side 0) or its right one (side 1)."""
        h, w = blank.shape[:2]
        gh, gw = self.mask.shape
        target = np.abs(back - blank).max(axis=2)
        mine = np.abs(self.px - self.under).max(axis=2) * self.mask
        cols = np.nonzero((target > INK).sum(axis=0) > gh // 12)[0]
        if not len(cols):
            raise ValueError("no number found")
        middle = int(cols[0] + cols[-1]) // 2
        lo, hi = ((cols[0] - 10 * self.unit, middle - gw // 3) if side == 0 else
                  (middle - gw * 2 // 3, cols[-1] + 10 * self.unit - gw))
        lo, hi = max(0, lo), min(w - gw, max(lo, hi))
        weight = np.where(self.mask, 1.0, 0.3)       # the other digit may lean into the box
        best = None
        for step in (4, 1):
            if step == 4:
                spots = [(dy, x) for dy in range(-12 * self.unit, 12 * self.unit + 1, 3) for x in range(lo, hi + 1, 3)]
            else:
                _err, y0, x0 = best
                spots = [(dy, x) for dy in range(y0 - 3, y0 + 4) for x in range(max(lo, x0 - 4), min(hi, x0 + 4) + 1)]
            best = None
            for dy, x in spots:
                y = self.y0 + dy
                if y < 0 or y + gh > h:
                    continue
                err = (np.abs(target[y:y + gh:step, x:x + gw:step] - mine[::step, ::step])
                       * weight[::step, ::step]).sum()
                if best is None or err < best[0]:
                    best = (err, dy, x)
            if best is None:
                raise ValueError("no room for the digit")
        self.miss = best[0]
        return best[1], best[2] - self.x0

    def learn(self, back, blank, at):
        """Take from another back holding this digit the pixels the shirt's
        own colour hid on this one (a white number across a white panel)."""
        dy, dx = at
        box = (slice(self.y0 + dy, self.y1 + dy), slice(self.x0 + dx, self.x1 + dx))
        px, under = back[box], blank[box]
        if min(box[0].start, box[1].start) < 0 or px.shape != self.px.shape:
            return
        both = self.mask & (np.abs(px - under).max(axis=2) > INK) & (np.abs(self.px - self.under).max(axis=2) > INK)
        if (np.abs(px - self.px).max(axis=2)[both] > 48).mean() > 0.08 if both.any() else True:
            return              # not quite the same digit
        better = (np.abs(px - under).max(axis=2) > INK) & (np.abs(self.px - self.under).max(axis=2) < INK // 2)
        better &= ~_slivers(better | self.mask, self.unit)      # nor its neighbour's edge
        if better.sum() < 6:
            return
        self.px = np.where(better[..., None], px, self.px)
        self.under = np.where(better[..., None], under, self.under)
        self.mask |= better
        self.alpha = np.where(better, 1.0, self.alpha)

    def draw(self, img, blank, at):
        dy, dx = at
        h, w = blank.shape[:2]
        y0, x0 = self.y0 + dy, self.x0 + dx
        cut = (slice(max(0, -y0), min(self.y1 - self.y0, h - y0)), slice(max(0, -x0), min(self.x1 - self.x0, w - x0)))
        box = (slice(y0 + cut[0].start, y0 + cut[0].stop), slice(x0 + cut[1].start, x0 + cut[1].stop))
        a = self.alpha[cut][..., None]
        # the digit as it was printed, its edge over the fabric of its new place
        fresh = self.px[cut] + (1.0 - a) * (blank[box] - self.under[cut])
        img[box] = np.where(self.mask[cut][..., None], fresh, img[box])

    def spot(self, shape, at):
        """The mask, on a shirt of `shape`, of the digit drawn at `at`."""
        out = np.zeros(shape, bool)
        ys, xs = np.nonzero(self.mask)
        ys, xs = ys + self.y0 + at[0], xs + self.x0 + at[1]
        ok = (ys >= 0) & (ys < shape[0]) & (xs >= 0) & (xs < shape[1])
        out[ys[ok], xs[ok]] = True
        return out

    def size(self):
        """(width, height) of its solid part, in pixels."""
        solid = self.alpha > 0.5
        out = []
        for axis in (0, 1):
            at = np.nonzero(solid.sum(axis=axis) > 0.04 * solid.shape[axis])[0]
            out.append(int(at[-1] - at[0] + 1) if len(at) else 1)
        return tuple(out)

    def scaled(self, wide, high):
        """The same digit resized, from the same top left corner."""
        size = (max(1, round(self.mask.shape[1] * wide)), max(1, round(self.mask.shape[0] * high)))

        def resize(a):
            return np.asarray(Image.fromarray(a.astype(np.float32), "F").resize(size, Image.LANCZOS))
        out = object.__new__(_Glyph)
        out.unit, out.y0, out.x0 = self.unit, self.y0, self.x0
        out.x1, out.y1 = self.x0 + size[0], self.y0 + size[1]
        out.px = np.stack([resize(self.px[..., c]) for c in range(3)], axis=2)
        out.under = np.stack([resize(self.under[..., c]) for c in range(3)], axis=2)
        out.alpha = np.clip(resize(self.alpha), 0.0, 1.0)
        out.mask = resize(self.mask) > 0.4
        return out


class Numbers:
    """The digits and layout of a kit's backs (`frames`: at least 22 images
    of one size, shirt 1 first)."""

    def __init__(self, frames, inks=None, rows=False, solid=False):
        """`inks`: the numbers' colours, when they can't be told from the
        backs (a pattern, a gradient); `rows`: see _blank_by_rows;
        `solid`: the digits lifted with the cloth inside them."""
        self.solid = solid
        if len(frames) < 22:
            raise ValueError("22 backs needed")
        stack = np.stack([np.asarray(f.convert("RGB")) for f in frames[:22]])
        self.last = stack[21]
        # only the part that changes from back to back: the number
        h, w = self.last.shape[:2]
        self.unit = max(1, w // 256)
        area = _number_area(stack, self.unit, rows)
        ys, xs = np.nonzero(area)
        edge = w // 12
        self.box = (slice(max(0, ys.min() - edge), min(h, ys.max() + edge)),
                    slice(max(0, xs.min() - edge), min(w, xs.max() + edge)))
        self.stack = stack[(slice(None),) + self.box].astype(np.float32)
        if rows:
            self.blank = _blank_by_rows(self.stack, area[self.box], self.unit)
        else:
            self.blank, _ = _blank_shirt(self.stack, self.unit,
                                         inks and [np.array(ink, np.float32) for ink in inks])
            self.blank = _without_leftovers(self.blank, self.stack, area[self.box], self.unit)
        # a logo that isn't quite the same on every back is no digit
        self.area = area[self.box]
        self.stack = np.where(self.area[..., None], self.stack, self.blank)
        self.scale = self._resized()
        tries, why = [], None
        for sources in (((13, 0), (22, 0), (13, 1)), ((1, None), (2, None), (3, None)),
                        ((13, 0), (22, 1), (13, 1))):
            try:
                digits = [_Glyph(self.stack[shirt - 1], self.blank, self.unit, side, self.solid) for shirt, side in sources]
                tries.append(self._score(digits) + (digits, [shirt for shirt, _side in sources]))
            except ValueError as e:
                why = e
        if not tries:
            raise why
        # the digits of the two-digit numbers unless the others do clearly better
        self.error, self.at, self.digits, self.sources = min(tries, key=lambda t: t[0] + (0.02 if t is not tries[0] else 0.0))

    def _score(self, digits):
        """(how well `digits` redo 12, 13 and 22, where they go in them): the
        worst share of a number's pixels that come out visibly different;
        0 = the same images."""
        one, two, three = digits
        at, worst = {}, 0.0
        for shirt, a, b in ((22, two, two), (13, one, three), (12, one, two)):
            real = self.stack[shirt - 1]
            at[shirt] = a.find(real, self.blank, 0), b.find(real, self.blank, 1)
            if shirt != 12:
                for glyph, spot in zip((a, b), at[shirt]):
                    glyph.learn(real, self.blank, spot)
        for shirt, a, b in ((22, two, two), (13, one, three), (12, one, two)):
            if shirt == 12 and self.scale:
                continue
            real = self.stack[shirt - 1]
            mine = self.number(a, at[shirt][0], b, at[shirt][1])
            here = _dilate(a.spot(mine.shape[:2], at[shirt][0]) | b.spot(mine.shape[:2], at[shirt][1]), 4 * self.unit)
            size = max(1, ((np.abs(real - self.blank).max(axis=2) > INK) & here).sum())
            worst = max(worst, float(((np.abs(mine - real).max(axis=2) > 48) & here).sum() / size))
        return worst, at

    def _resized(self):
        """(width, height) of the 2 of 22 against the one of 12 when some
        kits draw them in another size (20 to 22 smaller to fit, or 10 to 19
        narrower); None for the same."""
        try:
            two, other = (_Glyph(self.stack[shirt - 1], self.blank, self.unit, side, self.solid)
                          for shirt, side in ((22, 0), (12, 1)))
            by = tuple(a / b if 0.045 < abs(a / b - 1.0) else 1.0 for a, b in zip(two.size(), other.size()))
            if by == (1.0, 1.0) or not all(0.6 < v < 1.7 for v in by):
                return None
            # only when the resized digit really is the one of 12
            same = two.scaled(1.0 / by[0], 1.0 / by[1])
            two.find(self.stack[11], self.blank, 1)
            same.find(self.stack[11], self.blank, 1)
            return by if same.miss < 0.7 * two.miss else None
        except ValueError:
            return None

    def number(self, left, left_at, right, right_at):
        img = self.blank.copy()
        left.draw(img, self.blank, left_at)
        right.draw(img, self.blank, right_at)
        return img

    def make(self):
        """The 23: the back of 22 with its right 2 changed for the 3."""
        _one, two, three = self.digits
        (l22, r22), (l13, r13), (l12, r12) = (self.at[n] for n in (22, 13, 12))
        if self.scale:
            three = three.scaled(*self.scale)
            left = l22
            right = (two.y0 + r22[0] - three.y0, two.x0 + r22[1] - three.x0)
        else:
            # as in 22 and 13, each moved by what the kit moves a digit when
            # its neighbour's width changes
            left = l22[0], l22[1] + l13[1] - l12[1]
            right = r13[0] + r22[0] - r12[0], r13[1] + r22[1] - r12[1]
            if abs(l13[1] - l12[1]) > 6 * self.unit:        # misread: the 3 where the 2 was
                left = l22
                right = two.y0 + r22[0] - three.y0, two.x0 + r22[1] - three.x0
        real = self.last[self.box].astype(np.float32)
        shape = real.shape[:2]
        # everything but the number stays the very pixels of shirt 22
        old = self.area & (np.abs(real - self.blank).max(axis=2) > 8)
        new = two.spot(shape, left) | three.spot(shape, right)
        mine = np.where((old | new)[..., None], self.number(two, left, three, right), real)
        out = self.last.copy()
        out[self.box] = np.clip(np.rint(mine), 0, 255)
        return out


class TwinNumbers(Numbers):
    """The numbers of a kit whose pattern hides their outline, cut out along
    those of `twin`: the Numbers of a kit with the same digits in the same
    places (the home shirt for the away one)."""

    def __init__(self, frames, twin, by_rows=False):
        stack = np.stack([np.asarray(f.convert("RGB")) for f in frames[:22]])
        if stack.shape[1:] != twin.last.shape:
            raise ValueError("not the size of its twin")
        self.last, self.unit, self.scale, self.at = stack[21], twin.unit, twin.scale, twin.at
        u = self.unit
        spots = np.stack([_dilate((np.abs(s - twin.blank).max(axis=2) > 10) & twin.area, 2 * u) for s in twin.stack])
        rows, cols = twin.box
        best = min(self._misfit(stack, spots, rows, cols, y, x) for y, x in _around((0, 0), 6 * u, 2 * u))
        _err, dy, dx = best
        for y, x in _around((dy, dx), u, 1):
            best = min(best, self._misfit(stack, spots, rows, cols, y, x))
        self.shift = dy, dx = best[1:]
        self.box = (slice(rows.start + dy, rows.stop + dy), slice(cols.start + dx, cols.stop + dx))
        self.stack = stack[(slice(None),) + self.box].astype(np.float32)
        self.area = spots.any(axis=0)
        self.blank = _blank_by_rows(self.stack, self.area, u) if by_rows else self._cloth(spots)
        self.digits = [self._cut(glyph, back) for glyph, back in zip(twin.digits, twin.sources)]
        self.error = max(self._redone(22, 1, 1), self._redone(13, 0, 2))

    @staticmethod
    def _misfit(stack, spots, rows, cols, dy, dx):
        """How much the backs differ outside the numbers, with these moved."""
        if min(rows.start + dy, cols.start + dx) < 0:
            return np.inf, dy, dx
        some = stack[::3, rows.start + dy:rows.stop + dy:3, cols.start + dx:cols.stop + dx:3].astype(np.float32)
        free = ~spots[::3, ::3, ::3]
        if some.shape[:3] != free.shape:
            return np.inf, dy, dx
        some = np.where(free[..., None], some, np.nan)
        with np.errstate(all="ignore"), warnings.catch_warnings():
            warnings.simplefilter("ignore")
            off = np.abs(some - np.nanmedian(some, axis=0)).max(axis=3)
        return float(np.nanmean(np.minimum(off, 80))), dy, dx

    def _cloth(self, spots):
        some = np.where(spots[..., None], np.nan, self.stack)
        with np.errstate(all="ignore"), warnings.catch_warnings():
            warnings.simplefilter("ignore")
            out = np.nanmedian(some, axis=0)
        known = ~np.isnan(out[..., 0])
        out[~known] = 0.0
        while not known.all():          # under every number: the cloth next to it
            total, count = np.zeros_like(out), np.zeros(known.shape)
            for axis, step in ((0, 1), (0, -1), (1, 1), (1, -1)):
                near = np.roll(known, step, axis)
                total += np.roll(out, step, axis) * near[..., None]
                count += near
            ring = ~known & (count > 0)
            if not ring.any():
                break
            out[ring] = total[ring] / count[ring][:, None]
            known |= ring
        return out

    def _cut(self, glyph, back):
        out = object.__new__(_Glyph)
        m = 3 * self.unit                       # room for an outline its twin doesn't have
        out.unit = self.unit
        h, w = self.blank.shape[:2]
        out.y0, out.x0 = max(0, glyph.y0 - m), max(0, glyph.x0 - m)
        out.y1, out.x1 = min(h, glyph.y1 + m), min(w, glyph.x1 + m)
        box = (slice(out.y0, out.y1), slice(out.x0, out.x1))
        at = (slice(glyph.y0 - out.y0, glyph.y0 - out.y0 + glyph.mask.shape[0]),
              slice(glyph.x0 - out.x0, glyph.x0 - out.x0 + glyph.mask.shape[1]))
        out.px, out.under = self.stack[back - 1][box], self.blank[box]
        inner = np.zeros(out.px.shape[:2], np.float32)
        inner[at] = glyph.alpha
        near = _dilate(inner > 0.5, 2 * self.unit)
        diff = np.abs(out.px - out.under).max(axis=2)
        out.mask = near & ((inner > 0) | (diff > INK // 2))
        edge = np.clip((diff - INK // 2) / (2.0 * INK), 0.0, 1.0)
        out.alpha = np.where(out.mask, np.maximum(inner, edge), 0.0)
        return out

    def _redone(self, shirt, a, b):
        real, (left, right) = self.stack[shirt - 1], self.at[shirt]
        a, b = self.digits[a], self.digits[b]
        mine = self.number(a, left, b, right)
        here = a.spot(mine.shape[:2], left) | b.spot(mine.shape[:2], right)
        return float(((np.abs(mine - real).max(axis=2) > 48) & self.area).sum() / max(1, here.sum()))


def _around(at, reach, step):
    return [(at[0] + dy, at[1] + dx) for dy in range(-reach, reach + 1, step) for dx in range(-reach, reach + 1, step)]


GOOD = 0.08         # a kit redone this well needs no other try


def _best(frames, inks, rows, solid):
    if inks or solid or rows is not None:
        return Numbers(frames, inks, bool(rows), solid)
    tries, why = [], None
    for by_rows in (False, True):
        try:
            tries.append(Numbers(frames, rows=by_rows))
            if tries[-1].error < GOOD:
                break
        except ValueError as e:
            why = e
    if not tries:
        raise why
    return min(tries, key=lambda n: n.error)


def splice(frames, shirt, box, move):
    """The 23 as shirt 22 with the 3 of `shirt` put, cloth included, over its
    right digit: for numbers in the colour of the shirt's own stripes, which
    no outline tells apart. `box`: (left, top, right, bottom) around the 3
    there, `move`: (right, down) from there to its place on 22."""
    out = frames[21].copy()
    out.paste(frames[shirt - 1].crop(box), (box[0] + move[0], box[1] + move[1]))
    return out


def compose(frames, inks=None, rows=None, solid=False, twin=None):
    """The 23 of the kit whose 22 backs are `frames` (PIL images), same size
    and mode. ValueError when its digits can't be told apart. `twin`: the
    backs of a kit with the same digits, see TwinNumbers."""
    kit = TwinNumbers(frames, _best(twin, None, None, False), bool(rows)) if twin else _best(frames, inks, rows, solid)
    out = Image.fromarray(kit.make(), "RGB")
    last = frames[21]
    if last.mode == "RGBA":
        out = out.convert("RGBA")
        out.putalpha(last.getchannel("A"))
    return out
