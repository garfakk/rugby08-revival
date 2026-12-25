"""
event_banner.py — the banner of a special match.

Some grounds carry a banner laid on the halfway spot before kick-off and hung
from the roof beside the teams' flags. The game's own says "Rugby World Cup
2007": a match that puts the flags out (match_data_builder._stadium_flags)
gets one made here, with the competition's logo, the occasion and the season.
"""
import hashlib
import os

from PIL import Image, ImageDraw

SIZE = (256, 512)
CLOTH = (236, 236, 232, 255)
INK = (28, 30, 38, 255)
BAND = (196, 160, 72, 255)              # a final's gold


def draw(logo=None, title="", year=""):
    """The banner (RGBA, SIZE): the logo over the title and the year."""
    from app.career.dressing import _fit_text
    w, h = SIZE
    im = Image.new("RGBA", SIZE, CLOTH)
    d = ImageDraw.Draw(im)
    for y in (0, h - 22):
        d.rectangle([0, y, w, y + 22], fill=BAND if title else INK)
    if logo is not None:
        logo = logo.convert("RGBA")
        logo = logo.crop(logo.getchannel("A").getbbox() or (0, 0, *logo.size))
        k = min(212 / logo.width, 270 / logo.height)
        logo = logo.resize((max(1, round(logo.width * k)), max(1, round(logo.height * k))), Image.LANCZOS)
        im.alpha_composite(logo, ((w - logo.width) // 2, 45 + (270 - logo.height) // 2))
    y = 335 if logo is not None else 160
    for text, box in ((title.upper(), 78), (str(year), 52)):
        if text:
            font, (l, t, r, b) = _fit_text(d, text, "Anton-Regular.ttf", 212, box)
            d.text(((w - r + l) // 2 - l, y - t), text, font=font, fill=INK)
            y += box + 14
    return im


def for_match(ds, cfg):
    """The file of the match's banner."""
    from shared.config import config
    from app import competition_branding
    from app.match_data_builder import _tournament_asset_path
    shared = cfg.shared_tournament
    if shared:
        rel = _tournament_asset_path(ds, shared.get("tournament_id"), shared.get("logo", ""))
    else:
        tid, info = competition_branding.resolve(ds, getattr(cfg, "tournament_logo_choice", "") or "")
        rel = _tournament_asset_path(ds, tid, (info or {}).get("logo", ""))
    logo = None
    if rel:
        try:
            with Image.open(os.path.join(config.mod_data_directory, rel)) as im:
                logo = im.convert("RGBA")
        except OSError:
            pass
    title, _, year = cfg.occasion.partition(" ")        # "Final 2027"
    im = draw(logo, title, year)
    folder = os.path.join(config.temp_directory, "event_banner")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, hashlib.md5(im.tobytes()).hexdigest()[:12] + ".png")
    im.save(path)
    return path
