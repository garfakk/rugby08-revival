"""Controller Fix (backend/pad_layer.py): off by default, files deployed next
to the game only when on, taken away when off, never somebody else's."""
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
    assert prefs.pad_layer is False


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
