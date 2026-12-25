"""
career/brands.py — the made-up sponsors: who they are and their logos.

A brand is a name and its trade. A club is offered those of its country, in
its language, and some international ones (names_for). The logo is a drawing
of the trade beside the name; its colours, letters and layout come from the
name, so a brand always looks the same.
"""
import hashlib
import os
from functools import lru_cache
from math import cos, pi, sin

from PIL import Image, ImageDraw, ImageFont

WORLD = {"Atlas Assurance": "shield", "Volta Energy": "bolt", "Nordic Freight": "road", "Crestline Bank": "bars",
         "Helix Telecom": "waves", "Orbit Airlines": "wing", "Granite Build": "blocks", "Solace Water": "drop",
         "Pinnacle Motors": "peak", "Ember Coffee": "cup", "Quartz Software": "hexagon", "Harbour Logistics": "road",
         "Meridian Health": "cross", "Silverline Rail": "road", "Tidal Beer": "sea", "Copperleaf Foods": "leaf",
         "Aurora Mobile": "waves", "Vertex Sportswear": "peak", "Kestrel Bikes": "wheels", "Bluefin Seafood": "sea",
         "Oakridge Homes": "house", "Lumen Lighting": "sun", "Falcon Security": "shield", "Riverstone Wines": "grapes",
         "Zephyr Tyres": "ring"}
LOCAL = {
    "france": {"Banque du Midi": "bars", "Assurances Garonne": "shield", "Boulangerie Marceau": "cup",
               "Énergie Ponant": "bolt", "Mutuelle Horizon": "cross", "Cave des Coteaux": "grapes",
               "Transports Marsan": "road", "Bâti Sud": "blocks", "Eaux du Vallon": "drop", "Pneus Rocade": "ring",
               "Brasserie du Phare": "sun", "Télécom Azur": "waves", "Jardins de Lomagne": "leaf",
               "Rail Occitan": "road", "Cycles Montferrand": "wheels", "Sécurité Vauban": "shield",
               "Maisons Cantal": "house", "Conserverie du Golfe": "sea"},
    "italy": {"Banca del Brenta": "bars", "Assicurazioni Laguna": "shield", "Caffè Montello": "cup",
              "Pastificio Rialto": "leaf", "Energia Dolomiti": "bolt", "Trasporti Adige": "road",
              "Edilizia Veneta": "blocks", "Acqua Val Grande": "drop", "Cantine del Colle": "grapes",
              "Gomme Veloce": "ring", "Telefonia Azzurra": "waves", "Birra del Porto": "sea",
              "Farmacie Aurelia": "cross", "Biciclette Piave": "wheels"},
    "england": {"Cotswold Mutual": "shield", "Thameslane Rail": "road", "Kingsway Motors": "ring",
                "Pennine Water": "drop", "Old Mill Brewing": "sun", "Redbrick Homes": "house",
                "Mercia Energy": "bolt", "Fenland Foods": "leaf", "Ashdown Tea": "cup", "Wessex Telecom": "waves",
                "Harrow Security": "shield", "Crown Lane Bank": "bars", "Tyneside Steel": "blocks",
                "Chiltern Cycles": "wheels"},
    "ireland": {"Banc na Sionainne": "bars", "Liffey Assurance": "shield", "Solas Energy": "sun",
                "Shannonside Dairies": "drop", "Tara Homes": "house", "Uisce Glas": "drop", "Burren Brewing": "peak",
                "Celtic Crest Air": "wing", "Sláinte Health": "cross", "Aran Seafood": "sea", "Slí Motors": "road",
                "Claddagh Foods": "leaf"},
    "scotland": {"Caledon Mutual": "shield", "Uisge Beinn": "drop", "Thistle Freight": "road",
                 "Clydebank Motors": "ring", "Highland Grid": "bolt", "Borders Knitwear": "hexagon",
                 "Firth Seafood": "sea", "Stobhall Homes": "house", "Tay Telecom": "waves", "Skye Brewing": "peak",
                 "Pentland Health": "cross", "Braemar Bank": "bars"},
    "wales": {"Banc y Ddraig": "bars", "Ynni Gwyrdd": "bolt", "Bragdy'r Cwm": "sun", "Dŵr Mynydd": "drop",
              "Cartrefi Taf": "house", "Becws Tywi": "cup", "Severnside Steel": "blocks", "Valleys Rail": "road",
              "Iechyd Teifi": "cross", "Gower Seafood": "sea", "Eryri Outdoor": "peak", "Yswiriant Gwent": "shield"},
    "south africa": {"Kaap Versekering": "shield", "Bosveld Vleis": "leaf", "Hoëveld Bank": "bars",
                     "Karoo Brouery": "sun", "Ubunye Telecom": "waves", "Amandla Energy": "bolt",
                     "Drakensberg Water": "drop", "Oudrivier Wyne": "grapes", "Goudrif Motors": "ring",
                     "Umlando Air": "wing", "Kremetart Huise": "house", "Velddrif Logistiek": "road"},
    "new zealand": {"Kauri Mutual": "shield", "Kahu Airways": "wing", "Pounamu Energy": "bolt",
                    "Aoraki Water": "peak", "Harakeke Homes": "house", "Tangaroa Seafood": "sea",
                    "Long White Dairies": "drop", "Waka Freight": "road", "Rimu Telecom": "waves",
                    "Mānuka Valley Honey": "hexagon", "Pūkeko Brewing": "sun", "Awa Health": "cross"},
    "australia": {"Wattle Bank": "bars", "Red Gum Homes": "house", "Outback Freightlines": "road",
                  "Southern Reef Seafood": "sea", "Magpie Telecom": "waves", "Boomer Tyres": "ring",
                  "Coral Coast Air": "wing", "Eucalypt Energy": "leaf", "Blackwood Creek Wines": "grapes",
                  "Murray Flats Dairy": "drop", "Ironbark Build": "blocks", "Sunstate Solar": "sun"},
    "spanish": {"Banco del Estuario": "bars", "Seguros Pampeanos": "shield", "Yerba La Querencia": "leaf",
                "Energía Austral": "bolt", "Bodega Altos del Sur": "grapes", "Transportes Paraná": "road",
                "Agua Cordillera": "peak", "Telefonía Sur": "waves", "Cervecería del Puerto": "sea",
                "Neumáticos Ruta": "ring", "Casas del Litoral": "house", "Salud Central": "cross"},
    "japan": {"Midori Ginkō": "bars", "Hayate Tetsudō": "road", "Kaze Denki": "bolt", "Umi Shokuhin": "sea",
              "Tsubame Kōkū": "wing", "Akari Shōmei": "sun", "Yuki Mizu": "drop", "Takumi Kensetsu": "blocks",
              "Sora Tsūshin": "waves", "Fujimori Jidōsha": "ring", "Sakura Hoken": "shield", "Kaede Cha": "cup"},
    "portugal": {"Banco da Ribeira": "bars", "Seguros Atlântida": "shield", "Café Alfama": "cup",
                 "Energia do Tejo": "bolt", "Adega da Serra": "grapes", "Transportes Mondego": "road",
                 "Águas da Estrela": "drop", "Conservas do Sado": "sea", "Casas do Norte": "house",
                 "Telefonia Lusa": "waves", "Farmácias Aurora": "cross"},
    "romania": {"Banca Carpaților": "bars", "Asigurări Olt": "shield", "Energia Mureș": "bolt",
                "Crama Dealului": "grapes", "Transport Siret": "road", "Apa Bucegi": "drop", "Berăria Cetatea": "sun",
                "Casa Moldovei": "house", "Farmacia Dacica": "cross", "Construcții Argeș": "blocks"},
}
for _c in ("argentina", "uruguay", "chile", "spain", "paraguay"):
    LOCAL[_c] = LOCAL["spanish"]
TRADES = {**WORLD, **{n: t for brands in LOCAL.values() for n, t in brands.items()}}

#: (cloth, letters, drawing); a trade's own first choices
COLOURS = [((255, 255, 255), (14, 40, 92), (226, 0, 26)), ((14, 40, 92), (255, 255, 255), (90, 190, 240)),
           ((200, 16, 46), (255, 255, 255), (255, 255, 255)), ((255, 205, 0), (24, 24, 26), (24, 24, 26)),
           ((0, 104, 56), (255, 255, 255), (160, 210, 60)), ((22, 22, 24), (255, 255, 255), (255, 170, 0)),
           ((255, 255, 255), (30, 30, 34), (0, 140, 70)), ((0, 130, 200), (255, 255, 255), (255, 255, 255)),
           ((240, 90, 20), (255, 255, 255), (255, 255, 255)), ((92, 28, 60), (250, 236, 214), (214, 170, 90)),
           ((255, 255, 255), (70, 74, 82), (240, 120, 0)), ((0, 74, 84), (255, 255, 255), (60, 210, 190)),
           ((255, 255, 255), (0, 90, 170), (0, 170, 220)), ((58, 34, 20), (244, 226, 196), (226, 160, 74))]
TRADE_COLOURS = {"drop": (12, 7, 1), "sea": (12, 1, 11), "leaf": (4, 6), "grapes": (9, 13), "cup": (13, 9, 5),
                 "bolt": (3, 8, 5, 11), "sun": (3, 5, 13), "cross": (6, 12, 11), "bars": (0, 1, 4, 11),
                 "shield": (0, 1, 2, 7), "wing": (0, 1, 2), "house": (6, 10, 2)}
#: a face: file, letters' case, tracking
FACES = [("brands/Poppins-SemiBold.ttf", "title", 0.0), ("brands/Poppins-BoldItalic.ttf", "title", -0.01),
         ("brands/DMSerifDisplay-Regular.ttf", "title", 0.0), ("brands/VarelaRound-Regular.ttf", "lower", -0.02),
         ("brands/Kanit-BoldItalic.ttf", "upper", 0.0), ("brands/Righteous-Regular.ttf", "title", 0.0),
         ("BarlowCondensed-ExtraBold.ttf", "upper", 0.03), ("brands/Poppins-SemiBold.ttf", "upper", 0.08)]
SCRIPT = ("brands/Pacifico-Regular.ttf", "title", 0.0)
TRADE_FACES = {"cup": (8, 2), "grapes": (2, 8), "leaf": (8, 3, 2), "road": (4, 1, 6), "ring": (4, 1), "wing": (1, 4),
               "blocks": (6, 7), "waves": (3, 5, 0), "cross": (3, 0), "bars": (0, 2, 7), "shield": (7, 2, 6)}
U = 400                                       # a drawing's side


def _roll(name, salt=""):
    return int(hashlib.md5((salt + name).encode("utf-8")).hexdigest(), 16)


def trade(name):
    marks = sorted(DRAW)
    return TRADES.get(name) or marks[_roll(name) % len(marks)]


def style(name):
    """{"cloth", "ink", "mark", "face", "trade", "one_line"} of a brand."""
    kind = trade(name)
    colours = TRADE_COLOURS.get(kind) or range(len(COLOURS))
    faces = TRADE_FACES.get(kind) or range(len(FACES))
    cloth, ink, mark = COLOURS[colours[_roll(name, "c") % len(colours)]]
    return {"cloth": cloth, "ink": ink, "mark": mark, "trade": kind,
            "face": ([*FACES, SCRIPT])[faces[_roll(name, "f") % len(faces)]]}


def names_for(club, rng):
    """Every brand that may back the club: about two of its country for one
    of the world's, in the order they come."""
    home = list(LOCAL.get(str(club.get("country", "")).lower(), {}))
    world = list(WORLD)
    rng.shuffle(home)
    rng.shuffle(world)
    out = []
    while home or world:
        pick = home if home and (not world or rng.random() < 0.67) else world
        out.append(pick.pop())
    return out


# ── the drawings (U x U, one colour; `cut`: rubbed out) ───────────────────

def _poly(cx, cy, r, n, turn=0.0):
    return [(cx + r * sin(turn + 2 * pi * i / n), cy - r * cos(turn + 2 * pi * i / n)) for i in range(n)]


def _shield(d, on, cut):
    def shape(k):
        x, y = 160 * k, 190 * k
        side = [(200 + x * (1 - (t / 10) ** 2.6), 200 + y * (0.05 + t / 10 * 0.95)) for t in range(11)]
        return [(200 - x, 200 - y * 0.8), (200, 200 - y), (200 + x, 200 - y * 0.8), *side,
                *[(400 - a, b) for a, b in reversed(side)]]
    d.polygon(shape(1.0), fill=on)
    d.polygon([(200, 90), (292, 122), (292, 205), (200, 205)], fill=cut)
    d.polygon([(108, 205), (200, 205), (200, 318), (128, 262)], fill=cut)


def _bolt(d, on, cut):
    d.ellipse([10, 10, 390, 390], fill=on)
    d.polygon([(232, 50), (104, 222), (186, 222), (160, 350), (296, 168), (210, 168)], fill=cut)


def _road(d, on, cut):
    for i, w in enumerate((360, 280, 200)):
        y = 70 + i * 95
        d.polygon([(30 + (360 - w) // 2 + 60, y), (30 + w + (360 - w) // 2, y), (w + (360 - w) // 2 - 30, y + 66),
                   ((360 - w) // 2, y + 66)], fill=on)


def _bars(d, on, cut):
    for i, h in enumerate((130, 220, 310)):
        d.rectangle([40 + i * 115, 360 - h, 40 + i * 115 + 84, 360], fill=on)
        d.polygon([(40 + i * 115, 361 - h), (124 + i * 115, 361 - h), (124 + i * 115, 320 - h)], fill=on)


def _waves(d, on, cut):
    d.ellipse([40, 290, 110, 360], fill=on)
    for r in (150, 235, 320):
        d.arc([75 - r, 325 - r, 75 + r, 325 + r], 270, 360, fill=on, width=48)


def _wing(d, on, cut):
    d.polygon([(10, 300), (230, 60), (390, 60), (290, 300)], fill=on)
    d.polygon([(120, 300), (300, 118), (322, 118), (210, 300)], fill=cut)


def _blocks(d, on, cut):
    for x, y, w in ((30, 40, 160), (210, 40, 160), (30, 150, 70), (120, 150, 160), (300, 150, 70), (30, 260, 160),
                    (210, 260, 160)):
        d.rectangle([x, y, x + w, y + 90], fill=on)


def _drop(d, on, cut):
    d.ellipse([70, 130, 330, 390], fill=on)
    d.polygon([(200, 5), (318, 205), (82, 205)], fill=on)
    d.arc([118, 178, 282, 342], 60, 150, fill=cut, width=26)


def _peak(d, on, cut):
    d.polygon([(5, 340), (150, 90), (295, 340)], fill=on)
    d.polygon([(205, 340), (285, 190), (395, 340)], fill=on)
    d.polygon([(150, 90), (194, 166), (166, 190), (146, 166), (122, 192), (106, 166)], fill=cut)


def _cup(d, on, cut):
    d.arc([250, 160, 385, 290], 270, 90, fill=on, width=34)
    d.pieslice([40, 20, 310, 350], 0, 180, fill=on)
    d.rectangle([40, 150, 310, 190], fill=on)
    d.rectangle([20, 360, 340, 386], fill=on)
    for x in (120, 200):
        d.arc([x - 30, 30, x + 30, 90], 90, 270, fill=on, width=20)
        d.arc([x - 30, 71, x + 30, 131], 270, 90, fill=on, width=20)


def _hexagon(d, on, cut):
    d.polygon(_poly(200, 200, 195, 6), fill=on)
    d.polygon(_poly(200, 200, 120, 6), fill=cut)
    d.polygon(_poly(200, 200, 68, 6), fill=on)


def _cross(d, on, cut):
    d.rounded_rectangle([20, 20, 380, 380], 90, fill=on)
    d.rectangle([162, 85, 238, 315], fill=cut)
    d.rectangle([85, 162, 315, 238], fill=cut)


def _sea(d, on, cut):
    for y in (70, 175, 280):
        top = [(x, y + 34 * sin(x / 400 * 4 * pi)) for x in range(0, 401, 8)]
        d.polygon([*top, *[(x, v + 52) for x, v in reversed(top)]], fill=on)


def _leaf(d, on, cut):
    side = [(200 + 150 * sin(pi * t / 20) * (1 - t / 60), 15 + 330 * t / 20) for t in range(21)]
    d.polygon([*side, *[(400 - x, y) for x, y in reversed(side)]], fill=on)
    d.line([(200, 90), (200, 395)], fill=cut, width=16)
    for y in (170, 240):
        d.line([(200, y + 50), (275, y - 15)], fill=cut, width=13)
        d.line([(200, y + 50), (125, y - 15)], fill=cut, width=13)
    d.line([(200, 340), (200, 395)], fill=on, width=20)


def _wheels(d, on, cut):
    for x in (90, 310):
        d.ellipse([x - 88, 190, x + 88, 366], outline=on, width=28)
    d.line([(90, 278), (160, 130), (262, 130), (310, 278)], fill=on, width=24, joint="curve")
    d.line([(160, 130), (200, 278), (262, 130)], fill=on, width=24, joint="curve")
    d.line([(90, 278), (200, 278)], fill=on, width=24)
    d.line([(130, 112), (190, 112)], fill=on, width=24)
    d.line([(262, 130), (250, 85), (300, 85)], fill=on, width=24, joint="curve")


def _house(d, on, cut):
    d.polygon([(200, 20), (395, 195), (5, 195)], fill=on)
    d.rectangle([60, 180, 340, 375], fill=on)
    d.rectangle([165, 250, 235, 376], fill=cut)


def _sun(d, on, cut):
    for i in range(12):
        a = i * pi / 6
        d.polygon([(200 + 195 * sin(a), 200 - 195 * cos(a)), *[(200 + 120 * sin(a + s), 200 - 120 * cos(a + s))
                                                               for s in (-0.17, 0.17)]], fill=on)
    d.ellipse([100, 100, 300, 300], fill=on)


def _grapes(d, on, cut):
    for row, n in enumerate((4, 3, 2, 1)):
        for i in range(n):
            x, y = 200 + (i - (n - 1) / 2) * 84, 125 + row * 74
            d.ellipse([x - 39, y - 39, x + 39, y + 39], fill=on)
    d.line([(200, 85), (225, 10)], fill=on, width=18)
    d.pieslice([225, 5, 345, 95], 200, 30, fill=on)


def _ring(d, on, cut):
    d.ellipse([8, 8, 392, 392], fill=on)
    d.ellipse([82, 82, 318, 318], fill=cut)
    d.ellipse([150, 150, 250, 250], fill=on)
    for i in range(5):
        a = i * 2 * pi / 5
        d.line([(200, 200), (200 + 125 * sin(a), 200 - 125 * cos(a))], fill=on, width=30)


DRAW = {"shield": _shield, "bolt": _bolt, "road": _road, "bars": _bars, "waves": _waves, "wing": _wing,
        "blocks": _blocks, "drop": _drop, "peak": _peak, "cup": _cup, "hexagon": _hexagon, "cross": _cross,
        "sea": _sea, "leaf": _leaf, "wheels": _wheels, "house": _house, "sun": _sun, "grapes": _grapes, "ring": _ring}


# ── the logo ──────────────────────────────────────────────────────────────

def _drawing(kind, colour):
    mask = Image.new("L", (U, U), 0)
    DRAW[kind](ImageDraw.Draw(mask), 255, 0)
    mask = mask.crop(mask.getbbox())
    im = Image.new("RGBA", mask.size, colour + (0,))
    im.putalpha(mask)
    return im


def _line(text, face, px, colour):
    """One line of letters, trimmed at the sides; its height is the same for
    every line of a face."""
    from shared.app_paths import assets_directory
    file, _case, track = face
    try:
        font = ImageFont.truetype(os.path.join(assets_directory(), "fonts", file), px)
    except OSError:
        font = ImageFont.load_default()
    gap = px * track
    wide = sum(font.getlength(ch) for ch in text) if gap else font.getlength(text)
    im = Image.new("RGBA", (int(wide + abs(gap) * len(text) + px), int(px * 2.3)), colour + (0,))
    d, x = ImageDraw.Draw(im), px * 0.3
    if gap:
        for ch in text:
            d.text((x, px * 0.3), ch, font=font, fill=colour + (255,))
            x += font.getlength(ch) + gap
    else:
        d.text((x, px * 0.3), text, font=font, fill=colour + (255,))
    box = im.getchannel("A").getbbox() or (0, 0, 1, 1)
    return im.crop((box[0], box[1], box[2], box[3]))


def _split(words):
    """The words on two lines of about the same length."""
    cuts = [(" ".join(words[:i]), " ".join(words[i:])) for i in range(1, len(words))]
    return min(cuts, key=lambda c: abs(len(c[0]) - len(c[1])))


def _beside(a, b, gap):
    out = Image.new("RGBA", (a.width + gap + b.width, max(a.height, b.height)), b.getpixel((0, 0))[:3] + (0,))
    out.paste(a, (0, (out.height - a.height) // 2))
    out.paste(b, (a.width + gap, (out.height - b.height) // 2))
    return out


def _above(a, b, gap, left=False):
    out = Image.new("RGBA", (max(a.width, b.width), a.height + gap + b.height), b.getpixel((0, 0))[:3] + (0,))
    out.paste(a, (0 if left else (out.width - a.width) // 2, 0))
    out.paste(b, (0 if left else (out.width - b.width) // 2, a.height + gap))
    return out


@lru_cache(maxsize=256)
def _compose(name, layout, ink, mark):
    """The logo on nothing: "line" (all in a row), "block" (the drawing
    beside two lines), "stack" (the drawing over the name)."""
    s = style(name)
    face = s["face"]
    text = {"upper": name.upper(), "lower": name.lower()}.get(face[1], name)
    words = text.split()
    draw = _drawing(s["trade"], mark)
    if layout == "line" or len(words) < 2:
        letters, tall = _line(text, face, 120, ink), 150
    else:
        top, low = (_line(t, face, 120, ink) for t in _split(words))
        letters, tall = _above(top, low, 26, left=layout == "block"), 250
    if layout == "stack":
        draw.thumbnail((190, 170), Image.LANCZOS)
        return _above(draw, letters, 30)
    draw.thumbnail((tall * 1.2, tall), Image.LANCZOS)
    return _beside(draw, letters, 40)


def logo(name, size, ink=None):
    """The brand's logo as large as fits in `size`, on nothing. `ink`: all in
    that colour."""
    s = style(name)
    w, h = size
    best = None
    for layout in ("line", "block", "stack"):
        im = _compose(name, layout, ink or s["ink"], ink or s["mark"])
        k = min(w / im.width, h / im.height)
        area = k * k * im.width * im.height
        if best is None or area > best[0]:
            best = (area, im, k)
    _a, im, k = best
    return im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)


def board(name, size):
    """The logo centred on its cloth: an ad board, a pad, a label."""
    w, h = size
    im = Image.new("RGBA", size, style(name)["cloth"] + (255,))
    mark = logo(name, (int(w * 0.86), int(h * 0.68)))
    im.alpha_composite(mark, ((w - mark.width) // 2, (h - mark.height) // 2))
    return im


def painted(name, size):
    """The logo as painted on grass: white letters, its drawing in its colour
    when that shows on the green."""
    w, h = size
    s = style(name)
    white = (248, 248, 248)
    vivid = [c for c in (s["mark"], s["cloth"], s["ink"]) if max(c) - min(c) > 90 and not (c[1] >= max(c[0], c[2]))]
    out = Image.new("RGBA", size, white + (0,))
    mark = logo(name, (int(w * 0.98), int(h * 0.96)), white)
    if vivid:
        # the same layout, the drawing recoloured
        k = max(("line", "block", "stack"), key=lambda y: _fit(_compose(name, y, white, white), w * 0.98, h * 0.96))
        two = _compose(name, k, white, vivid[0])
        mark = two.resize(mark.size, Image.LANCZOS)
    out.alpha_composite(mark, ((w - mark.width) // 2, (h - mark.height) // 2))
    return out


def _fit(im, w, h):
    k = min(w / im.width, h / im.height)
    return k * k * im.width * im.height
