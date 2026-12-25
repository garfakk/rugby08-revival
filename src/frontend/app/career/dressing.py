"""
career/dressing.py — the club's sponsors on show in the game.

For a match at a career club's own ground, generated per match into the
career's folder (never the data pack). A spot with no deal stays blank.

  ad boards     the main sponsor's and three more, handed to the match
                as an ads set (app/dressing: cfg.adboards)
  pitch logos   the competition's in the centre, the sponsors' where the
                manager placed them (paint_pitch)
  posts, grass  the manager's picks (ground.POSTS, GRASS)
  post pads     the sponsor's name along the stadium's own pads

A sponsor's logo is made from its name (brands.py).
"""
import os
import shutil

from PIL import Image, ImageDraw, ImageFont

from . import balls, brands, ground, sponsors

AD_SIZE = (768, 256)                 # one ad band of a board sheet is about 3:1
SHEET = 512                          # the pitch sponsors' picture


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


def blank_colour(club):
    """An unsold ad: a plain board in the club's colour."""
    from .looks import hex_rgb
    return hex_rgb(club.get("kit_color")) or (32, 36, 40)


def board_images(club, size=AD_SIZE):
    """The ads of the four boards, in order: a sponsor's, or a blank one."""
    out = []
    for spot in sponsors.BOARDS:
        d = sponsors.deal(club, spot)
        out.append(brands.board(d["name"], size) if d else Image.new("RGBA", size, blank_colour(club) + (255,)))
    return out


def pitch_sheet(club):
    """The pitch sponsors in one picture, a cell each (sponsors.cell); see-through
    where none is sold."""
    sheet = Image.new("RGBA", (SHEET, SHEET), (0, 0, 0, 0))
    for i, spot in enumerate(sponsors.PITCH):
        d = sponsors.deal(club, spot)
        if d:
            left, top, right, bottom = (round(v * SHEET) for v in sponsors.cell(i))
            sheet.paste(brands.painted(d["name"], (right - left, bottom - top)), (left, top))
    return sheet


def match_folder(career):
    from .model import Career
    return os.path.join(Career.directory(career.id), "match_dressing")


def home_club(career, fixture):
    """The club playing at its own ground (None at a neutral one)."""
    club = career.clubs.get(fixture.home) or {}
    here = club.get("kind") == "club" and str(fixture.stadium_id) == str(club.get("stadium_id"))
    return club if here else None


def on_show(career, fixture):
    """{surface: sponsor name} a home match shows (for the screens)."""
    club = home_club(career, fixture)
    if not club:
        return {}
    out = {}
    for label, spots in (("ad boards", sponsors.BOARDS), ("pitch", tuple(sponsors.PITCH)), ("post pads", ("pads",)),
                         ("ball", ("ball",))):
        names = [d["name"] for d in (sponsors.deal(club, s) for s in spots) if d]
        if names:
            out[label] = ", ".join(names)
    return out


def dress(club, folder, pads_ref):
    """Make the club's ads, pads, posts and pitch sheet in `folder` (emptied
    first): {"ads", "pads", "posts", "sheet"} paths; None = the stadium's own."""
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(os.path.join(folder, "ads"))
    for i, image in enumerate(board_images(club)):
        image.save(os.path.join(folder, "ads", f"ad_{i:02d}.png"))
    sheet = os.path.join(folder, "pitch_logo_2.png")
    pitch_sheet(club).save(sheet)
    return {"ads": os.path.join(folder, "ads"), "pads": _pads(pads_ref, club, folder),
            "posts": _posts(club, folder), "sheet": sheet}


def prepare(career, fixture, cfg):
    """Generate this match's sponsor dressing and set it on `cfg`. Returns
    what paint_pitch needs once the match is built, or None."""
    from app import dressing as D
    club = home_club(career, fixture)
    if not club:
        return None
    made = dress(club, match_folder(career), D.resolve(cfg, "pads"))
    cfg.adboards = made["ads"]
    cfg.pads = made["pads"] or cfg.pads
    cfg.posts = made["posts"] or cfg.posts
    ball = balls.make(career, club, match_folder(career), cfg.ball_choice)
    if ball:
        cfg.ball_choice = {"path": ball}
    g = club.get("ground") or {}
    cfg.ad_motion = g.get("ads") or ""
    cfg.mowing = looks_of_grass(g.get("grass"))
    return {"club": club, "folder": match_folder(career)}


def looks_of_grass(key):
    return dict(ground.GRASS.get(key) or {}) or None


def paint_pitch(made, match_data):
    """The built match's pitch: the competition's logo in the centre, the
    club's sponsors where they were placed."""
    from shared.config import config
    pattern = match_data.get("pitch_logos") or ""
    centre = os.path.join(config.mod_data_directory, pattern.replace("%", "1")) if pattern else ""
    has = os.path.isfile(centre)
    out = os.path.join(made["folder"], "pitch_logo_1.png")
    if has:
        shutil.copyfile(centre, out)
    else:
        Image.new("RGBA", (256, 256), (0, 0, 0, 0)).save(out)
    match_data.update(pitch_logos=os.path.join(made["folder"], "pitch_logo_%.png"),
                      pitch_logo_sheet=os.path.join(made["folder"], "pitch_logo_2.png"),
                      pitch_logo_layout=sponsors.layout(made["club"], has))


def centre_logo(career):
    """The picture of the league's own pitch logo ("" = none)."""
    from app import competition_branding
    tpl = career.league.template if career.league else {}
    ds, key, season = career.ds, tpl.get("branding"), str(tpl.get("branding_season") or career.season)
    seasons = (getattr(ds, "tournaments", None) or {}).get(key) or {}
    if not seasons:
        return ""
    tid, info = competition_branding.resolve(ds, f"{key}:{season}" if season in seasons else key)
    path = os.path.join(ds.tournaments_folder_path.get(tid, ""), (info or {}).get("pitch_logo", "").replace("%", "1"))
    return path if tid and os.path.isfile(path) else ""


def _posts(club, folder):
    """The posts picked for the ground (ground.POSTS); None = the stadium's."""
    look = ground.POSTS.get((club.get("ground") or {}).get("posts") or "")
    if not look:
        return None
    if look.get("ref"):
        return look["ref"]
    from backend import stadium_dressing as SD
    w, h = SD.POSTS_SIZE
    white, colour = (240, 240, 240, 255), blank_colour(club) + (255,)
    if min(colour[:3]) > 190:                          # a white kit: dark on white
        colour = (25, 25, 25, 255)
    im = Image.new("RGBA", (w, h), white if look["pattern"] == "hoops" else colour)
    draw = ImageDraw.Draw(im)
    if look["pattern"] == "hoops":
        for y in range(60, h, 180):
            draw.rectangle((0, y, w, y + 89), fill=colour)
    else:
        draw.rectangle(SD.XBAR_MIDDLE, fill=white)
    out = os.path.join(folder, "posts.png")
    im.save(out)
    return out


def _pads(pads_ref, club, folder):
    """The stadium's pads with the sponsor's name along the two pad textures,
    or plain in the club's colour."""
    d = sponsors.deal(club, "pads")
    from backend import stadium_dressing as SD
    try:
        images = SD.load(pads_ref, "pads")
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
        mark = brands.board(d["name"], (long_, short)) if d else Image.new("RGBA", (long_, short), blank_colour(club) + (255,))
        if h >= w:
            mark = mark.transpose(Image.ROTATE_90)
        images[tag] = mark.resize(im.size)
    out = os.path.join(folder, "pads.png")
    SD.compose_pads(images).save(out)
    return out
