"""Every menu used with a gamepad alone: each test presses pad buttons (through
GamepadNavigator, as the real poll does) and never touches the mouse."""
import shutil

import pytest
from PyQt5 import sip
from PyQt5.QtCore import QTimer
from PyQt5.QtGui import QImage
from PyQt5.QtWidgets import (QAbstractButton, QAbstractSlider, QApplication, QLineEdit, QScrollArea, QScrollBar,
                             QWidget)

import app.gamepad as gp
from conftest import point_config
from test_screens import FIXTURE_DATA, SCREENS, _wait
from ui.theme import STOCK

pytestmark = pytest.mark.qt


class Pad:
    """Presses buttons one after the other: pad("down down a")."""

    def __init__(self, window):
        class Idle:
            def pads(self):
                return {}
        from ui.pad_keyboard import PadKeyboard
        self.nav = gp.GamepadNavigator(Idle(), fallback=window.screens.currentWidget, parent=window)
        self.nav._timer.stop()
        self.keyboard = self.nav.keyboard = PadKeyboard(window)
        self._t = 0

    def __call__(self, names):
        for name in names.split():
            self._t += 1
            self.nav.feed_pads({0: {name}}, self._t)
            self.nav.feed_pads({0: set()}, self._t + 0.05)
            _pump()

    def to(self, test, limit=150):
        """RT until the focus is on a widget `test` accepts."""
        for _ in range(limit):
            w = QApplication.focusWidget()
            if w is not None and test(w):
                return w
            self("rt")
        raise AssertionError("not reached with RT")

    def to_text(self, text):
        return self.to(lambda w: isinstance(w, QAbstractButton) and text in w.text())

    def type(self, text):
        kb = self.keyboard
        assert kb.isVisible()
        for ch in text:
            row, col = next((r, c) for r, line in enumerate(kb._keys()) for c, (k, _l) in enumerate(line) if k == ch)
            while kb._row != row:
                self("down")
            while kb._col != col:
                self("right")
            self("a")


def _pump(n=4):
    for _ in range(n):
        QApplication.instance().processEvents()


@pytest.fixture(scope="module")
def window(qapp, tmp_path_factory):
    data = str(tmp_path_factory.mktemp("pad") / "data")
    shutil.copytree(FIXTURE_DATA, data)
    mp = pytest.MonkeyPatch()
    point_config(mp, data_dir=data)
    from main import MainWindow
    from shared.user_prefs import user_prefs
    mp.setattr(user_prefs, "animations", False)
    mp.setattr(user_prefs, "save", lambda *a, **k: None)
    mp.setattr(MainWindow, "_start_gamepads", lambda self: None)
    w = MainWindow()
    _wait(qapp, lambda: w._boot_done)
    if w._intro:
        w._intro.hide()
        w._on_intro_finished()
    w.showNormal()
    w.resize(1280, 720)
    w.activateWindow()
    _pump(20)
    yield w
    w._menus_ready = True
    w.close()
    w.deleteLater()
    qapp.processEvents()
    mp.undo()


@pytest.fixture
def pad(window):
    p = Pad(window)
    yield p
    p.keyboard.close_keyboard()
    QApplication.instance().removeEventFilter(p.keyboard)
    p.keyboard.deleteLater()


def _open(window, show, attr):
    from ui.editor_kit import TabStrip
    window.activateWindow()
    window.show_main()
    getattr(window, show)()
    screen = getattr(window, attr)
    for strip in screen.findChildren(TabStrip)[:1]:
        strip.set_index(0)
    _pump(20)
    return screen


def _round(pad, limit=200):
    """The widgets RT goes through until it comes round."""
    seen = []
    for _ in range(limit):
        pad("rt")
        w = QApplication.focusWidget()
        if w in seen:
            break
        seen.append(w)
    return [w for w in seen if w is not None and not sip.isdeleted(w)]


def _image(w):
    return w.grab().toImage().convertToFormat(QImage.Format_RGB32)


@pytest.mark.parametrize("show,attr", [s for s in SCREENS if s[0] != "show_about"])
def test_every_button_is_reached_and_shows_it(window, pad, show, attr):
    from ui.editor_kit import TabStrip
    screen = _open(window, show, attr)
    strips = [t for t in screen.findChildren(TabStrip) if t.isVisible()]
    for i in range(len(strips[0].titles) if strips else 1):
        if strips:
            strips[0].set_index(i)
            _pump()
        reached = _round(pad)
        assert reached
        assert not QApplication.focusWidget().visibleRegion().isEmpty()         # scrolled into view
        missed = [b.text() for b in screen.findChildren(QAbstractButton)
                  if b.isVisible() and b.isEnabled() and b.text() and "BACK" not in b.text()    # B
                  and not any(w is b or w.isAncestorOf(b) or b.isAncestorOf(w) for w in reached)]
        assert not missed, f"tab {i}"
        if strips:
            strips[0].set_index(0)      # its frame is on the current tab, which a wide font can push off the strip
            _pump()
        for kind in {type(w): w for w in reached if not sip.isdeleted(w) and w.isVisible()
                     and w is not screen and not isinstance(w, QScrollArea)}.values():      # an empty page: it scrolls
            screen.setFocus()
            _pump()
            before = _image(kind)
            kind.setFocus()
            _pump()
            assert _image(kind) != before, f"nothing shows the focus on {type(kind).__name__}"


@pytest.mark.skipif(STOCK, reason="the Rugby 08 style has its own layout (test_stock_layouts.py)")
def test_quick_match_columns_and_advanced_panel(window, pad):
    screen = _open(window, "show_match_setup", "screen_match_setup")
    pad.to_text("ADVANCED")
    button = QApplication.focusWidget()
    pad("a")
    _pump()
    panel = next(w for w in screen.findChildren(QWidget, "advancedPanel"))
    for keys in ("down down", "left", "rt rt", "up"):
        pad(keys)
        assert panel.isAncestorOf(QApplication.focusWidget())       # never behind the panel
    pad("b")
    assert QApplication.focusWidget() is button and not panel.isVisible()
    pad("lb")                                                       # the home side, past value rows
    assert QApplication.focusWidget().mapTo(window, QApplication.focusWidget().rect().center()).x() < 470


def test_typing_and_saving_a_team(window, pad):
    from ui.editor_kit import TextField
    screen = _open(window, "show_team_editor", "screen_team_editor")
    field = pad.to(lambda w: isinstance(w, TextField))
    pad("a")
    assert pad.keyboard.isVisible()
    pad.type("ab")
    pad("lt")
    pad.type("C")
    pad("x y start")                                                # delete, space, done
    assert not pad.keyboard.isVisible()
    assert not field.is_editing() and field.value().strip() == "ab" and QApplication.focusWidget() is field
    pad("a b")                                                      # cancelled: the name stays
    assert not pad.keyboard.isVisible() and field.value().strip() == "ab"
    assert screen.shell.footer.save_btn.isEnabled()
    pad("start")
    _pump(10)
    assert not screen.shell.footer.save_btn.isEnabled()


def test_enter_in_a_text_field_ends_the_edit(qapp):
    from PyQt5.QtCore import Qt
    from PyQt5.QtTest import QTest
    from ui.editor_kit import TextField
    from ui.form import TextRow
    for f in (TextField("name"), TextRow("name")):
        f.resize(300, 40)
        f.show()
        f.setFocus()
        QTest.keyClick(f, Qt.Key_Return)
        assert f.is_editing()
        f._edit.setText("x")
        QTest.keyClick(f._edit, Qt.Key_Return)
        assert not f.is_editing()
        f.close()


def test_file_browser_by_pad(window, pad, tmp_path):
    from ui.file_dialog import FileDialog, PadFileBrowser
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "kit.png").write_bytes(b"x")
    (tmp_path / "sub" / "notes.txt").write_bytes(b"x")
    _open(window, "show_tools", "screen_tools")
    pad("down")
    before = QApplication.focusWidget()
    asked = []

    def press(keys):
        def go():
            browser = next(b for b in window.findChildren(PadFileBrowser) if b.isVisible())
            QTimer.singleShot(3000, lambda: sip.isdeleted(browser) or browser._finish(None))    # never hangs
            asked.append([it[1] for it in browser.list._items])
            pad(keys)
        return go
    QTimer.singleShot(30, press("down a down a"))                   # the folder, then the picture
    path, _f = FileDialog.getOpenFileName(window, "Picture", str(tmp_path), "Images (*.png)")
    assert path == str(tmp_path / "sub" / "kit.png")
    assert QApplication.focusWidget() is before
    QTimer.singleShot(30, press("b"))
    assert FileDialog.getOpenFileName(window, "Picture", str(tmp_path / "sub"), "Images (*.png)")[0] == ""
    assert asked == [["..", "sub"], ["..", "kit.png"]]              # only what fits the filter
    QTimer.singleShot(30, press("a"))
    assert FileDialog.getExistingDirectory(window, "Folder", str(tmp_path)) == str(tmp_path)
    shown = []

    def filter_then_back():
        for keys in ("x a", "b", "b b"):                            # B: the keyboard, the filter, the browser
            shown.append(pad.keyboard.isVisible())
            pad(keys)
        QTimer.singleShot(3000, lambda: [b._finish(None) for b in window.findChildren(PadFileBrowser)
                                         if not sip.isdeleted(b) and b.isVisible()])
    QTimer.singleShot(30, filter_then_back)
    assert FileDialog.getOpenFileName(window, "Picture", str(tmp_path), "Images (*.png)")[0] == ""
    assert shown == [False, True, False]
    assert not any(b.isVisible() for b in window.findChildren(PadFileBrowser))


def _panel_controls(nav):
    return [w for w in nav.controls() if not isinstance(w, QScrollBar)]


def test_head_picker_by_pad(window, pad):
    from ui.editor_kit import TabStrip
    from ui.face_picker import FacePicker, _FaceCell
    screen = _open(window, "show_player_editor", "screen_player_editor")
    pad.to(lambda w: isinstance(w, TabStrip) and len(w.titles) > 2)
    pad("right right")
    button = pad.to_text("CHOOSE HEAD")
    pad("a")
    _pump(10)
    picker = screen.findChild(FacePicker)
    assert isinstance(QApplication.focusWidget(), _FaceCell)        # not the search box and its keyboard
    picked = []
    picker.picked.connect(picked.append)
    pad("a")
    assert len(picked) == 1 and picker.isVisible()
    pad("x")
    assert isinstance(QApplication.focusWidget(), QLineEdit) and pad.keyboard.isVisible()
    pad("start")
    assert picker.isAncestorOf(QApplication.focusWidget())
    seen = _round(pad, 700)
    assert all(any(w is s for s in seen) for w in _panel_controls(picker._nav))
    pad("b")
    _pump(10)
    assert sip.isdeleted(picker) or not picker.isVisible()
    assert QApplication.focusWidget() is button


def test_tattoo_editor_by_pad(window, pad):
    from ui.editor_kit import TabStrip
    from ui.tattoo_editor import BodyMap, TattooEditor, Tile
    screen = _open(window, "show_player_editor", "screen_player_editor")
    pad.to(lambda w: isinstance(w, TabStrip))
    pad("right right")
    pad.to_text("TATTOOS")
    pad("a")
    _pump(10)
    ed = next(w for w in screen.findChildren(TattooEditor) if w.isVisible())
    assert isinstance(QApplication.focusWidget(), BodyMap)
    spot = dict(ed.spot)
    pad("a right down a")                                           # A: the arrows move the spot, A: done
    assert (ed.spot["x"], ed.spot["y"]) == (spot["x"] + 4, spot["y"] + 4) and not ed.map.steering
    before = len(ed.design["layers"])
    pad.to(lambda w: isinstance(w, Tile))
    pad("a")
    assert len(ed.design["layers"]) == before + 1
    for button in ("TATTOOS", "SKIN", "ADD"):
        pad.to(lambda w: isinstance(w, QAbstractButton) and w.text() == button)
        pad("a")
        seen = _round(pad, 300)
        assert all(any(w is s for s in seen) for w in _panel_controls(ed._nav)), button
    assert any(isinstance(w, QAbstractSlider) for w in ed.findChildren(QAbstractSlider))
    pad("y")
    assert len(ed.design["layers"]) == before
    pad.to(lambda w: isinstance(w, BodyMap))
    pad("b")
    _pump(10)
    assert sip.isdeleted(ed) or not ed.isVisible()


def test_triggers_and_lists(qapp):
    assert gp.trigger_buttons(0.9, 0.1) == {"lt"}
    assert gp.trigger_buttons(0.0, 0.4) == set() and gp.trigger_buttons(0.0, 0.4, held={"rt"}) == {"rt"}
    assert "lt" in gp.KEYS and "rt" in gp.REPEATS


def test_a_page_without_controls_scrolls(qapp):
    from PyQt5.QtCore import Qt
    from PyQt5.QtTest import QTest
    from PyQt5.QtWidgets import QScrollArea, QVBoxLayout
    from app.screen_base import Screen
    s = Screen()
    area = QScrollArea()
    page = QWidget()
    page.setFixedSize(200, 2000)
    area.setWidget(page)
    QVBoxLayout(s).addWidget(area)
    s.resize(300, 300)
    s.show()
    s.setFocus()
    qapp.processEvents()
    QTest.keyClick(s, Qt.Key_Down)
    assert area.verticalScrollBar().value() > 0
    QTest.keyClick(s, Qt.Key_Up)
    assert area.verticalScrollBar().value() == 0
    s.close()


def test_a_widget_registered_twice_is_one_stop(qapp):
    from PyQt5.QtWidgets import QPushButton
    from app.input import FocusManager
    host = QWidget()
    fm = FocusManager()
    buttons = [QPushButton(str(i), host) for i in range(3)]
    for i, b in enumerate(buttons):
        b.setGeometry(0, 40 * i, 80, 30)
        fm.register(b)
    fm.register(buttons[1])
    host.show()
    host.activateWindow()
    buttons[1].setFocus()
    qapp.processEvents()
    assert fm.step(1) is buttons[2] and fm.step(1) is buttons[0]
    host.close()


def test_down_from_a_wide_field_enters_the_row_of_small_buttons(qapp):
    from PyQt5.QtWidgets import QPushButton
    from app.input import Action, nearest_in_direction
    host = QWidget()
    top, new, delete, below = (QPushButton(t, host) for t in ("top", "new", "delete", "below"))
    top.setGeometry(0, 0, 1100, 40)
    new.setGeometry(0, 48, 60, 36)
    delete.setGeometry(70, 48, 60, 36)
    below.setGeometry(0, 177, 1100, 40)
    host.resize(1100, 300)
    host.show()
    qapp.processEvents()
    every = [top, new, delete, below]
    assert nearest_in_direction(top, every, Action.NAV_DOWN) is new
    assert nearest_in_direction(new, every, Action.NAV_RIGHT) is delete
    assert nearest_in_direction(delete, every, Action.NAV_DOWN) is below
    assert nearest_in_direction(below, every, Action.NAV_UP) is new
    host.close()


def test_added_challenge_rows_are_reached(window, pad):
    screen = _open(window, "show_challenge_editor", "screen_challenge_editor")
    for text in ("+ CHALLENGE OBJECTIVE", "+ OBJECTIVE", "+ SCORE EVENT"):
        pad.to_text(text)
        pad("a")
        _pump(10)
    reached = _round(pad)
    assert all(any(w is r for r in reached) for w in screen.focus.alive())


def test_triggers_stay_inside_a_dialog(window, pad):
    from ui.editor_kit import ConfirmDialog
    screen = _open(window, "show_tools", "screen_tools")
    pad("down")
    before = QApplication.focusWidget()
    chosen = []
    dialog = ConfirmDialog(screen, "Delete?", "text",
                           [("CANCEL", "neutral", "cancel"), ("DELETE", "danger", "ok")], chosen.append)
    for key in "rt rt rt lt down right left up rt".split():
        pad(key)
        assert dialog.isAncestorOf(QApplication.focusWidget()), key
    pad("b")
    assert chosen == ["cancel"] and QApplication.focusWidget() is before


def test_a_puts_a_player_on_a_shirt(window, pad):
    from ui.team_sheet import SlotAvatar
    screen = _open(window, "show_team_editor", "screen_team_editor")
    screen.shell.tabs.set_index(3)
    slot = pad.to(lambda w: isinstance(w, SlotAvatar))
    picker = next(p.picker for p in screen.tabs if hasattr(p, "picker"))
    pad("a")
    assert picker.isVisible()
    pad("y")                                                        # the search, and the keyboard on it
    pad.type("a")
    pad("start")
    assert picker.isVisible() and picker.query() == "a"
    pad("b")
    assert not picker.isVisible() and QApplication.focusWidget() is slot


def test_name_area_is_moved_only_after_a(window, pad):
    from ui.shirt_name_canvas import NameAreaCanvas
    canvas = NameAreaCanvas()
    canvas.resize(300, 300)
    canvas.set_area([0.3, 0.2, 0.4, 0.1])
    gp.set_in_use(True)
    canvas.show()
    canvas.activateWindow()
    canvas.setFocus()
    _pump()
    pad("down")
    assert canvas.area() == [0.3, 0.2, 0.4, 0.1]
    pad("a down down down rb rt")
    x, y, w, h = canvas.area()
    assert canvas.steering and y != 0.2 and w > 0.4 and h > 0.1
    pad("b down")
    assert not canvas.steering and canvas.area() == [x, y, w, h]
    canvas.close()
    window.activateWindow()


def test_list_filter_on_x(window, pad):
    from ui.form import SearchList
    _open(window, "show_game_roster", "screen_game_roster")
    pad("rb")
    pad.to(lambda w: isinstance(w, SearchList))
    pad("x")
    assert pad.keyboard.isVisible()
    pad("start")
    assert isinstance(QApplication.focusWidget(), SearchList)
