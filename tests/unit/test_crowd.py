"""The crowd of a match (backend/crowd.py): emptier stands, fans in the
teams' colours, a quieter crowd."""
import os
import struct

import numpy as np
import pytest
from PIL import Image

from app.match_data_builder import _crowd
from app.state import MatchConfig
from backend import crowd, crowd_fans, crowd_seats
from backend import game_files_processor as GFP
from shared.config import config
from shared.omodel.bigfile import BigArchive, pack_big
from shared.omodel.fshlib import Fsh, dxt5_decode
from conftest import point_config


def _frame():
    """A 512x128 crowd frame: a grey shirt, a face, jeans, empty around."""
    a = np.zeros((128, 512, 4), np.uint8)
    a[40:90, 100:130] = (150, 150, 150, 255)       # shirt
    a[25:38, 108:122] = (205, 160, 130, 255)       # face
    a[90:128, 100:130] = (60, 80, 140, 255)        # jeans
    return a


def _fsh(frames):
    """SHPI bytes holding `frames` as DXT5 entries."""
    if not isinstance(frames[0], tuple):
        frames = [(f"fr{i:02d}", a) for i, a in enumerate(frames)]
    n = len(frames)
    head = 16 + 8 * n
    blobs, offs = [], []
    off = head
    for _name, a in frames:
        px = crowd.dxt5_encode(a)
        block = struct.pack("<I", 0x62 | ((16 + len(px)) << 8)) + struct.pack("<HH", 512, 128) + bytes(8) + px
        offs.append(off)
        blobs.append(block)
        off += len(block)
    out = b"SHPI" + struct.pack("<II", off, n) + b"G264"
    out += b"".join(struct.pack("<4sI", name.encode(), o) for (name, _a), o in zip(frames, offs))
    return out + b"".join(blobs)


def test_dxt5_encoding_keeps_the_frame():
    a = _frame()
    back = np.frombuffer(dxt5_decode(crowd.dxt5_encode(a), 512, 128), np.uint8).reshape(128, 512, 4)
    assert (back[..., 3] == a[..., 3]).all()
    inside = (slice(44, 88), slice(104, 128))              # blocks of one colour only
    assert np.abs(back[inside].astype(int) - a[inside].astype(int)).max() <= 4


def _own_set(faces=True):
    """The game's 16 pictures, with a grey shirt and a face on every seat."""
    out = []
    for name in [f"lo{i:02d}" for i in range(4)] + ["me01", "me02"] + [f"hi{i:02d}" for i in range(10)]:
        a = np.zeros((128, 512, 4), np.uint8)
        back, front = {"lo": (40, 71), "hi": (28, 58), "me": (28, 58)}[name[:2]]
        for seats, y in ((crowd_fans.BACK, back), (crowd_fans.FRONT, front)):
            for x in seats:
                a[y + 6:, max(0, x - 12):x + 12] = (150, 150, 150, 255)
                a[y - 6:y + 6, x - 4:x + 5] = (205, 160, 130, 255)
        out.append((name, a))
    return out


def test_fans_keep_their_colour_in_every_picture():
    blob = crowd.paint_crowd(_fsh(_own_set()), [(200, 0, 0)], [(0, 0, 200)], {"home": 0.8, "away": 0.8})
    sheets = {e.name: np.array(e.decode()).astype(int) for e in Fsh(blob).entries}
    assert len(sheets) == 16 and {a.shape for a in sheets.values()} == {(512, 512, 4)}

    def shirts(name, version):
        y = (71 if name[:2] == "lo" else 58) + 14 + 128 * version
        return [tuple(sheets[name][y, x, :3] > sheets[name][y, x, :3].min() + 60) for x in crowd_fans.FRONT]
    for version, main in ((0, (True, False, False)), (1, (False, False, True))):
        seen = shirts("lo00", version)
        assert seen.count(main) >= 8 and set(seen) <= {main, (False, False, False)}     # one side only
        assert all(shirts(n, version) == seen for n in sheets)
    x, y = crowd_fans.FRONT[3], 71
    assert np.abs(sheets["lo00"][y, x, :3] - (205, 160, 130)).max() < 12                # faces stay


def test_a_winter_crowd_wears_coats_and_scarves():
    sides = [(200, 0, 0), (0, 0, 200)], [(240, 240, 240), (0, 120, 0)]
    summer, winter = (crowd_fans.outfits(*sides, {"home": 0.5, "away": 0.5}, w) for w in (False, True))
    assert all(len(s) == 14 and all(scarf is None for _c, scarf in s.values()) for s in summer)
    assert all(len(s) == 28 and any(scarf for _c, scarf in s.values()) for s in winter)
    assert sum(c in crowd_fans.COATS for c, _s in winter[0].values()) >= 14
    nobodys = crowd_fans.outfits([], [], {"home": 1, "away": 1}, True)
    assert all(c in crowd_fans.COATS and s is None for side in nobodys for c, s in side.values())


def test_the_neutral_share():
    for neutral in crowd.NEUTRALS:
        home, away = crowd.fan_shares(neutral)
        assert home + away == pytest.approx(1 - neutral / 100) and home >= away


def test_half_empty_blocks_have_the_same_gaps_in_every_picture():
    blob = crowd.paint_crowd(_fsh(_own_set()), [], [], {"home": 0, "away": 0})
    gaps = [[e_[y + 256, x, 3] == 0 for x in crowd_fans.FRONT] for e_, y in
            ((np.array(e.decode()), 85 if e.name[:2] == "lo" else 72) for e in Fsh(blob).entries)]
    assert all(g == gaps[0] for g in gaps) and 4 <= sum(gaps[0]) <= 12


def test_another_set_of_pictures_is_left_alone():
    assert crowd.paint_crowd(_fsh([_frame(), _frame()]), [(200, 0, 0)], [(0, 0, 200)], {"home": 1, "away": 1}) is None


def _painted_crowd():
    rng = np.random.default_rng(1)
    small = rng.integers(20, 240, (128, 64, 3), np.uint8)
    a = np.repeat(np.repeat(small, 2, 0), 2, 1)
    a[:, 56:72] = (200, 170, 110)                          # an aisle
    a[:3], a[-3:], a[:, :3], a[:, -3:] = [(30, 50, 140)] * 4     # blue seats round it
    return Image.fromarray(a)


def test_a_painted_crowd_becomes_empty_seats():
    im = _painted_crowd()
    assert crowd_seats.crowded(im)
    assert not crowd_seats.crowded(Image.new("RGB", (128, 256), (90, 90, 90)))
    out = np.array(crowd_seats.empty(im).convert("RGB")).astype(int)
    assert not crowd_seats.crowded(Image.fromarray(out.astype(np.uint8)))
    seats, aisle = out[20:-20, 8:48].reshape(-1, 3).mean(0), out[100:150, 62:66].reshape(-1, 3).mean(0)
    assert seats[2] > seats[0] + 15 and np.abs(aisle - (200, 170, 110)).max() < 4


def test_kit_colours_main_then_a_different_one(tmp_path):
    im = Image.new("RGB", (256, 256), (20, 30, 120))
    im.paste((240, 240, 240), (0, 0, 256, 60))
    path = tmp_path / "kit.png"
    im.save(path)
    main, second = crowd.kit_colours(str(path))
    assert abs(main[2] - 120) < 16 and min(second) > 200
    assert crowd.kit_colours(str(tmp_path / "none.png")) == []


def test_a_quiet_crowd_reacts_less_and_calms_sooner():
    events = b'<event id="X" additive="0"><home use="1" modifier="1.0" /><away modifier="0.7" /></event>'
    assert crowd.quiet_events(events).count(b'modifier="0.50"') == 1
    assert b'modifier="0.35"' in crowd.quiet_events(events)
    const = (b'<crowdman name="m_rExciteRateDefault" value="0.6"></crowdman>'
             b'<crowdman name="m_rExciteDecay" value="0.03"></crowdman>'
             b'<crowdman name="m_rTurnoverDecayThreshold" value="7.0"></crowdman>'
             b'<ballhistory name="m_rBlowOutBonus" value="-0.1"></ballhistory>')
    out = crowd.quiet_constants(const)
    assert b'"m_rExciteRateDefault" value="0.3"' in out and b'"m_rExciteDecay" value="0.048"' in out
    assert b'value="7.0"' in out and b'value="-0.1"' in out


def test_the_match_data_names_the_scene_only_when_the_crowd_changes(monkeypatch):
    from shared.user_prefs import user_prefs
    monkeypatch.setattr(crowd, "OPTIONS_ENABLED", True)
    monkeypatch.setattr(user_prefs, "expert_mode", True)
    cfg = MatchConfig()
    cfg.stadium = {"stadium_id": 49, "data": {"game_id": 49}}
    cfg.environment = "night"
    assert _crowd(cfg) is None
    cfg.crowd_size, cfg.crowd_neutral = "half", 40
    spec = _crowd(cfg)
    assert sum(spec.pop("shares")) == pytest.approx(0.6)
    assert spec == {"scene": "stadiums/auckland.night", "size": "half", "colours": True, "winter": False,
                    "mood": "normal"}
    cfg.crowd_size, cfg.crowd_neutral, cfg.breath = "full", 100, True          # a cold day: coats
    assert _crowd(cfg)["winter"] and not _crowd(cfg)["colours"]
    monkeypatch.setattr(user_prefs, "expert_mode", False)          # expert mode only
    assert _crowd(cfg) is None
    monkeypatch.setattr(user_prefs, "expert_mode", True)
    monkeypatch.setattr(crowd, "OPTIONS_ENABLED", False)           # switched off: the game's own crowd
    assert _crowd(cfg) is None


def test_a_quiet_crowd_is_deployed_as_loose_sound_files(tmp_path, monkeypatch):
    game = tmp_path / "game"
    game.mkdir()
    for path, xml in ((crowd.SOUND_EVENTS, b'<a modifier="1.0"/>'),
                      (crowd.SOUND_CONSTANTS, b'<c name="m_rExciteDecay" value="0.03"/>')):
        (game / GFP.stadium_game_filename(path)).write_bytes(xml)
    point_config(monkeypatch, game_dir=str(game))
    spec = {"scene": "stadiums/auckland.night", "size": "full", "colours": False, "mood": "quiet"}
    assert GFP._deploy_crowd(spec, {}, str(game), []) == []      # already there: not ours to list
    assert b'modifier="0.50"' in (game / GFP.stadium_game_filename(crowd.SOUND_EVENTS)).read_bytes()


GOB = os.environ.get("R08_DATA_GOB", "/home/thomas/.wine/drive_c/Program Files/EA SPORT/Rugby 08/Data/data.gob")


@pytest.mark.skipif(not os.path.isfile(GOB), reason="the game's data.gob is not here")
def test_half_a_stadium_keeps_about_half_its_crowd(tmp_path, monkeypatch):
    from backend import stadium_scene
    from shared.omodel.olib import parse_o
    monkeypatch.setattr(config, "R08_data_gob_filepath", GOB)
    pack = stadium_scene.stock_pack_path("stadiums/twickenham.day")
    archive = BigArchive.open(pack)
    path = tmp_path / "s.big"
    path.write_bytes(pack_big([(n, archive.read(n)) for n in archive.entries]))
    assert crowd.apply(str(path), "half")
    thin = BigArchive.open(str(path))

    def area(blob):
        total = 0.0
        for m in parse_o(blob):
            if m.shapename.startswith("rw"):
                for a, b, c in m.triangles:
                    p = np.array([m.positions[a], m.positions[b], m.positions[c]])
                    total += np.linalg.norm(np.cross(p[1] - p[0], p[2] - p[0])) / 2
        return total
    before, after = area(archive.read("Stadium.o")), area(thin.read("Stadium.o"))
    assert 0.6 < after / before < 0.85                     # half-empty blocks among the full ones
    assert thin.read("Textures.fsh") != archive.read("Textures.fsh")
    assert not crowd.apply(str(path), "full")


@pytest.mark.skipif(not os.path.isfile(GOB), reason="the game's data.gob is not here")
@pytest.mark.parametrize("scene", ["stadiums/twickenham.day", "stadiums/auckland.night"])
def test_the_ready_made_maps_are_the_drawn_ones(scene, monkeypatch):
    """assets/crowd (tools/make_crowd_maps.py) follows crowd_fans.draw_map."""
    from backend import stadium_scene
    monkeypatch.setattr(config, "R08_data_gob_filepath", GOB)
    archive = BigArchive.open(stadium_scene.stock_pack_path(scene))
    blob = archive.read("Crowd.fsh")
    pictures = {e.name: np.array(e.decode()) for e in Fsh(blob).entries}
    drawn = crowd_fans.draw_map(pictures)
    monkeypatch.setattr(crowd_fans, "draw_map", lambda *_a: pytest.fail("no ready-made map"))
    assert (crowd_fans.seat_map(blob, pictures) == drawn).all()


def test_a_fill_is_shared_between_full_and_half_empty_blocks():
    for fill in (0.05, 0.1, 0.35, 0.6, 0.85, 1.0):
        full, half = crowd.share_out(fill)
        assert abs(full + half * crowd_fans.HALF - fill) < 1e-9 and full >= 0 and half >= 0 and full + half <= 1 + 1e-9
