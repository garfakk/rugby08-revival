"""The white frame on the focused control: keys and pads only (ui/key_focus.py)."""
import pytest

pytest.importorskip("PyQt5")
from PyQt5.QtCore import QEvent, QPoint, QPointF, Qt
from PyQt5.QtGui import QColor, QCursor, QKeyEvent, QMouseEvent
from PyQt5.QtWidgets import QPushButton, QVBoxLayout, QWidget

from ui import key_focus
from ui.theme import FG_PRIMARY, STOCK


def _key(key):
    key_focus.note(QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier))


def _mouse(kind, at):
    at = QPointF(at)
    button = Qt.NoButton if kind == QEvent.MouseMove else Qt.LeftButton
    key_focus.note(QMouseEvent(kind, at, at, at, button, button, Qt.NoModifier))


@pytest.fixture
def button(qapp):
    from ui.widgets import StyledButton
    host = QWidget()
    layout = QVBoxLayout(host)
    b = StyledButton("KICK OFF")
    layout.addWidget(b)
    layout.addWidget(QPushButton("other"))
    host.resize(300, 160)
    host.show()
    host.activateWindow()
    b.setFocus()
    qapp.processEvents()
    assert b.hasFocus()
    yield b
    host.close()


def test_mouse_hides_the_frame_and_keys_bring_it_back():
    at = QCursor.pos()
    _key(Qt.Key_Alt)                                    # the music's key
    assert not key_focus.shown()
    _key(Qt.Key_Down)
    assert key_focus.shown()
    _mouse(QEvent.MouseMove, at + QPoint(2, 1))         # a nudge
    assert key_focus.shown()
    _mouse(QEvent.MouseMove, at + QPoint(40, 0))
    assert not key_focus.shown()
    _key(Qt.Key_Down)
    _mouse(QEvent.MouseButtonPress, at)
    assert not key_focus.shown()


@pytest.mark.skipif(STOCK, reason="the frame of the default style")
def test_button_frame_follows(button):
    def corner():
        return button.grab().toImage().pixelColor(1, button.height() // 2)
    white = QColor(FG_PRIMARY)
    assert corner() != white
    _key(Qt.Key_Down)
    assert corner() == white
    _mouse(QEvent.MouseButtonPress, QCursor.pos())
    assert corner() != white


def test_pad_press_shows_it(button):
    from app.gamepad import GamepadNavigator

    class NoPads:
        def pads(self):
            return {}
    nav = GamepadNavigator(NoPads(), enabled=lambda: False)
    nav._send("down", False)
    assert key_focus.shown()
    nav.deleteLater()


def test_overlay_frame(qapp):
    from ui.overlay_nav import OverlayNav
    host = QWidget()
    overlay = QWidget(host)
    first = QPushButton("one", overlay)
    first.setGeometry(20, 20, 120, 40)
    host.resize(300, 200)
    overlay.resize(300, 200)
    nav = OverlayNav(overlay, first)
    host.show()
    host.activateWindow()
    first.setFocus()
    qapp.processEvents()
    nav._settle()

    def edge():
        return overlay.grab().toImage().pixelColor(19, 40)
    if nav._ring.isVisible():
        assert edge() != QColor(FG_PRIMARY)
        key_focus.set_shown(True)
        assert edge() == QColor(FG_PRIMARY)
    host.close()
