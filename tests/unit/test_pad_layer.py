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
    assert lines[3].startswith("1,XBOX 360 style pad") and lines[3].endswith(",R08 Revival")
    assert lines[-3].startswith("1,Any other pad,42,,*,") and lines[-2].startswith("100,Generic")
    assert all(len(l.split(",")) == 25 for l in lines if l.endswith("R08 Revival"))
    assert controller_fix.fixed_text(fixed) == fixed                 # once
    assert controller_fix.stock_text(fixed) == STOCK_CSV


def _buttons(row):
    """Sqr..Sel of a controltypes.csv row by the game button each sets."""
    names = ("cross", "square", "triangle", "circle", "l1", "r1", "l2", "r2", "start", "select")
    return dict(zip(names, row.split(",")[10:20]))


def test_fix_rows_set_the_right_buttons():
    """Same places on every pad, checked in the game's own parser and mapper."""
    from backend import controller_fix
    xbox, *playstation = [controller_fix._row(*r) for r in controller_fix.ROWS]
    stock = STOCK_CSV.split("\r\n")[3]
    assert _buttons(xbox) == _buttons(stock)
    assert "XBOX 360" in xbox.split(",")[1]                 # the game then reads the triggers on Z
    for row in playstation:
        assert "XBOX 360" not in row.split(",")[1]
        assert _buttons(row) == {"cross": "2", "square": "1", "triangle": "4", "circle": "3", "l1": "5",
                                 "r1": "6", "l2": "7", "r2": "8", "start": "10", "select": "9"}
    for row in (xbox, *playstation):
        assert row.split(",")[7] == "12" and row.split(",")[3] == "DEVICE_CONF_DUAL"


def test_layer_row_and_ini_agree():
    """What the player assigns reaches that game button: r08pad.ini puts pad
    buttons on the virtual pad's DirectInput buttons (order in the layer's
    README), the csv row (L3 / R3: always 9 / 10) puts those on the game's."""
    from backend import controller_fix
    proxy = ("cross", "square", "triangle", "circle", "l1", "r2", "r1", "start", "l2", "select", "l3", "r3")
    wanted = {**pad_buttons.button_map({"l2": "paddle1", "select": "touchpad"}), "l3": "ls", "r3": "rs"}
    ini = dict(l.split("=") for l in pad_layer.ini_text({"l2": "paddle1", "select": "touchpad"})
               .split("[buttons]")[1].split())
    game = {**_buttons(controller_fix._row(*controller_fix.LAYER_ROWS[0])), "l3": "9", "r3": "10"}
    assert {g: ini[proxy[int(n) - 1]] for g, n in game.items()} == {g: wanted[g] for g in game}
    assert ini["maul"] == wanted["maul"]


def test_fix_deploy(tmp_path):
    from backend import controller_fix
    data = tmp_path / "Data"
    data.mkdir()
    csv = data / "controltypes.csv"
    csv.write_bytes(STOCK_CSV.encode("latin-1"))
    assert controller_fix.deploy(str(tmp_path), "fix")
    assert b"Xbox One" in csv.read_bytes()
    assert controller_fix.deploy(str(tmp_path), "layer")
    assert b"Xbox One" not in csv.read_bytes()
    assert b"R08 Revival" in csv.read_bytes()
    assert not controller_fix.deploy(str(tmp_path), "off")
    assert csv.read_bytes() == STOCK_CSV.encode("latin-1")
    assert not controller_fix.deploy(str(tmp_path / "nowhere"), "fix")    # never raises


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


def test_only_joysticks_get_a_pad_number():
    from frontend.app import dinput_order
    assert dinput_order.is_pad(0x10104, "Wireless Controller")
    assert not any(dinput_order.is_pad(t, "HID part") for t in (0x10001, 0x202, 0x403))
    assert not dinput_order.is_pad(4, "Some Gaming Keyboard")
