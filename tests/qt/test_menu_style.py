"""The Rugby 08 menu style (ui/skin.py) on the real main window. The style is
fixed when the program starts, so the tests of the styled window run in a
process of their own, started by test_in_its_own_process."""
import os
import subprocess
import sys

import pytest
from PyQt5.QtCore import QPoint, Qt
from PyQt5.QtGui import QEnterEvent
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from test_screens import SCREENS, _wait, window  # noqa: F401  (fixture)
from ui.theme import STOCK

pytestmark = pytest.mark.qt
styled = pytest.mark.skipif(not STOCK, reason="needs the Rugby 08 style from the start")


@pytest.mark.skipif(STOCK, reason="already in the style")
@pytest.mark.parametrize("file", ["test_menu_style.py", "test_stock_layouts.py", "test_career_screens.py"])
def test_in_its_own_process(tmp_path, file):
    env = dict(os.environ, R08_MENU_STYLE="stock", QT_QPA_PLATFORM="offscreen", R08_GL_FALLBACK_TRIED="1")
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                           f"--basetemp={tmp_path / 'run'}", os.path.join(os.path.dirname(os.path.abspath(__file__)), file)],
                          cwd=os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                          env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=300)
    assert done.returncode == 0, done.stdout[-4000:]
    assert "passed" in done.stdout


@pytest.fixture
def heard(window, qapp, monkeypatch):  # noqa: F811
    """The menu sounds asked for, in order."""
    from ui import skin
    played = []
    monkeypatch.setattr(skin.Sounds, "play", lambda self, event: played.append(event))
    if window._intro is not None:
        window._intro.hide()
    monkeypatch.setattr(window, "_menus_ready", True)
    window.show()
    window.show_main()
    window.activateWindow()
    qapp.setActiveWindow(window)
    qapp.processEvents()
    played.clear()
    yield played
    window.show_main()
    _wait(qapp, lambda: not skin.motion.animating(), 10)


def _key(qapp, key):
    QTest.keyClick(QApplication.focusWidget(), key)
    qapp.processEvents()


@styled
def test_every_screen_opens_over_the_backdrop(window, qapp, heard):  # noqa: F811
    from ui.skin import Backdrop
    assert isinstance(window._backdrop, Backdrop)
    for show, attr in SCREENS:
        getattr(window, show)()
        _wait(qapp, lambda: window.screens.currentWidget() is getattr(window, attr), 10)
        assert not window.grab().isNull()
    window.show_main()


@styled
def test_menu_keys_and_their_sounds(window, qapp, heard):  # noqa: F811
    menu = window.screen_main
    menu._tiles[0].setFocus()
    _key(qapp, Qt.Key_Down)
    assert QApplication.focusWidget() is menu._tiles[1] and heard == ["move"]
    heard.clear()
    menu._tiles[3].setFocus()
    _key(qapp, Qt.Key_Return)
    assert window.screens.currentWidget() is window.screen_settings and heard == ["select"]
    qapp.processEvents()
    window.screen_settings._focus_first_row()
    rows = window.screen_settings._rows[0]
    rows[2].setFocus()                       # Screen Ratio
    heard.clear()
    from shared.user_prefs import user_prefs
    ratio = user_prefs.screen_ratio_label()
    _key(qapp, Qt.Key_Right)
    assert heard == ["change"]
    _key(qapp, Qt.Key_Left)
    assert user_prefs.screen_ratio_label() == ratio
    heard.clear()
    _key(qapp, Qt.Key_Down)
    assert heard == ["move"]
    heard.clear()
    _key(qapp, Qt.Key_Escape)
    assert heard == ["back"]


@styled
def test_mouse_sounds(window, qapp, heard):  # noqa: F811
    tiles = window.screen_main._tiles
    for tile in (tiles[1], tiles[1], tiles[2]):
        qapp.sendEvent(tile, QEnterEvent(QPoint(5, 5), QPoint(5, 5), QPoint(5, 5)))
    assert heard == ["move", "move"]          # the same entry sounds once
    heard.clear()
    QTest.mouseClick(tiles[2], Qt.LeftButton)
    qapp.processEvents()
    assert heard == ["select"] and window.screens.currentWidget() is window.screen_tools


@styled
def test_typing_is_silent(window, qapp, heard):  # noqa: F811
    from PyQt5.QtWidgets import QLineEdit
    box = QLineEdit(window.screen_main)
    box.show()
    box.setFocus()
    qapp.processEvents()
    heard.clear()
    for key in (Qt.Key_X, Qt.Key_Left, Qt.Key_Backspace, Qt.Key_Q):
        QTest.keyClick(box, key)
    qapp.processEvents()
    assert heard == []
    box.deleteLater()


@styled
def test_question_and_match_sounds(window, qapp, heard):  # noqa: F811
    from ui.editor_kit import ConfirmDialog
    dialog = ConfirmDialog(window.screen_main, "Sure?", "", [("OK", "primary", "ok")], lambda _r: None)
    assert heard == ["alert"]
    dialog.choose("ok")
    heard.clear()
    window.screens.show_screen(window.screen_ingame)
    assert heard == ["wipe"]
    QTest.keyClick(window.screen_ingame, Qt.Key_Down)
    qapp.processEvents()
    assert heard == ["wipe"]                  # the keys are the game's
    window.show_main()
    assert heard == ["wipe", "wipe"]


@styled
def test_volume_is_the_games_menu_sounds(monkeypatch):
    from shared.game_profile import game_profile
    from ui.skin import Sounds
    for value, volume in ((0, 0.0), (40, 0.4), (100, 1.0)):
        monkeypatch.setattr(game_profile, "get", lambda key, v=value: v if key == "vol_menu" else None)
        assert Sounds.volume() == volume


@styled
def test_photos_change_with_the_screen(window, qapp, heard, monkeypatch, tmp_path):  # noqa: F811
    from PyQt5.QtGui import QImage
    from ui import skin

    class Game:
        def background_sets(self, category):
            return [1, 2]

        def background(self, category, number, photo):
            if photo == 3:
                return None                   # a set with fewer photos
            path = str(tmp_path / f"{category}_{number}_{photo}.png")
            image = QImage(64, 40, QImage.Format_RGB32)
            image.fill(Qt.white)
            image.save(path)
            return path
    monkeypatch.setattr(skin, "assets", lambda: Game())
    monkeypatch.setattr(skin.motion, "enabled", lambda: False)
    back = window._backdrop
    monkeypatch.setattr(back, "_category", None)
    window.show_match_setup()
    match = back._now
    assert "3_" in os.path.basename(match)[:2]
    dark = back._picture(match).toImage().pixelColor(5, 5).lightness()
    assert dark <= skin.READABLE + 2          # text stays readable over a white photo
    window.show_main()
    assert os.path.basename(back._now).startswith("0_") and back._now.endswith("_1.png")
    for expected in ("_2.png", "_1.png"):
        monkeypatch.setattr(QApplication, "activeWindow", staticmethod(lambda: window))
        back._next_photo()
        assert back._now.endswith(expected)


@styled
def test_without_the_games_files(window, qapp, heard, monkeypatch, tmp_path):  # noqa: F811
    """Black behind the menus, silent, and everything still works."""
    from shared.stock_menu import StockMenu
    from ui import skin
    monkeypatch.setattr(skin, "_assets", StockMenu(str(tmp_path / "a"), str(tmp_path / "b"), str(tmp_path / "c")))
    monkeypatch.setattr(skin, "_pixmaps", {})
    monkeypatch.setattr(skin.motion, "enabled", lambda: False)
    monkeypatch.setattr(window._backdrop, "_category", None)
    window.show_tools()
    window.show_main()
    qapp.processEvents()
    assert window._backdrop._now is None
    assert not window.grab().isNull()


def test_menu_style_is_remembered(tmp_path, monkeypatch):
    import shared.user_prefs as up
    monkeypatch.setattr(up, "_PREFS_FILE", str(tmp_path / "user_prefs.ini"))
    prefs = up.UserPrefs()
    assert prefs.menu_style == "revival"             # the default
    prefs.menu_style = "stock"
    prefs.save()
    assert up.UserPrefs().menu_style == "revival"    # not offered for now
    monkeypatch.setattr(up, "MENU_STYLE_OFFERED", True)
    assert up.UserPrefs().menu_style == "stock"
    prefs.menu_style = "nonsense"
    prefs.save()
    assert up.UserPrefs().menu_style == "revival"


def test_a_page_header_opens_no_window_of_its_own(qapp):
    from ui.broadcast import page_header
    before = set(qapp.topLevelWidgets())
    header = page_header("Settings")
    assert [w for w in qapp.topLevelWidgets() if w not in before and w is not header and w.isVisible()] == []
