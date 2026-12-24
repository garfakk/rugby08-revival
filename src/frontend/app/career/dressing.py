"""
career/dressing.py — the club's sponsors on show in the game.

For a career club's home match, generated per match into the career's
folder (never the data pack):

  ad boards     one ad per sponsor (the boards sponsor first), handed to the
                match as an ads set (app/dressing: cfg.adboards)
  pitch logo    the pitch-logo sponsor painted on the centre and 22 m logos
                (match_data "pitch_logos")
  post pads     the pads sponsor written along the stadium's own pads

A sponsor's look (colours, letters) comes from its name: the same brand
always looks the same. A club with no sponsor keeps the stadium's dressing.
"""
import hashlib
import os
import shutil

from PIL import Image, ImageDraw, ImageFont

FONTS = ("Anton-Regular.ttf", "BebasNeue-Regular.ttf", "RussoOne-Regular.ttf", "Oswald-Variable.ttf",
         "BarlowCondensed-ExtraBold.ttf", "AlfaSlabOne-Regular.ttf")
BRAND_COLOURS = [((14, 40, 92), (255, 255, 255)), ((200, 16, 46), (255, 255, 255)), ((255, 204, 0), (20, 20, 20)),
                 ((0, 122, 61), (255, 255, 255)), ((20, 20, 20), (255, 196, 0)), ((255, 255, 255), (10, 60, 140)),
                 ((0, 156, 222), (255, 255, 255)), ((255, 102, 0), (255, 255, 255)), ((90, 30, 120), (255, 255, 255)),
                 ((240, 240, 240), (190, 20, 30)), ((0, 70, 60), (230, 200, 120)), ((30, 30, 30), (255, 255, 255))]
AD_SIZE = (768, 256)                 # one ad band of a board sheet is about 3:1
PITCH_SIZES = {1: (256, 256), 2: (128, 128)}


def brand(name):
    """(background, text colour, font file) of a sponsor, from its name."""
    h = int(hashlib.md5(name.encode("utf-8")).hexdigest(), 16)
    bg, fg = BRAND_COLOURS[h % len(BRAND_COLOURS)]
    return bg, fg, FONTS[(h // 97) % len(FONTS)]


def _font(file, px):
    from shared.app_paths import assets_directory
    try:
        return ImageFont.truetype(os.path.join(assets_directory(), "fonts", file), px)
    except OSError:
        return ImageFont.load_default()


def _fit_text(draw, text, file, box_w, box_h):
    px = box_h
    while px > 8:
        f = _font(file, px)
        l, t, r, b = draw.textbbox((0, 0), text, font=f)
        if r - l <= box_w and b - t <= box_h:
            return f, (l, t, r, b)
        px = int(px * 0.9)
    f = _font(file, 8)
    return f, draw.textbbox((0, 0), text, font=f)


def word_mark(name, size, transparent=False, upper=True):
    """The sponsor's name on its colours, centred, as large as fits."""
    bg, fg, file = brand(name)
    img = Image.new("RGBA", size, (0, 0, 0, 0) if transparent else bg + (255,))
    draw = ImageDraw.Draw(img)
    text = name.upper() if upper else name
    w, h = size
    f, (l, t, r, b) = _fit_text(draw, text, file, int(w * 0.9), int(h * 0.62))
    draw.text(((w - (r - l)) / 2 - l, (h - (b - t)) / 2 - t), text, font=f, fill=fg + (255,))
    return img


def pitch_mark(name, size):
    """A painted-on-grass logo: the name in the brand's text colour inside a
    ring, on a transparent ground."""
    bg, fg, file = brand(name)
    w, h = size
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    pad = max(2, w // 24)
    draw.ellipse((pad, pad, w - pad, h - pad), fill=bg + (200,), outline=fg + (230,), width=max(2, w // 40))
    text = name.split()[0].upper()
    f, (l, t, r, b) = _fit_text(draw, text, file, int(w * 0.7), int(h * 0.3))
    draw.text(((w - (r - l)) / 2 - l, (h - (b - t)) / 2 - t), text, font=f, fill=fg + (255,))
    return img


def _ordered(sponsors):
    """Sponsors in board order: the boards deal first, then the bigger deals."""
    return sorted(sponsors, key=lambda s: (s.get("slot") != "boards", -float(s.get("fixed") or 0)))


def match_folder(career):
    from .model import Career
    return os.path.join(Career.directory(career.id), "match_dressing")


def home_club(career, fixture):
    club = career.clubs.get(fixture.home) or {}
    return club if club.get("kind") == "club" else None


def on_show(career, fixture):
    """{surface: sponsor name} a home match shows (for the screens)."""
    club = home_club(career, fixture)
    if not club:
        return {}
    sponsors = club.get("sponsors") or []
    out = {}
    if sponsors:
        out["ad boards"] = ", ".join(s["name"] for s in _ordered(sponsors))
    for slot, label in (("pitch_logo", "pitch logo"), ("pads", "post pads")):
        s = next((x for x in sponsors if x.get("slot") == slot), None)
        if s:
            out[label] = s["name"]
    return out


def prepare(career, fixture, cfg):
    """Generate this match's sponsor dressing and set it on `cfg`. Returns
    the match_data overrides ({"pitch_logos": pattern} or {})."""
    club = home_club(career, fixture)
    sponsors = (club or {}).get("sponsors") or []
    if not sponsors:
        return {}
    folder = match_folder(career)
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(os.path.join(folder, "ads"))
    # ad boards: every sponsor, at least three ads so the rows differ
    names = [s["name"] for s in _ordered(sponsors)]
    while len(names) < 3:
        names += names
    for i, name in enumerate(names[:9]):
        word_mark(name, AD_SIZE).save(os.path.join(folder, "ads", f"ad_{i:02d}.png"))
    cfg.adboards = os.path.join(folder, "ads")
    overrides = {}
    logo = next((s for s in sponsors if s.get("slot") == "pitch_logo"), None)
    if logo:
        for n, size in PITCH_SIZES.items():
            pitch_mark(logo["name"], size).save(os.path.join(folder, f"pitch_logo_{n}.png"))
        overrides["pitch_logos"] = os.path.join(folder, "pitch_logo_%.png")
    pads = next((s for s in sponsors if s.get("slot") == "pads"), None)
    if pads:
        path = _pads(cfg, pads["name"], folder)
        if path:
            cfg.pads = path
    return overrides


def _pads(cfg, name, folder):
    """The stadium's pads with the sponsor's name along the two pad textures."""
    from app import dressing as D
    from backend import stadium_dressing as SD
    try:
        images = SD.load(D.resolve(cfg, "pads"), "pads")
    except (OSError, ValueError):
        images = {}
    if not images.get("pada") and not images.get("padb"):
        return None
    for tag in ("pada", "padb"):
        im = images.get(tag)
        if im is None:
            continue
        im = im.convert("RGBA")
        w, h = im.size
        # the pad wraps the post: the name runs up it, the picture's long side
        long_, short = (h, w) if h >= w else (w, h)
        mark = word_mark(name, (long_, short))
        if h >= w:
            mark = mark.transpose(Image.ROTATE_90)
        images[tag] = mark.resize(im.size)
    out = os.path.join(folder, "pads.png")
    SD.compose_pads(images).save(out)
    return out
