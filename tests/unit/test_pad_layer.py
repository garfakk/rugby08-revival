"""Controller Mode (Settings > Controller): off by default. "Pad Layer"
(backend/pad_layer.py): files deployed next to the game only when on, taken
away when off, never somebody else's. "Fix" (backend/controller_fix.py): rows
in the game's controltypes.csv, taken out again when off. The menus' game
order (app/dinput_order.py)."""
import os

import pytest

from backend import pad_layer
from shared import pad_buttons
from shared.config import config


@pytest.fixture
def layer(tmp_path, monkeypatch):
    src = tmp_path / "padlayer"
    src.mkdir()
    (src / "dinput.dll").write_bytes(b"MZ...r08pad.ini...")
    (src / "SDL2.dll").write_bytes(b"MZ sdl")
    game = tmp_path / "game"
    game.mkdir()
    monkeypatch.setattr(config, "pad_layer_directory", str(src), raising=False)
    monkeypatch.setattr(pad_layer, "_ensure_wine_override", lambda: None)
    return src, game


def test_off_by_default():
    from shared.user_prefs import UserPrefs
    prefs = UserPrefs.__new__(UserPrefs)
    UserPrefs.__init__(prefs)
    assert prefs.pad_layer is False and prefs.controller_fix is False
    assert prefs.controller_mode == "off"


def test_old_pad_layer_pref_becomes_layer_mode(tmp_path, monkeypatch):
    from shared import user_prefs as up
    ini = tmp_path / "user_prefs.ini"
    monkeypatch.setattr(up, "_PREFS_FILE", str(ini))
    for text, mode in (("pad_layer = True", "layer"), ("pad_layer = False", "off"),
                       ("controller_mode = fix\npad_layer = True", "fix"), ("controller_mode = bogus", "off")):
        ini.write_text("[prefs]\n" + text + "\n")
        prefs = up.UserPrefs.__new__(up.UserPrefs)
        up.UserPrefs.__init__(prefs)
        prefs._load()
        assert prefs.controller_mode == mode, text


def test_maul_default_follows_lineout_maul_button():
    assert pad_layer.with_maul({}, "rb") == {"maul": "rb"}
    assert pad_layer.with_maul({}, "5") == {"maul": "lb"}
    assert pad_layer.with_maul({}, "none") == {"maul": "none"}
    assert pad_layer.with_maul({}, "select") == {"maul": "back"}
    assert pad_layer.with_maul({"maul": "a"}, "rb") == {"maul": "a"}
    assert pad_layer.with_maul({}, "17") == {}               # unknown: the layer's default (rb)
    assert "maul=rb" in pad_layer.ini_text({})


def test_buttons_round_trip():
    text = pad_buttons.format_buttons({"cross": "x", "square": "a", "start": "start"})
    assert text == "cross=x;square=a"                       # defaults left out
    assert pad_buttons.parse_buttons(text) == {"cross": "x", "square": "a"}
    assert pad_buttons.parse_buttons("cross=zz;bogus=a;;l1") == {}
    assert pad_buttons.button_map({"l1": "none"})["l1"] == "none"


def test_ini_has_every_game_button(layer):
    text = pad_layer.ini_text({"cross": "b"})
    assert "enabled=1" in text and "cross=b" in text
    for key, _label in pad_buttons.GAME_BUTTONS:
        assert f"\n{key}=" in text


def test_deploy_and_remove(layer):
    _src, game = layer
    assert pad_layer.deploy(str(game), True, {"circle": "rb"})
    assert {"dinput.dll", "SDL2.dll", "r08pad.ini"} <= set(os.listdir(game))
    assert "circle=rb" in (game / "r08pad.ini").read_text()
    assert not pad_layer.deploy(str(game), False)
    assert not {"dinput.dll", "SDL2.dll", "r08pad.ini"} & set(os.listdir(game))


def test_foreign_dinput_left_alone(layer):
    _src, game = layer
    (game / "dinput.dll").write_bytes(b"MZ someone else's wrapper")
    (game / "SDL2.dll").write_bytes(b"MZ other sdl")
    assert not pad_layer.deploy(str(game), True)
    pad_layer.remove(str(game))
    assert (game / "dinput.dll").read_bytes() == b"MZ someone else's wrapper"
    assert (game / "SDL2.dll").exists()
    assert not (game / "r08pad.ini").exists()


def test_missing_files_fall_back(layer):
    src, game = layer
    (src / "SDL2.dll").unlink()
    assert not pad_layer.deploy(str(game), True)
    assert not os.listdir(game)


def test_shipped_dll_is_ours():
    shipped = os.path.join(config.mod_src_directory, "assets", "padlayer", "dinput.dll")
    if not os.path.isfile(shipped):
        pytest.skip("pad layer binaries not in this checkout")
    assert pad_layer._is_ours(shipped)


def test_sdl_order_matches_layer():
    from app.sdl_pads import device_key
    keys = [device_key("/dev/input/event3", "0300abc", "Pad B"),
            device_key("XInput#1", "x", "X"),
            device_key("XInput#0", "x", "X"),
            device_key("", "0300abb", "Pad A")]
    assert sorted(keys) == [keys[2], keys[1], keys[3], keys[0]]


# ── Controller Mode "Fix" ────────────────────────────────────────────────────
STOCK_CSV = (
    "Order,Friendly Name,CF,Hardcoded Recognition,Name Pattern 1,Name Pattern 2,Image Tip,Map Buttons,"
    "Buts,Dual,Sqr,Crs,Circ,Tri,L1,R1,L2,R2,Strt,Sel,1,2,3,4,Notes\r\n"
    "0,Default,,,___Default,,GENE,1,,,,,,,,,,,,,,,,,<do not delete>\r\n"
    "0,Keyboard,,DEVICE_CONF_KEYBOARD,___Keyboard,,KEYB,1,,,,,,,,,,,,,,,,,<do not delete>\r\n"
    "1,Controller (XBOX 360 For Window,42,DEVICE_CONF_DUAL,*Controller (XBOX 360 For Window*,,WING,"
    "12,1,10,1,3,4,2,5,6,,,8,7,12,,,Dual Analog\r\n"
    "100,Generic,,,*,,GENE,0,,,,,,,,,,,,,,,,,\r\n"
)


def test_fix_rows_after_the_fixed_rows_and_taken_out_again():
    from backend import controller_fix
    fixed = controller_fix.fixed_text(STOCK_CSV)
    lines = fixed.split("\r\n")
    assert lines[3].startswith("1,Sony DualShock 4") and lines[3].endswith(",R08 Revival")
    assert all(len(l.split(",")) == 25 for l in lines if l.endswith("R08 Revival"))
    assert controller_fix.fixed_text(fixed) == fixed                 # once
    assert controller_fix.stock_text(fixed) == STOCK_CSV


def test_fix_rows_mirror_the_xbox_row():
    """Each button of the Xbox row moved to the button in the same place on a
    PlayStation-order pad (A=1 -> Cross=2, B=2 -> Circle=3, X=3 -> Square=1,
    Y=4 -> Triangle=4, Back=7 -> Share=9, Start=8 -> Options=10)."""
    from backend import controller_fix
    place = {1: 2, 2: 3, 3: 1, 4: 4, 5: 5, 6: 6, 7: 9, 8: 10}
    xbox = [1, 3, 4, 2, 5, 6, 7, 8, 8, 7]                 # Sqr..Sel, L2/R2 at their defaults
    row = controller_fix.fixed_text(STOCK_CSV).split("\r\n")[3].split(",")
    assert [int(v) for v in row[10:20]] == [place[b] for b in xbox]
    assert row[7] == "12" and row[3] == "DEVICE_CONF_DUAL"


def test_fix_deploy(tmp_path):
    from backend import controller_fix
    data = tmp_path / "Data"
    data.mkdir()
    csv = data / "controltypes.csv"
    csv.write_bytes(STOCK_CSV.encode("latin-1"))
    assert controller_fix.deploy(str(tmp_path), True)
    assert b"R08 Revival" in csv.read_bytes()
    assert not controller_fix.deploy(str(tmp_path), False)
    assert csv.read_bytes() == STOCK_CSV.encode("latin-1")
    assert not controller_fix.deploy(str(tmp_path / "nowhere"), True)    # never raises


def test_game_order_match():
    from frontend.app import dinput_order
    game = [(0x045e, 0x028e, "Controller (XBOX 360 For Windows)"), (0x054c, 0x09cc, "Wireless Controller"),
            (0x044f, 0xb66e, "Wheel"), (0x054c, 0x09cc, "Wireless Controller")]
    sdl = [("ds4a", 0x054c, 0x09cc, "PS4 Controller"), ("xbox", 0, 0, "Xbox 360 Controller"),
           ("ds4b", 0x054c, 0x09cc, "PS4 Controller")]
    assert dinput_order.match(game, sdl) == {"ds4a": 1, "ds4b": 3, "xbox": 0}
    assert dinput_order.match([], sdl) == {}


def test_vid_pid():
    from frontend.app import dinput_order
    g = dinput_order._Guid(0x09cc054c, 0, 0, (0, 0, 0x50, 0x49, 0x44, 0x56, 0x49, 0x44))
    assert dinput_order.vid_pid(g) == (0x054c, 0x09cc)
    assert dinput_order.vid_pid(dinput_order._Guid(1, 2, 3, (1,) * 8)) == (0, 0)
