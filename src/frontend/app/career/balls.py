"""
career/balls.py — the ball of your home matches.

The game's ball has two sides, a picture each (256 x 128: a long panel, the
corners the tips). The first keeps the competition's mark, or your crest on a
ball of your own; the second carries the ball sponsor.
"""
import os
from math import cos, pi, sin

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

GOLD, BLACK, WHITE, CREAM = (212, 168, 66), (20, 20, 23), (243, 243, 240), (236, 226, 200)
#: a ball: its kind, panel, tips, ribbon and line colours, what unlocks it (as ground.POSTS)
BALLS = {"hivis": {"label": "Hi-vis", "panel": (255, 118, 16), "tips": BLACK, "ribbon": (255, 214, 40), "line": BLACK,
                   "needs": ("popularity", 40)},
         "club": {"label": "Club colours", "panel": WHITE, "needs": ("popularity", 50)},
         "leather": {"label": "Old leather", "leather": (126, 70, 34), "needs": ("popularity", 65)},
         "gold": {"label": "White & gold", "panel": WHITE, "tips": GOLD, "ribbon": BLACK, "line": GOLD, "metal": True,
                  "needs": ("titles", 1)},
         "black_gold": {"label": "Black & gold", "panel": BLACK, "tips": GOLD, "ribbon": BLACK, "line": GOLD,
                        "metal": True, "needs": ("titles", 3)},
         "stars": {"label": "Five stars", "panel": WHITE, "tips": (16, 28, 84), "ribbon": GOLD, "line": (16, 28, 84),
                   "stars": True, "needs": ("titles", 5)}}
W, H, UP = 256, 128, 4                      # drawn larger, then scaled down
MIDDLE = (56, 34, 200, 94)                  # where a mark goes on a panel
TWIST = 0.62                                # how far the pattern turns from tip to tip, panels


def _star(d, x, y, r, fill, turn=0.0):
    d.polygon([(x + (r if i % 2 == 0 else r * 0.42) * sin(turn + i * pi / 5),
                y - (r if i % 2 == 0 else r * 0.42) * cos(turn + i * pi / 5)) for i in range(10)], fill=fill)


def _surface():
    """(u, across): along the ball 0..1, across the panel from its own
    middle -0.5..0.5, for one side drawn large."""
    y, x = np.mgrid[0:H * UP, 0:W * UP].astype(np.float32)
    return (x + 0.5) / (W * UP), (y + 0.5) / (H * UP) - 0.5


def _modern(b, side):
    """A match ball of today: an oval panel turned on the ball, ribbons that
    run round it and meet at the tips. The panels' edges join."""
    u, across = _surface()
    # the pattern leans, more towards the tips: a pinwheel at each end
    v = across + TWIST * (u - 0.5) + 1.1 * (u - 0.5) ** 3
    v = (v + 0.5) % 1.0 - 0.5                      # the next panel's takes over at the edge
    d = np.sqrt((np.abs(u - 0.5) / 0.415) ** 2.3 + (np.abs(v) / 0.455) ** 2.3)
    seam = np.abs(np.abs(v) - 0.5)
    px = np.empty((*u.shape, 3), np.float32)
    tips = np.array(b["tips"], np.float32)
    px[:] = tips
    if b.get("metal"):                             # light running along the gold
        shine = 0.86 + 0.26 * np.cos((u * 3 + v * 0.7) * 2 * pi) ** 4
        px *= shine[..., None]
    wide = 0.035 + 0.16 * np.abs(u - 0.5)          # the ribbon between two panels, wider at the tips
    px[seam < wide] = b["ribbon"]
    px[seam < wide * 0.36] = tips
    px[d < 1.10] = b["panel"]
    px[d < 1.03] = b["line"]
    px[d < 0.965] = b["panel"]
    cap = np.minimum(u, 1 - u)
    px[cap < 0.030] = b["line"]
    im = Image.fromarray(px.clip(0, 255).astype(np.uint8), "RGB")
    if b.get("stars"):
        draw = ImageDraw.Draw(im)
        for x, y, r in ((34, 84, 5.5), (49, 101, 4), (26, 62, 3.4), (222, 44, 5.5), (207, 27, 4), (230, 66, 3.4)):
            _star(draw, x * UP, y * UP, r * UP, GOLD, side * 0.3)
    return im


def _leather(b, side):
    """The ball of the old days: four brown panels sewn together, a lace."""
    u, across = _surface()
    rng = np.random.RandomState(7 + side)
    worn = np.asarray(Image.fromarray(rng.randint(0, 255, (9, 17), np.uint8)).resize((W * UP, H * UP), Image.BICUBIC),
                      np.float32) / 255
    shade = 0.80 + 0.30 * worn - 0.35 * np.abs(across) ** 1.5 - 0.25 * np.abs(u - 0.5) ** 2
    seam = 0.5 - np.abs(across)
    shade = np.where(seam < 0.012, 0.34, np.where(seam < 0.045, shade * 0.82, shade))
    im = Image.fromarray((np.array(b["leather"], np.float32) * shade[..., None]).clip(0, 255).astype(np.uint8), "RGB")
    d = ImageDraw.Draw(im)
    for x in range(6, W, 5):                       # the stitches along both seams
        for y in (3.4, H - 3.4):
            d.line([(x * UP, y * UP), ((x + 2.4) * UP, y * UP)], fill=(206, 176, 128), width=3)
    if side == 0:
        d.rounded_rectangle([84 * UP, 13 * UP, 172 * UP, 25 * UP], 5 * UP, outline=(74, 38, 16), width=UP)
        d.line([(90 * UP, 19 * UP), (166 * UP, 19 * UP)], fill=(58, 30, 12), width=UP)
        for x in range(92, 168, 9):
            d.line([(x * UP, 15 * UP), ((x + 3) * UP, 23 * UP)], fill=CREAM, width=2 * UP)
    return im


def blank(key, club, side=0):
    """One side (0, 1) of a ball of yours, without a mark."""
    from .dressing import blank_colour
    b = dict(BALLS[key])
    if "leather" in b:
        im = _leather(b, side)
    else:
        if "tips" not in b:                        # the club's
            own = blank_colour(club)
            if sum(own) > 600:
                own = (40, 44, 52)
            b.update(tips=own, line=own, ribbon=WHITE if sum(own) < 330 else BLACK)
        im = _modern(b, side)
    im = im.resize((W, H), Image.LANCZOS)
    # the grip: rows of tiny pimples
    y, x = np.mgrid[0:H, 0:W]
    px = np.array(im).astype(np.float32) * (1 + 0.022 * ((x + y) % 2 * 2 - 1))[..., None]
    return Image.fromarray(px.clip(0, 255).astype(np.uint8), "RGB").convert("RGBA")


def _ink(im):
    px = im.convert("RGB").crop(MIDDLE).resize((1, 1), Image.BOX).getpixel((0, 0))
    return BLACK if sum(px) > 380 else WHITE


def _clear(im):
    """A competition's ball side without the mark in the middle: only the
    mark's own points are painted over."""
    im = im.convert("RGBA").resize((W, H), Image.LANCZOS)
    px = np.array(im)
    y, x = np.mgrid[0:H, 0:W]
    inside = ((x - W / 2) / (W * 0.33)) ** 2 + ((y - H / 2) / (H * 0.36)) ** 2 < 1
    rgb = px[..., :3].astype(np.float32)
    cloth = np.median(rgb[(np.abs(y - H / 2) > H * 0.3) & inside], axis=0)
    odd = inside & (np.abs(rgb - cloth).sum(axis=2) > 36)
    spot = np.asarray(Image.fromarray((odd * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(7))) > 0
    grain = np.random.RandomState(3).normal(0, 2.0, (H, W, 1))
    px[..., :3] = np.where((spot & inside)[..., None], (cloth + grain).clip(0, 255), rgb).astype(np.uint8)
    return Image.fromarray(px, "RGBA")


def _put(im, mark):
    mark = mark.convert("RGBA")
    mark = mark.crop(mark.getchannel("A").getbbox() or (0, 0, *mark.size))
    mark.thumbnail((MIDDLE[2] - MIDDLE[0], MIDDLE[3] - MIDDLE[1]), Image.LANCZOS)
    im.alpha_composite(mark, ((W - mark.width) // 2, (H - mark.height) // 2))


def _name(im, name):
    from .brands import logo
    mark = logo(name, (MIDDLE[2] - MIDDLE[0], MIDDLE[3] - MIDDLE[1]), _ink(im))
    im.alpha_composite(mark, ((W - mark.width) // 2, (H - mark.height) // 2))


def sides(club, base=(), crest=None):
    """The two pictures, or None for the competition's ball as it is.
    `base`: the competition's two files; `crest`: your club's."""
    from . import sponsors
    key = (club.get("ground") or {}).get("ball") or ""
    deal = sponsors.deal(club, "ball")
    if key not in BALLS and not (deal and len(base) == 2):
        return None
    out = []
    for i in range(2):
        if key in BALLS:
            im = blank(key, club, i)
            if crest and (i == 0 or not deal):
                with Image.open(crest) as mark:
                    _put(im, mark)
        else:
            with Image.open(base[i]) as own:
                im = _clear(own) if i == 1 else own.convert("RGBA")
        if deal and i == 1:
            _name(im, deal["name"])
        out.append(im)
    return out


def competition_files(ds, choice):
    """The two files of a match's ball (cfg.ball_choice), else the plain one's."""
    choice = choice or {}
    folders = getattr(ds, "tournaments_folder_path", {}) or {}
    for tid, rel in ((choice.get("team_id"), choice.get("path")), ("default", "assets/ball/ball_%.png")):
        files = [os.path.join(folders.get(tid) or "", (rel or "").replace("%", str(i))) for i in (1, 2)]
        if tid in folders and all(os.path.isfile(f) for f in files):
            return files
    return ()


def crest_file(career, club):
    """The club's crest, None when it has none."""
    entry = (getattr(career.ds, "teams", None) or {}).get(club["id"])
    folder = (getattr(career.ds, "teams_folder_path", None) or {}).get(club["id"]) or ""
    seasons = list(entry.values()) if isinstance(entry, dict) else []
    for info in [career.ds.team_season(club["id"], career.season, None) or {}, *reversed(seasons)]:
        rel = (info.get("logos") or {}).get("main") if isinstance(info, dict) else None
        path = os.path.join(folder, rel or "")
        if rel and os.path.isfile(path):
            return path
    return None


def make(career, club, folder, choice=None):
    """Write the match's ball in `folder`: its "ball_%.png" pattern, None =
    the competition's as it is."""
    made = sides(club, competition_files(career.ds, choice), crest_file(career, club))
    if made is None:
        return None
    os.makedirs(folder, exist_ok=True)
    for i, im in enumerate(made, 1):
        im.save(os.path.join(folder, f"ball_{i}.png"))
    return os.path.join(folder, "ball_%.png")
