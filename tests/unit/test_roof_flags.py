"""The banner, the strip around the stands and the cloths of a special match."""
import numpy as np
from PIL import Image, ImageDraw

from app import event_banner


def test_banner_takes_the_logos_box_or_colour():
    boxed = Image.new("RGBA", (200, 200), (20, 30, 90, 255))
    boxed.paste((255, 255, 255, 255), (80, 80, 120, 120))
    out = np.asarray(event_banner.draw(boxed)).astype(int)
    assert out[300, 128, 2] > out[300, 128, 0] + 40             # the cloth is the box's blue
    cut = Image.new("RGBA", (200, 200))
    ImageDraw.Draw(cut).ellipse((50, 60, 150, 140), fill=(200, 20, 30, 255))
    out = np.asarray(event_banner.draw(cut)).astype(int)
    assert out[10, 10, :3].min() > 200                          # white cloth
    assert out[480, 40, 0] > out[480, 40, 1] + 100              # base in the logo's red


def test_friendly_banner_shows_both_crests():
    crest = Image.new("RGBA", (50, 50), (0, 120, 0, 255))
    out = np.asarray(event_banner.draw(crests=[crest, crest])).astype(int)
    green = (out[:, 128, 1] - out[:, 128, 0]) > 60
    assert green[40:140].any() and green[200:300].any()


def test_strip_repeats_sideways_and_is_the_sheets_size():
    from backend.stadium_scene import RIBBON_SIZE
    logo = Image.new("RGBA", (90, 60))
    ImageDraw.Draw(logo).ellipse((0, 0, 89, 59), fill=(200, 20, 30, 255))
    for args in ((logo, "Top 14", "Final 2027"), (None, "France - Spain", "")):
        strip = event_banner.draw_ribbon(*args)
        assert strip.size == RIBBON_SIZE
        a = np.asarray(strip).astype(int)
        assert np.abs(a[:, 0] - a[:, -1]).max(axis=1).mean() < 40       # no seam where it starts again
    assert event_banner.draw_cloth(logo).size == event_banner.draw_cloth().size == (256, 256)


def test_ribbons_are_the_ones_shown_with_the_flags_only():
    import struct
    from types import SimpleNamespace as Mesh
    from backend import stadium_scene
    meshes = [Mesh(shapename=t, group=g) for t, g in (
        ("tp10", "0003_0064"), ("fra", "0003_0002"), ("banr", "0003_0002"), ("banr", "0003_0064"),
        ("both", "0003_0002"), ("both", "0003_0064"), ("small", "0003_0064"))]
    size = lambda w, h: struct.pack("<IHH", 0, w, h)
    blocks = {t: size(1024, 256) for t in ("tp10", "fra", "both")} | {"small": size(64, 64), "banr": size(512, 256)}
    assert stadium_scene.event_ribbons(meshes, blocks) == (["tp10"], "banr")
    assert stadium_scene.event_ribbons(meshes[1:], blocks) == ([], None)
