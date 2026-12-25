"""The sleeve patch, the event banner, the balls and the sponsors' logos."""
import random

import numpy as np
import pytest
from PIL import Image

from app import event_banner
from app.career import balls, brands
from shared import sleeve_patch


def _kit():
    px = np.zeros((1024, 1024, 3), np.uint8)
    px[:] = (20, 40, 160)
    px[:, 200:215] = (250, 250, 250)                     # a band round the cuff
    return px


def _patch():
    return Image.new("RGBA", (200, 200), (255, 0, 0, 255))


def test_patch_is_on_the_right_sleeve_only():
    kit = _kit()
    out = np.array(sleeve_patch.apply(Image.fromarray(kit), _patch()))
    ys, xs = np.nonzero((out != kit).any(axis=2))
    assert xs.min() >= 0.19 * 1024 and xs.max() <= 0.33 * 1024 and ys.max() <= 0.25 * 1024
    assert tuple(out[150, 274]) == (255, 0, 0)


def test_patch_covers_the_logo_already_there():
    kit = _kit()
    kit[90:205, 235:330] = (240, 220, 30)                # wider than the patch
    out = np.array(sleeve_patch.apply(Image.fromarray(kit), _patch()))
    assert not (out == (240, 220, 30)).all(axis=2).any()
    assert (out[:, 200:215] == 250).all()                # the band stays


def test_patch_keeps_the_design_of_a_sleeve():
    kit = _kit()
    kit[:, 230:320:20] = (250, 250, 250)
    out = np.array(sleeve_patch.apply(Image.fromarray(kit), _patch()))
    assert (out[5] == kit[5]).all()


def test_banner_shows_the_occasion():
    plain, final = event_banner.draw(), event_banner.draw(None, "Final", "2027")
    assert plain.size == final.size == event_banner.SIZE and plain.tobytes() != final.tobytes()


@pytest.mark.parametrize("key", list(balls.BALLS))
def test_ball_carries_the_sponsor_on_its_second_side(key):
    club = {"kit_color": "#c8102e", "ground": {"ball": key}, "sponsors": []}
    bare = balls.sides(club)
    club["sponsors"] = [{"slot": "ball", "name": "Atlas Assurance"}]
    sold = balls.sides(club)
    assert [im.size for im in sold] == [(256, 128)] * 2
    assert np.abs(np.asarray(bare[0], int) - np.asarray(sold[0], int)).max() <= 12       # the leather's grain
    assert np.abs(np.asarray(bare[1], int) - np.asarray(sold[1], int)).max() > 100


def test_competition_ball_is_left_alone_without_a_sponsor():
    assert balls.sides({"ground": {}, "sponsors": []}, ("a", "b")) is None


def test_brands_speak_the_country_and_english():
    for country, own in brands.LOCAL.items():
        first = []
        for seed in range(12):
            names = brands.names_for({"country": country.title()}, random.Random(seed))
            assert len(names) == len(set(names)) == len(own) + len(brands.WORLD)
            first += names[:9]
        assert 0.5 < sum(n in own for n in first) / len(first) < 0.85, country
    assert set(brands.names_for({"country": "Fiji"}, random.Random(1))) == set(brands.WORLD)


def test_every_logo_can_be_drawn():
    for name in [*brands.TRADES, "Some Old Sponsor", "One"]:
        assert brands.trade(name) in brands.DRAW
        im = brands.board(name, (300, 100))
        assert im.size == (300, 100) and len(im.getcolors(100000)) > 2, name
        assert brands.painted(name, (256, 128)).getchannel("A").getbbox()


def test_a_final_puts_out_the_flags_and_other_matches_do_not():
    from app.match_data_builder import _stadium_flags
    from app.state import MatchConfig
    cfg = MatchConfig()
    assert _stadium_flags(cfg) is False
    cfg.occasion = "Final 2027"
    assert _stadium_flags(cfg) is True
    cfg.stadium_flags = False
    assert _stadium_flags(cfg) is False


def test_clear_texels_of_a_scene_picture_stay_clear():
    import struct

    from backend import stadium_scene
    # one 4 x 4 DXT1 block in three-colour mode, its first texel clear
    block = struct.pack("<IHH", 0x60, 4, 4) + b"\0" * 8 + struct.pack("<HHI", 0x1000, 0xF800, 0x3)
    alpha = np.asarray(stadium_scene._picture(block))[..., 3]
    assert alpha[0, 0] == 0 and (alpha.ravel()[1:] == 255).all()
