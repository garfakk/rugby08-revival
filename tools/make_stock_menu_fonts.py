"""tools/make_stock_menu_fonts.py — the fonts of the Rugby 08 menu style.

The stock menus are set in a Futura-like bitmap font too small for today's
screens. Jost (SIL Open Font License) is drawn from the same model. The screens
are laid out for Barlow / Barlow Condensed, so each Jost weight is narrowed to
the average width of the font it stands for and given its line height: the
style never changes a layout. Renamed, as modified versions should be.

    python tools/make_stock_menu_fonts.py <folder with the Jost .ttf files>
"""
import os
import sys

from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

FONTS = os.path.join(os.path.dirname(__file__), "..", "src", "frontend", "ui", "fonts")
# out file, family, style, weight, Jost file, the font it stands for (or a width; None: full width)
JOBS = [
    ("R08MenuCondensed-Regular.ttf", "R08 Menu Condensed", "Regular", 400, "Jost-400-Book.ttf", "BarlowCondensed-Regular.ttf"),
    ("R08MenuCondensed-SemiBold.ttf", "R08 Menu Condensed", "SemiBold", 600, "Jost-600-Semi.ttf", "BarlowCondensed-SemiBold.ttf"),
    ("R08MenuCondensed-Bold.ttf", "R08 Menu Condensed", "Bold", 700, "Jost-700-Bold.ttf", "BarlowCondensed-Bold.ttf"),
    ("R08Menu-Regular.ttf", "R08 Menu", "Regular", 400, "Jost-400-Book.ttf", "Barlow-Regular.ttf"),
    ("R08Menu-Medium.ttf", "R08 Menu", "Medium", 500, "Jost-500-Medium.ttf", "Barlow-Medium.ttf"),
    ("R08MenuWide-Bold.ttf", "R08 Menu Wide", "Bold", 700, "Jost-600-Semi.ttf", None),
    # between the two: tracked capitals set wider instead of spaced out (ui/skin.py face)
    ("R08MenuNarrow-SemiBold.ttf", "R08 Menu Narrow", "SemiBold", 600, "Jost-500-Medium.ttf", 0.84),
    ("R08MenuNarrow-Bold.ttf", "R08 Menu Narrow", "Bold", 700, "Jost-600-Semi.ttf", 0.84),
    ("R08MenuBook-SemiBold.ttf", "R08 Menu Book", "SemiBold", 600, "Jost-500-Medium.ttf", 0.93),
    ("R08MenuBook-Bold.ttf", "R08 Menu Book", "Bold", 700, "Jost-600-Semi.ttf", 0.93),
]
SAMPLE = "ABCDEFGHIJKLMNOPQRSTUVWXYZ" * 2 + "abcdefghijklmnopqrstuvwxyz" * 2 + "0123456789  "


def average(font):
    cmap, hmtx = font.getBestCmap(), font["hmtx"]
    return sum(hmtx[cmap[ord(c)]][0] for c in SAMPLE) / len(SAMPLE) / font["head"].unitsPerEm


def squeeze(font, factor):
    glyphs, table, hmtx = font.getGlyphSet(), font["glyf"], font["hmtx"]
    drawn = {}
    for name in font.getGlyphOrder():
        pen = TTGlyphPen(None)
        parts = DecomposingRecordingPen(glyphs)       # accented letters: no components left
        glyphs[name].draw(parts)
        parts.replay(TransformPen(pen, (factor, 0, 0, 1, 0, 0)))
        drawn[name] = pen.glyph()
    for name, glyph in drawn.items():
        table[name] = glyph
        glyph.recalcBounds(table)
        hmtx[name] = (round(hmtx[name][0] * factor), getattr(glyph, "xMin", 0) or 0)


def main(source):
    for out, family, style, weight, jost, model in JOBS:
        font = TTFont(os.path.join(source, jost))
        upm = font["head"].unitsPerEm
        for tag in ("GPOS", "GSUB", "GDEF", "kern", "DSIG", "fpgm", "prep", "cvt ", "gasp", "hdmx", "VDMX", "LTSH"):
            if tag in font:
                del font[tag]
        factor = 1.0
        like = TTFont(os.path.join(FONTS, model if isinstance(model, str) else "BarlowCondensed-Bold.ttf"))
        if isinstance(model, float):
            factor = model
        elif model:
            factor = average(like) / average(font)
        squeeze(font, factor)
        k = upm / like["head"].unitsPerEm
        for table, fields in (("hhea", ("ascent", "descent", "lineGap")),
                              ("OS/2", ("sTypoAscender", "sTypoDescender", "sTypoLineGap", "usWinAscent", "usWinDescent"))):
            for f in fields:
                setattr(font[table], f, round(getattr(like[table], f) * k))
        font["OS/2"].usWeightClass = weight
        bold = style == "Bold"
        font["OS/2"].fsSelection = (font["OS/2"].fsSelection & ~0b1100001) | (0x20 if bold else 0x40)
        font["head"].macStyle = 1 if bold else 0
        name = font["name"]
        keep = {n.nameID: n.toUnicode() for n in name.names if n.nameID in (0, 13, 14)}
        name.names = []
        plain = style in ("Regular", "Bold")
        values = {**keep, 1: family if plain else f"{family} {style}", 2: style if plain else "Regular",
                  3: f"{family} {style} (from Jost)", 4: f"{family} {style}", 5: "Version 1.0",
                  6: f"{family.replace(' ', '')}-{style}", 16: family, 17: style}
        for i, text in sorted(values.items()):
            name.setName(text, i, 3, 1, 0x409)
        font.save(os.path.join(FONTS, out))
        print(f"{out}: width x{factor:.2f}, {os.path.getsize(os.path.join(FONTS, out)) // 1024} KB")


if __name__ == "__main__":
    main(sys.argv[1])
