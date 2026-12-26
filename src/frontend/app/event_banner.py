"""
event_banner.py — the dressing of a special match.

Some grounds carry a banner laid on the halfway spot before kick-off and hung
from the roof beside the teams' flags. The game's own says "Rugby World Cup
2007": a match that puts the flags out (match_data_builder._stadium_flags)
gets one made here, cut like the clubs' upright flags: the competition's logo
over a band and a base with the occasion and the season. The
grounds of the World Cup 2023 also have its strip around the stands and its
cloths: any other competition gets its own there too.
"""
import hashlib
import os

import numpy as np
from PIL import Image, ImageDraw

SIZE = (256, 512)
BAND_Y, BASE_Y = 333, 356               # as on the teams' upright flags
WHITE = (250, 250, 250)
INK = (28, 30, 38)
GOLD = (196, 160, 72)                   # a final's band
# the light on the cloth, left to right: the folds of the teams' upright flags
FOLDS = [241, 244, 246, 245, 241, 236, 231, 226, 223, 222, 224, 229, 233, 239, 243, 246, 246, 243,
         239, 233, 228, 224, 222, 223, 226, 231, 237, 241, 245, 246, 244, 241, 236]


def folds(im):
    """`im` (RGB) lit like hung cloth."""
    x = np.linspace(0, len(FOLDS) - 1, im.width)
    light = np.interp(x, np.arange(len(FOLDS)), FOLDS) / 250
    out = np.asarray(im.convert("RGB"), np.float32) * light[None, :, None]
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGB")


def _luma(c):
    return 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]


def _box_colour(logo):
    """The colour of the box a logo is printed on; None for a cut-out one or
    a box of several colours."""
    a = np.asarray(logo).astype(int)
    h, w = a.shape[:2]
    m = max(2, min(w, h) // 25)             # past a rounded corner's soft rim
    at = [a[m, w // 2], a[h - 1 - m, w // 2], a[h // 2, m], a[h // 2, w - 1 - m],
          a[m, w // 4], a[m, 3 * w // 4], a[h - 1 - m, w // 4], a[h - 1 - m, 3 * w // 4]]
    mid = np.median(at, axis=0)
    near = [p[3] > 240 and np.abs(p[:3] - mid[:3]).max() < 26 for p in at]
    return tuple(int(v) for v in mid[:3]) if sum(near) >= 7 else None


def _main_colour(logo):
    """The logo's most present strong colour, for the base."""
    im = logo.copy()
    im.thumbnail((96, 96))
    a = np.asarray(im).reshape(-1, 4).astype(int)
    a = a[a[:, 3] > 200][:, :3]
    strong = a[(a.max(axis=1) - a.min(axis=1) > 60) & (a.max(axis=1) > 50)]
    if len(strong) < 30:
        return INK
    keys, counts = np.unique(strong // 32, axis=0, return_counts=True)
    pick = keys[counts.argmax()]
    return tuple(int(v) for v in strong[(strong // 32 == pick).all(axis=1)].mean(axis=0))


def _colours(logo):
    """(cloth, base, ink on the base) of a trimmed logo; None = no logo."""
    cloth, base = WHITE, INK
    box = logo and _box_colour(logo)
    if box:
        cloth, base = box, (WHITE if _luma(box) < 140 else INK)
    elif logo:
        base = _main_colour(logo)
    return cloth, base, WHITE if _luma(base) < 150 else INK


def _trimmed(logo):
    logo = logo.convert("RGBA")
    return logo.crop(logo.getchannel("A").getbbox() or (0, 0, *logo.size))


def _paste(im, logo, box):
    """`logo` centred in `box` (x, y, w, h), as large as it goes."""
    x, y, w, h = box
    k = min(w / logo.width, h / logo.height)
    logo = logo.resize((max(1, round(logo.width * k)), max(1, round(logo.height * k))), Image.LANCZOS)
    im.paste(logo, (x + (w - logo.width) // 2, y + (h - logo.height) // 2), logo)


def draw(logo=None, title="", year="", crests=()):
    """The banner (RGBA, SIZE): the competition's logo, else the two teams'
    `crests`, over a base with the title and the year."""
    from app.career.dressing import _fit_text
    w, h = SIZE
    logo = logo and _trimmed(logo)
    cloth, base, ink = _colours(logo)
    im = Image.new("RGB", SIZE, cloth)
    d = ImageDraw.Draw(im)
    d.rectangle([0, BAND_Y, w, BASE_Y], fill=GOLD if title else ink if ink != cloth else INK)
    d.rectangle([0, BASE_Y, w, h], fill=base)
    if logo is not None:
        _paste(im, logo, (20, 28, w - 40, BAND_Y - 56))
    elif crests:
        each = (BAND_Y - 30) // len(crests)
        for i, crest in enumerate(crests):
            _paste(im, _trimmed(crest), (40, 22 + i * each, w - 80, each - 14))
    lines = [(t, b) for t, b in ((title.upper(), 66), (str(year), 44)) if t]
    y = BASE_Y + (h - BASE_Y - sum(b for _, b in lines) - 14 * (len(lines) - 1)) // 2
    for text, box in lines:
        font, (l, t, r, b) = _fit_text(d, text, "Anton-Regular.ttf", w - 40, box)
        d.text(((w - r + l) // 2 - l, y + (box - b + t) // 2 - t), text, font=font, fill=ink)
        y += box + 14
    return folds(im).convert("RGBA")


def world_cup_edition(ds, season):
    """The World Cup played nearest to a season ("2008" -> "2007"); ""
    without any."""
    years = sorted(int(y) for y in ds.tournaments.get("world_cup", {}) if str(y).isdigit())
    try:
        return str(min(years, key=lambda y: abs(y + 0.4 - int(season))))
    except (ValueError, TypeError):
        return ""


def _choice(ds, cfg):
    """The competition whose banner a match gets (a branding choice key)."""
    choice = getattr(cfg, "tournament_logo_choice", "") or ""
    if not choice and cfg.match_type == "world_cup" and not cfg.shared_tournament and not cfg.occasion:
        year = world_cup_edition(ds, cfg.home.season)
        choice = f"world_cup:{year}" if year else ""
    return choice


def _open(path):
    try:
        with Image.open(path) as im:
            return im.convert("RGBA")
    except OSError:
        return None


def _saved(im):
    from shared.config import config
    folder = os.path.join(config.temp_directory, "event_banner")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, hashlib.md5(im.tobytes()).hexdigest()[:12] + ".png")
    im.save(path)
    return path


def draw_ribbon(logo=None, name="", title=""):
    """The strip around the stands (RGB, 1024x256), four rows of 64 that
    repeat sideways: name and logo in turn on slanted panels, then a plain one."""
    from app.career.dressing import _fit_text
    cloth, base, ink = _colours(logo)
    w, row = 1024, 64
    im = Image.new("RGB", (w, 4 * row), base)
    d = ImageDraw.Draw(im)
    words = [name.upper(), title.upper() or name.upper()]
    cloth_ink = WHITE if _luma(cloth) < 150 else INK
    for r in range(3):
        y, shift = r * row, r * 128
        for i in range(4):
            x = i * 256 + shift
            for at in (x, x - w):                            # over the join
                if i % 2:                                    # the logo's panel
                    d.polygon([(at + 14, y), (at + 256, y), (at + 242, y + row - 1), (at, y + row - 1)], fill=cloth)
                    if logo is not None:
                        _paste(im, logo, (at + 28, y + 6, 200, row - 12))
                        continue
                text = words[(i // 2 + r) % 2] if not i % 2 else name.upper()
                if text:
                    font, (l, t, rr, b) = _fit_text(d, text, "Anton-Regular.ttf", 214, 38)
                    d.text((at + 128 - (rr - l) // 2 - l, y + (row - b + t) // 2 - t), text, font=font,
                           fill=cloth_ink if i % 2 else ink)
    for x in range(0, w, 64):                                # the plain row
        d.polygon([(x + 14, 3 * row), (x + 30, 3 * row), (x + 16, 4 * row - 1), (x, 4 * row - 1)], fill=cloth)
    return im


def draw_cloth(logo=None, crests=()):
    """The square hung on the stands (RGB, 256x256)."""
    cloth, _base, _ink = _colours(logo)
    im = Image.new("RGB", (256, 256), cloth)
    if logo is not None:
        _paste(im, logo, (28, 28, 200, 200))
    else:
        for i, crest in enumerate(crests):
            _paste(im, _trimmed(crest), (14 + i * 118, 50, 110, 156))
    return folds(im)


def for_match(ds, cfg):
    """{"image", "ribbon", "cloth"}: the files of the match's banner, of the
    strip around the stands and of the cloths hung on them. The World Cup
    2023's own grounds keep theirs for a match of that one."""
    from shared.config import config
    from app import competition_branding
    from app.match_data_builder import _team_asset_path, _tournament_asset_path
    shared, choice, name = cfg.shared_tournament, _choice(ds, cfg), ""
    if shared:
        rel = _tournament_asset_path(ds, shared.get("tournament_id"), shared.get("logo", ""))
        name = shared.get("name") or ""
    else:
        tid, info = competition_branding.resolve(ds, choice)
        rel = _tournament_asset_path(ds, tid, (info or {}).get("logo", ""))
        name = (info or {}).get("name") or ""
        name = "" if name == "Default" else name             # the plain Rugby 08 dressing
    logo = _open(os.path.join(config.mod_data_directory, rel)) if rel else None
    if logo is not None:
        logo = _trimmed(logo)
    crests = []
    for slot in (cfg.home, cfg.away) if logo is None else ():
        rel = _team_asset_path(ds, slot.team_id, (slot.info(ds).get("logos") or {}).get("main", ""))
        crest = _open(os.path.join(config.mod_data_directory, rel)) if rel else None
        if crest is not None:
            crests.append(crest)
    title, _, year = cfg.occasion.partition(" ")        # "Final 2027"
    out = {"image": _saved(draw(logo, title, year, crests)), "ribbon": None, "cloth": None}
    if shared or choice != "world_cup:2023":
        name = name or " - ".join(slot.info(ds).get("name", "") for slot in (cfg.home, cfg.away))
        out["ribbon"] = _saved(draw_ribbon(logo, name, cfg.occasion))
        out["cloth"] = _saved(draw_cloth(logo, crests))
    return out
