"""
sleeve_patch.py — a competition's patch on a shirt's right sleeve.

A kit picture holds both sleeves side by side: the right arm's from the cuff
(left) to the shoulder, then the left arm's from the shoulder to the cuff. The
patch goes on the outside of the right one; a logo already there is painted
out first, the sleeve's own bands (they run around the arm) are kept.
"""
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

RIGHT_ARM = (0.192, 0.328)                  # cuff to shoulder, share of the width
CENTRE = (0.268, 0.146)                     # the outside of the arm, share of the picture
SIZE = 0.056                                # share of the picture
HEIGHT = 0.25                               # the sleeves' part of the picture
CHANGED = 90                                # a colour this far from the band's is a logo's


def badge(logo, size=256):
    """A sewn patch cut round a competition's logo: a solid logo with its
    corners rounded, any other on a cloth following its outline."""
    logo = logo.convert("RGBA")
    logo = logo.crop(logo.getchannel("A").getbbox() or (0, 0, *logo.size))
    k = (size * 0.88) / max(logo.size)
    logo = logo.resize((max(1, round(logo.width * k)), max(1, round(logo.height * k))), Image.LANCZOS)
    at = ((size - logo.width) // 2, (size - logo.height) // 2)
    art = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    art.paste(logo, at)
    alpha = art.getchannel("A")
    solid = np.asarray(logo.getchannel("A"))
    edge = max(2, size // 64)
    if (np.concatenate([solid[0], solid[-1], solid[:, 0], solid[:, -1]]) > 200).mean() > 0.9:
        shape = Image.new("L", (size, size), 0)
        ImageDraw.Draw(shape).rounded_rectangle([*at, at[0] + logo.width - 1, at[1] + logo.height - 1],
                                                min(logo.size) // 9, fill=255)
        rgb = np.asarray(logo)[..., :3]
        cloth = tuple(int(v) for v in np.median(np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]]), axis=0))
    else:
        reach = size // 12                             # wide, then back: the letters' gaps close
        shape = _spread(_spread(alpha, reach), -(reach - size // 22)).filter(ImageFilter.GaussianBlur(size / 90))
        shape = shape.point(lambda v: max(0, min(255, (v - 100) * 5)))
        cloth = (250, 250, 250)
    # the thread round it, a little darker or lighter than the cloth
    rim = tuple(max(0, v - 48) if sum(cloth) > 380 else min(255, v + 70) for v in cloth)
    out = Image.new("RGBA", (size, size), rim + (0,))
    out.paste(Image.new("RGBA", (size, size), rim + (255,)), (0, 0), shape)
    inner = _spread(shape, -edge)
    out.paste(Image.new("RGBA", (size, size), cloth + (255,)), (0, 0), inner)
    out.alpha_composite(Image.composite(art, Image.new("RGBA", art.size, (0, 0, 0, 0)), inner))
    # the weave
    y, x = np.mgrid[0:size, 0:size]
    px = np.array(out).astype(np.float32)
    px[..., :3] *= (1 + 0.035 * np.sign(np.sin((x + y) * np.pi / 3)))[..., None]
    px[..., 3] = np.asarray(shape)
    return Image.fromarray(px.clip(0, 255).astype(np.uint8), "RGBA")


def _spread(mask, by):
    """An "L" mask grown (`by` > 0) or shrunk, in pixels, evenly all round."""
    d = abs(by)
    out = mask
    while d > 0:
        step = min(d, 4)
        # a disc: a square and a cross in turn
        out = out.filter((ImageFilter.MaxFilter if by > 0 else ImageFilter.MinFilter)(3))
        for _ in range(step - 1):
            a = np.asarray(out)
            pads = np.pad(a, 1)
            near = np.stack([pads[1:-1, 1:-1], pads[:-2, 1:-1], pads[2:, 1:-1], pads[1:-1, :-2], pads[1:-1, 2:]])
            out = Image.fromarray(near.max(0) if by > 0 else near.min(0))
        d -= step
    return out


def _erase(px, box):
    """Paint out the logo the patch covers in part: `px` (H, W, 3) in place."""
    h, w = px.shape[:2]
    l, r = round(RIGHT_ARM[0] * w), round(RIGHT_ARM[1] * w)
    arm = px[:round(HEIGHT * h), l:r].astype(np.int32)
    band = np.median(arm, axis=0)                          # each ring around the arm: its colour
    odd = np.abs(arm - band).sum(axis=2) > CHANGED
    left, top, right, bottom = box
    left, right = max(0, left - l), min(r - l, right - l)
    seen = odd[top:bottom, left:right]
    if not seen.any():
        return
    grow = max(2, w // 170)                                # letters and strokes of one logo
    for _ in range(40):
        rows = odd[max(0, top - grow):bottom + grow, left:right].any(axis=1).nonzero()[0]
        cols = odd[top:bottom, max(0, left - grow):right + grow].any(axis=0).nonzero()[0]
        t0, l0 = max(0, top - grow), max(0, left - grow)
        new = (min(left, l0 + cols[0]), min(top, t0 + rows[0]), max(right, l0 + cols[-1] + 1), max(bottom, t0 + rows[-1] + 1))
        if new == (left, top, right, bottom):
            break
        left, top, right, bottom = new
    if bottom - top > 0.8 * arm.shape[0]:                  # not a logo: the sleeve's design
        return
    spot = np.zeros(odd.shape, bool)
    spot[top:bottom, left:right] = odd[top:bottom, left:right]
    for _ in range(max(2, w // 500)):                      # and its soft edges
        spot[1:] |= spot[:-1].copy()
        spot[:-1] |= spot[1:].copy()
        spot[:, 1:] |= spot[:, :-1].copy()
        spot[:, :-1] |= spot[:, 1:].copy()
    arm[spot] = np.broadcast_to(band, arm.shape)[spot].astype(np.int32)
    px[:round(HEIGHT * h), l:r] = arm.astype(np.uint8)


def apply(kit, patch):
    """The kit picture (PIL) with `patch` (PIL) on the right sleeve."""
    mode = kit.mode if kit.mode in ("RGB", "RGBA") else "RGBA"
    base = kit.convert("RGBA")
    w, h = base.size
    side = round(SIZE * w)
    patch = patch.convert("RGBA")
    patch = patch.crop(patch.getchannel("A").getbbox() or (0, 0, *patch.size))
    patch.thumbnail((side, side), Image.LANCZOS)
    patch = patch.transpose(Image.ROTATE_270)              # its top towards the shoulder
    x, y = round(CENTRE[0] * w - patch.width / 2), round(CENTRE[1] * h - patch.height / 2)
    px = np.array(base)
    rgb = px[..., :3].copy()
    _erase(rgb, (x, y, x + patch.width, y + patch.height))
    px[..., :3] = rgb
    out = Image.fromarray(px, "RGBA")
    out.alpha_composite(patch, (x, y))
    return out.convert(mode)
