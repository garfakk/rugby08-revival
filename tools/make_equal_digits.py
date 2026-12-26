"""tools/make_equal_digits.py — digits of one width in the bundled UI fonts.

"2010-2011" was narrower than "2023-2024": the fonts' 1 is thin. Barlow has a
second set of digits of equal width, which Qt 5 can't switch on: they become
the default ones. The Rugby 08 style fonts have none, so their digits are
centred in the width of the widest. Running it again changes nothing.

    python tools/make_equal_digits.py        (after make_stock_menu_fonts.py too)
"""
import glob
import os

from fontTools.ttLib import TTFont

FONTS = os.path.join(os.path.dirname(__file__), "..", "src", "frontend", "ui", "fonts")
DIGITS = "0123456789"


def _tabular(font):
    """{digit glyph: its equal-width glyph} from the font's "tnum" feature."""
    out = {}
    if "GSUB" in font:
        gsub = font["GSUB"].table
        for record in gsub.FeatureList.FeatureRecord:
            if record.FeatureTag == "tnum":
                for i in record.Feature.LookupListIndex:
                    for sub in gsub.LookupList.Lookup[i].SubTable:
                        out.update(getattr(getattr(sub, "ExtSubTable", sub), "mapping", {}))
    return out


def equal_digits(font):
    """True when the font changed."""
    cmap, hmtx, glyf = font.getBestCmap(), font["hmtx"], font["glyf"]
    names = [cmap[ord(d)] for d in DIGITS]
    if len({hmtx[n][0] for n in names}) == 1:
        return False
    tabular = _tabular(font)
    if all(n in tabular for n in names):
        for table in font["cmap"].tables:
            for code, name in list(table.cmap.items()):
                if chr(code) in DIGITS:
                    table.cmap[code] = tabular.get(name, name)
        return True
    width = max(hmtx[n][0] for n in names)
    for name in names:
        advance, left = hmtx[name]
        shift = (width - advance) // 2
        glyf[name].coordinates.translate((shift, 0))
        glyf[name].recalcBounds(glyf)
        hmtx[name] = (width, left + shift)
    return True


if __name__ == "__main__":
    for path in sorted(glob.glob(os.path.join(FONTS, "*.ttf"))):
        font = TTFont(path)
        if equal_digits(font):
            font.save(path)
            print(os.path.basename(path))
