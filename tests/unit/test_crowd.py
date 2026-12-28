"""The crowd of a match (backend/crowd.py): emptier stands, fans in the
teams' colours, a quieter crowd."""
import os
import struct

import numpy as np
import pytest
from PIL import Image

from app.match_data_builder import _crowd
from app.state import MatchConfig
from backend import mod_utils, crowd, crowd_3d, crowd_dxt, crowd_fans, crowd_panels, crowd_seats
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


def _fsh(names):
    """SHPI bytes of 512x128 DXT5 pictures, all the same."""
    px = crowd_dxt.dxt5_whole(_frame())
    head, blobs, table = 16 + 8 * len(names), [], b""
    for name in names:
        table += struct.pack("<4sI", name.encode(), head + sum(map(len, blobs)))
        blobs.append(struct.pack("<I", 0x62 | ((16 + len(px)) << 8)) + struct.pack("<HH", 512, 128) + bytes(8) + px)
    return b"SHPI" + struct.pack("<II", head + sum(map(len, blobs)), len(names)) + b"G264" + table + b"".join(blobs)


def _sheet(data):
    return np.frombuffer(dxt5_decode(data[:1024 * 1024], 1024, 1024), np.uint8).reshape(1024, 1024, 4).astype(int)


RED, BLUE = [(200, 0, 0)], [(0, 0, 200)]
EVERYONE = {"home": 1, "away": 1}


def test_dxt5_encoding_keeps_the_frame():
    a = _frame()
    back = np.frombuffer(dxt5_decode(crowd_dxt.dxt5_whole(a), 512, 128), np.uint8).reshape(128, 512, 4)
    assert (back[..., 3] == a[..., 3]).all()
    inside = (slice(44, 88), slice(104, 128))              # blocks of one colour only
    assert np.abs(back[inside].astype(int) - a[inside].astype(int)).max() <= 4


def test_the_encoder_keeps_a_gradient_and_the_edges():
    y, x = np.mgrid[0:64, 0:64].astype(np.float32)
    sheet = np.stack([x * 4, y * 4, 255 - x * 4, np.where(x < 30, 255, 0)], -1)
    sheet[..., :3] *= sheet[..., 3:] / 255
    back = np.frombuffer(dxt5_decode(crowd_dxt.dxt5(sheet), 64, 64), np.uint8).reshape(64, 64, 4).astype(int)
    assert (back[:, :30, 3] == 255).all() and (back[:, 30:, 3] == 0).all()
    assert np.abs(back[:, :28, :3] - sheet[:, :28, :3]).mean() < 6


@pytest.fixture(scope="module")
def pictures():
    """Three of the 16 sheets of a red against blue match."""
    wear, sprites = crowd_fans.outfits(RED, BLUE), crowd_fans.Sprites(False)
    return {name: crowd_fans.draw(name, sprites, wear) for name in ("lo00", "me01", "hi04")}


def _red_not_blue(version):
    seen = version[..., 3] > 200
    r, b = version[..., 0][seen], version[..., 2][seen]
    return (r > b + 70).mean(), (b > r + 70).mean()


def test_each_side_wears_its_own_colours_in_every_picture(pictures):
    for name, versions in pictures.items():
        assert len(versions) == crowd_fans.VERSIONS
        for (side, _half), version in zip(crowd_fans.versions(True), versions):
            red, blue = _red_not_blue(version)
            mine, theirs = (red, blue) if side == "home" else (blue, red)
            assert mine > 0.15 and theirs < 0.12, (name, side)      # some wear blue jeans


def test_the_rows_are_full_and_the_half_empty_blocks_have_gaps(pictures):
    shares = [(v[176:, :, 3] > 128).mean() for v in pictures["lo00"]]
    assert min(shares[:2]) > 0.8 and all(0.35 < half / full < 0.85 for full, half in zip(shares, shares[2:]))
    for version, (_side, half) in enumerate(crowd_fans.versions(True)):
        rows = crowd_fans.seating(version, True, EVERYONE)
        assert all((4 <= row.count(None) <= 14) if half else None not in row for row in rows)


def test_a_picture_goes_on_round_its_sides(pictures):
    """Panels start at any seat: the sheet's left edge follows its right one."""
    for version in pictures["hi04"][:2]:
        seam = np.abs(version[:, 0] - version[:, -1]).mean()
        assert seam < 3 * np.abs(version[:, 1:] - version[:, :-1]).mean() + 4


def test_a_winter_crowd_wears_coats():
    summer, winter = (crowd_fans.outfits(RED, BLUE, w) for w in (False, True))
    for worn, side in enumerate(crowd_fans.SETS):
        coats = [sum(one[0] in crowd_fans.COATS for one in s[worn]) for s in (summer, winter)]
        assert coats[0] <= 2 and coats[1] >= (10 if side else 30)
        if side:
            assert all(one[2] == (RED if side == "home" else BLUE)[0] for one in winter[worn])


def test_supporters_are_not_all_dressed_alike():
    wear = crowd_fans.outfits([(200, 0, 0), (20, 20, 120)], BLUE)
    home = [one for worn, side in enumerate(crowd_fans.SETS) if side == "home" for one in wear[worn]]
    assert len(home) == 90 and len({(one[0], one[1]) for one in home}) > 60
    red = [one for one in home if one[0][0] > one[0][2] + 60]
    assert 0.5 < len(red) / len(home) < 0.95
    assert len({one[3] for one in home}) == len(crowd_fans.SKINS)


def test_the_share_of_supporters_and_who_holds_a_scarf_up():
    rng, people = np.random.default_rng(1), np.arange(3000) % crowd_fans.PEOPLE
    sets = crowd_fans.choose("home", 0.4, people, rng)
    fans = np.array([crowd_fans.SETS[k] == "home" for k in sets])
    assert set(np.array(crowd_fans.SETS)[sets]) == {"home", ""} and fans[np.isin(people, crowd_fans.SCARVES)].all()
    assert fans[~np.isin(people, crowd_fans.SCARVES)].mean() == pytest.approx(0.4, abs=0.04)
    assert not any(crowd_fans.SETS[k] for k in crowd_fans.choose("away", 0, people, rng))


@pytest.mark.parametrize("calm", [False, True])
def test_the_game_pictures_become_sheets_with_their_smaller_copies(monkeypatch, calm):
    blob = _fsh(list(crowd_fans.NAMES) + ["other"[:4]])
    monkeypatch.setattr(crowd_fans, "draw", lambda *_a: [np.zeros((256, 1024, 4), np.float32)] * 4)
    out, _light = crowd.paint_crowd(blob, crowd_fans.outfits(RED, BLUE), None, calm=calm)
    assert len(out) < 6 << 20         # 22 MB filled the game's memory: Paris v Harlequins at the Stade de France crashed
    entries = {e.name: e for e in Fsh(out).entries}
    assert len(entries) == 17 and (entries["othe"].w, entries["othe"].h) == (512, 128)
    for k, name in enumerate(crowd_fans.NAMES):
        e = entries[name]
        assert (e.code, e.w, e.h) == (0x62, 512, 512)
        assert out[e.pixofs - 1] >> 4 == crowd_fans.LEVELS
        assert out[e.pixofs:e.pixofs + 16] == bytes(8) + crowd_fans.MARK + struct.pack("<I", k)


def test_the_sheets_keep_the_block_the_game_keeps_its_texture_in(monkeypatch):
    """Without it the game uploads the four sheets again every frame."""
    tail = struct.pack("<IHHII", 0x69 | 80 << 8, 64, 16, 0, 0) + b"EAGL64 metal bin attachment".ljust(64, b"\0") + b"\x70" + bytes(15)
    plain = _fsh(crowd_fans.NAMES)
    game = [(t, struct.pack("<I", 0x62 | len(b) << 8) + b[4:] + tail) for t, b in mod_utils.fsh_entries(plain)]
    monkeypatch.setattr(crowd_fans, "draw", lambda *_a: [np.zeros((256, 1024, 4), np.float32)] * 4)
    out, _light = crowd.paint_crowd(mod_utils.build_fsh(b"G359", game), crowd_fans.outfits(RED, BLUE), None)
    for _tag, block in mod_utils.fsh_entries(out):
        at = struct.unpack_from("<I", block)[0] >> 8
        assert struct.unpack_from("<HH", block, 4) == (512, 512) and block[at:] == tail


def test_another_set_of_pictures_is_left_alone():
    assert crowd.paint_crowd(_fsh(["fr00", "fr01"]), {}, None)[0] is None


# ── the panels ──────────────────────────────────────────────────────────────

class _Mesh:
    """Crowd panels `widths` long side by side, facing the pitch, `picture`
    seats of the game's picture on each."""
    stride, vertex_offset, shapename = 24, 0, "rwh0"

    def __init__(self, widths, listed=False, picture=None):
        self.positions, self.indices, blob, x, u = [], [], b"", 0.0, 0.0
        for k, width in enumerate(widths):
            seats = picture or round(width / 36.7)      # the game's, 15 a picture
            corners = [(x, 0, 5000, u, 1), (x, 130, 5060, u, 0), (x + width, 0, 5000, u + seats / 15, 1),
                       (x + width, 130, 5060, u + seats / 15, 0)]
            for a, b, c, s, t in corners:
                self.positions.append((a, b, c))
                blob += struct.pack("<3fI2f", a, b, c, 0xFF808080, s, t)
            n = 4 * k
            if listed:
                self.indices += [n, n + 1, n + 2, n + 2, n + 1, n + 3]
            else:                                           # a strip, joined by flat triangles
                self.indices += ([self.indices[-1], n] if k else []) + [n, n + 1, n + 2, n + 3]
            x, u = x + width, u + seats / 15
        self.blob = blob
        self.colors = [0xFF808080] * len(self.positions)
        s = self.indices
        self.triangles = [t for t in zip(s, s[1:], s[2:]) if len(set(t)) == 3]


def _seat_widths(mesh, data, blocks):
    uv = np.frombuffer(data, "<f4").reshape(-1, 6)[:, 4:]
    out = []
    for b in blocks:
        for _m, ids, _t, _e in b.quads:
            pos = np.array([mesh.positions[i] for i in ids])
            out.append(np.ptp(pos[:, 0]) / (np.ptp(uv[ids, 0]) * crowd_panels.SEATS))
            assert np.ptp(uv[ids, 1]) == pytest.approx((1 - 2 * crowd_fans.INSET) / 4, abs=1e-5)
    return out


@pytest.mark.parametrize("listed", [False, True])
def test_long_and_short_panels_have_people_of_the_same_size(listed):
    """Panels of 2 seats and of 80: nobody is squashed (the 1500 units
    limit of old left the long ones with the four versions in one)."""
    mesh = _Mesh([75, 2900, 550, 110, 1600], listed)
    blocks = crowd_panels.blocks(mesh.blob, [mesh])
    assert sum(len(b.quads) for b in blocks) == 5
    data, seated = crowd.seat_crowd(mesh.blob, blocks, 1.0, 0.2)
    assert len(seated) == len(blocks) and all(26 < w < 38 for w in _seat_widths(mesh, data, blocks))


def test_people_drawn_too_wide_or_too_thin_are_put_right():
    mesh = _Mesh([550, 550], picture=9)
    blocks = crowd_panels.blocks(mesh.blob, [mesh])
    data, _seated = crowd.seat_crowd(mesh.blob, blocks, 1.0)
    assert all(26 < w < 38 for w in _seat_widths(mesh, data, blocks))


def test_a_far_emptier_ground_loses_blocks():
    mesh = _Mesh([1100] * 40)
    blocks = crowd_panels.blocks(mesh.blob, [mesh])
    data, seated = crowd.seat_crowd(mesh.blob, blocks, 0.25)
    assert 0.3 < len(seated) / len(blocks) < 0.7
    pos = np.frombuffer(data, "<f4").reshape(-1, 6)[:, :3].reshape(-1, 4, 3)
    assert (np.ptp(pos[:, :, 0], 1) == 0).sum() == len(blocks) - len(seated)


# ── the 3D crowd ────────────────────────────────────────────────────────────

def _read_3d(data):
    assert data[:4] == crowd_3d.MAGIC
    head = struct.unpack_from("<14I", data, 4)
    people, pictures, bones, details, sets, w, h, levels, sw, sh, small, meshes, blocks, seats = head
    assert sets == len(crowd_fans.SETS) and sets * people <= sw // crowd_3d.SMALL_W * sh // pictures // crowd_3d.SMALL_H
    at = 60 + sum((w >> k) * (h >> k) // 2 for k in range(levels + 1)) + people * pictures * bones * 48
    at += sum((sw >> k) * (sh >> k) for k in range(small + 1))
    for _ in range(people * details):
        n, m = struct.unpack_from("<2I", data, at)
        v = np.frombuffer(data, "<f4", n * 8, at + 8).reshape(n, 8)
        x = np.frombuffer(data, "<u2", m, at + 8 + n * 32)
        assert x.max() < n and m % 3 == 0 and n * 24 < 65536                 # 24 in one draw
        assert (v[:, 3:5] < bones).all() and (v[:, 5] >= 0).all() and (v[:, 5] <= 1).all()
        assert (v[:, 6:] >= 0).all() and (v[:, 6] <= 1).all() and (v[:, 7] <= 1 / sets).all()
        at += 8 + n * 32 + (m * 2 + 3) // 4 * 4
    parts = [np.frombuffer(data, "<u4", meshes * 13, at).reshape(-1, 13)]
    at += meshes * 52
    parts.append(np.frombuffer(data, np.dtype([("f", "<f4", 8), ("n", "<u4", 2)]), blocks, at))
    at += blocks * 40
    parts.append(np.frombuffer(data, np.dtype([("at", "<f4", 3), ("who", "u1", 4)]), seats, at))
    assert at + seats * 16 == len(data)
    return parts


@pytest.fixture
def no_textures(monkeypatch):
    """The 3D file without its pictures (seconds to paint)."""
    monkeypatch.setattr(crowd_3d, "texture", lambda *_a: bytes(sum((4096 >> k) ** 2 // 2 for k in range(5))))
    monkeypatch.setattr(crowd_3d, "small_pictures", lambda *_a: (bytes(sum((4096 >> k) * (2048 >> k) for k in range(4))), 2048))


@pytest.mark.parametrize("winter", [False, True])
def test_everyone_has_a_seat_in_3d(no_textures, winter):
    mesh = _Mesh([1100] * 6)
    blocks = crowd_panels.blocks(mesh.blob, [mesh])
    data, seated = crowd.seat_crowd(mesh.blob, blocks, 1.0, 0.5)
    wear = crowd_fans.outfits(RED, BLUE, winter)
    meshes, found, seats = _read_3d(crowd_3d.build([mesh], data, seated, wear, EVERYONE, winter))
    assert meshes[0][:4].tolist() == [24, len(mesh.indices), 0, len(blocks)]
    assert len(seats) == 2 * sum(b.seats for b in blocks) == found["n"][:, 1].sum()
    assert (found["f"][:, 5] == -1).all()                                    # they look at the pitch
    assert {crowd_fans.SETS[k] for k in seats["who"][:, 1]} == {"home", "away"}
    front = seats["who"][:, 3] >> 7 == 1
    assert (seats["at"][:, 2] == np.where(front, 5022, 5052)).all() and front.mean() == 0.5
    assert (seats["at"][:, 1] == np.where(front, *crowd_fans.LIFT)).all()
    assert 0.5 < found["f"][:, 6].min() and found["f"][:, 6].max() < 0.65        # a person of 1.7 m: a player's 100 units
    assert (seats["at"][:, 0] > 0).all() and (seats["at"][:, 0] < 6600).all()
    for row in (front, ~front):                                              # nobody next to himself
        order = seats["who"][row][np.argsort(seats["at"][row][:, 0])]
        assert (order[1:, 0] != order[:-1, 0]).all()
        assert len({tuple(w[:2]) for w in order}) > 0.5 * len(order)


def test_the_3d_visitors_sit_in_the_visitors_blocks(no_textures):
    mesh = _Mesh([1100] * 10)
    blocks = crowd_panels.blocks(mesh.blob, [mesh])
    data, seated = crowd.seat_crowd(mesh.blob, blocks, 0.6, 0.3)
    _m, found, seats = _read_3d(crowd_3d.build([mesh], data, seated, crowd_fans.outfits(RED, BLUE),
                                               {"home": 0.8, "away": 0.8}))
    side = {tuple(np.float32(b.centre)): v for b, v in seated}
    for (f, (first, n)) in zip(found["f"], found["n"].tolist()):
        whose, half = side[tuple(f[:3])]
        sets = {crowd_fans.SETS[k] for k in seats["who"][first:first + n, 1]}
        assert whose in sets and sets <= {whose, ""}


def test_the_small_pictures_are_everybody_in_every_picture():
    data, tall = crowd_3d.small_pictures(crowd_fans.outfits(RED, BLUE), False, 1.0)
    assert len(data) == sum((4096 >> k) * (tall >> k) for k in range(4))
    a = np.frombuffer(dxt5_decode(data[:4096 * tall], 4096, tall), np.uint8).reshape(tall, 4096, 4).astype(int)
    step = tall // 16
    seen = (a[..., 3] > 128).reshape(16, step, 4096).mean((1, 2))
    assert (seen > 0.15).all()
    red = [_red_not_blue(a[:, crowd_3d._small_cell(p, 0)[0]:][:64, :32])[0] for p in range(12)]
    blue = [_red_not_blue(a[y:y + 64, x:x + 32])[1] for x, y in (crowd_3d._small_cell(p, 3) for p in range(12))]
    assert np.mean(red) > 0.2 and np.mean(blue) > 0.2


# ── flags ───────────────────────────────────────────────────────────────────

def _flags(data):
    n = struct.unpack_from("<I", data)[0]
    f = np.frombuffer(data, np.dtype([("at", "<f4", 3), ("whose", "<u4"), ("light", "<f4", 4)]), n, 16)
    m = struct.unpack_from("<I", data, 16 + 32 * n)[0]
    assert len(data) == 32 + 32 * n + 16 * m
    return f, np.frombuffer(data, "<f4", 4 * m, 32 + 32 * n).reshape(-1, 4)


def _stock_flags(n=5, flashes=7):
    """Flags of another ground: none over a seat."""
    return (struct.pack("<I12x", n) + struct.pack("<3fI4f", 9, 9, 9, 1, 1, .5, .5, .5) * n
            + struct.pack("<I12x", flashes) + struct.pack("<4f", 9, 9, 9, 1) * flashes)


def test_each_side_waves_its_flags_over_its_own_seats():
    mesh = _Mesh([1100] * 40)
    blocks = crowd_panels.blocks(mesh.blob, [mesh])
    _data, seated = crowd.seat_crowd(mesh.blob, blocks, 1.0, 0.3)
    flags, flashes = _flags(crowd.plant_flags(_stock_flags(), seated, {"home": 0.9, "away": 0.9}))
    assert len(flashes) == 7 and set(flags["whose"]) == {1, 2} and (flags["whose"] == 1).sum() >= crowd.FEWEST
    centres = np.array([b.centre for b, _v in seated])
    for f in flags:
        spot = f["at"] * crowd.METRE
        near = np.linalg.norm(centres - spot, axis=1).argmin()
        assert np.linalg.norm(centres[near] - spot) < 700 and 40 < spot[1] < 100
        assert f["whose"] == crowd.FLAG_TYPES[seated[near][1][0]]


def test_a_big_ground_keeps_to_the_flags_the_game_can_draw():
    mesh = _Mesh([1100] * 1200)
    _data, seated = crowd.seat_crowd(mesh.blob, crowd_panels.blocks(mesh.blob, [mesh]), 1.0, 0.2)
    flags, _flashes = _flags(crowd.plant_flags(_stock_flags(), seated, {"home": 0.9, "away": 0.9}))
    assert 110 <= len(flags) <= crowd.MOST and 0.1 < (flags["whose"] == 2).mean() < 0.3


def test_no_supporters_no_flags():
    mesh = _Mesh([1100] * 10)
    _data, seated = crowd.seat_crowd(mesh.blob, crowd_panels.blocks(mesh.blob, [mesh]), 1.0, 0.0)
    flags, _flashes = _flags(crowd.plant_flags(_stock_flags(), seated, {"home": 0.0, "away": 0.0}))
    assert len(flags) == 0


def test_the_neutral_share():
    for neutral in crowd.NEUTRALS:
        home, away = crowd.fan_shares(neutral)
        assert home + away == pytest.approx(1 - neutral / 100) and home >= away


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


def test_the_match_data_of_each_kind_of_crowd(monkeypatch):
    from shared.user_prefs import user_prefs
    monkeypatch.setattr(crowd, "OPTIONS_ENABLED", True)
    monkeypatch.setattr(user_prefs, "expert_mode", True)
    monkeypatch.setattr(user_prefs, "crowd", "2d")
    cfg = MatchConfig()
    cfg.stadium = {"stadium_id": 49, "data": {"game_id": 49}}
    cfg.environment = "night"
    cfg.crowd_size, cfg.crowd_neutral = "half", 50
    spec = _crowd(cfg)
    assert sum(spec.pop("shares")) == pytest.approx(0.5)
    assert spec == {"scene": "stadiums/auckland.night", "size": "half", "colours": True, "winter": False,
                    "mood": "normal", "near": False}
    cfg.breath = True                                              # a cold day: coats
    assert _crowd(cfg)["winter"]
    monkeypatch.setattr(user_prefs, "expert_mode", False)          # the choices are expert mode's
    spec = _crowd(cfg)
    assert spec["size"] == "full" and sum(spec["shares"]) == pytest.approx(0.75) and not spec["near"]
    monkeypatch.setattr(user_prefs, "crowd", "3d")
    assert _crowd(cfg) == {**spec, "near": True}
    monkeypatch.setattr(user_prefs, "crowd", "stock")              # the game's own: nothing of it is touched
    assert _crowd(cfg) is None
    cfg.crowd_fill, cfg.crowd_fans = 0.4, (0.5, 0.1)               # nor in a career
    assert _crowd(cfg) is None
    monkeypatch.setattr(user_prefs, "crowd", "2d")
    assert _crowd(cfg)["fill"] == 0.4 and _crowd(cfg)["shares"] == (0.5, 0.1)
    cfg.crowd_fill, cfg.crowd_mood = None, "quiet"
    monkeypatch.setattr(user_prefs, "crowd", "stock")
    monkeypatch.setattr(user_prefs, "expert_mode", True)           # but for how loud it is
    assert _crowd(cfg) == {"scene": "stadiums/auckland.night", "stock": True, "mood": "quiet"}


def test_a_quiet_crowd_is_deployed_as_loose_sound_files(tmp_path, monkeypatch):
    game = tmp_path / "game"
    game.mkdir()
    for path, xml in ((crowd.SOUND_EVENTS, b'<a modifier="1.0"/>'),
                      (crowd.SOUND_CONSTANTS, b'<c name="m_rExciteDecay" value="0.03"/>')):
        (game / GFP.stadium_game_filename(path)).write_bytes(xml)
    point_config(monkeypatch, game_dir=str(game))
    spec = {"scene": "stadiums/auckland.night", "stock": True, "mood": "quiet"}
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


def test_a_fill_is_shared_between_full_and_half_empty_blocks():
    for fill in (0.05, 0.1, 0.35, 0.6, 0.85, 1.0):
        full, half = crowd.share_out(fill)
        assert abs(full + half * crowd_fans.HALF - fill) < 1e-9 and full >= 0 and half >= 0 and full + half <= 1 + 1e-9


def test_the_crowd_is_never_still():
    """Some supporters stay on their feet, the others move in their seats."""
    lows = [n for n in crowd_fans.NAMES if n[:2] == "lo"]
    for person in range(crowd_fans.PEOPLE):
        poses = [crowd_fans.pose_of(n, person) for n in lows]
        assert len(set(poses)) == len(lows)
        assert {p[:2] for p in poses} == {"hi" if person in crowd_fans.STANDING else "lo"}
        assert crowd_fans.pose_of("me02", person) in ("hi9", "lo1")
