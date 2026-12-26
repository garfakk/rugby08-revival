"""
ui/overlay_nav.py — the arrows and a gamepad inside a panel over a screen
=========================================================================
OverlayNav(overlay) lets every control of `overlay` (a full-window widget such
as the head picker or the tattoo editor) be reached and used with the keys a
pad sends: arrows and LB / RB go by place, LT / RT (Tab) in reading order, A
(Enter) presses. It puts a frame on the control that has the focus (ui/key_focus.py), and gives
the focus back to where it was after a list was rebuilt or a dialog closed.

Buttons, text fields, sliders, drop-downs and the editors' fields are found by
themselves, also those added later. Any other widget counts with
`pad_control = True`, and takes a `clicked` signal as its press. The overlay's
own keyPressEvent still gets the keys not used here (Escape...).
"""
from PyQt5 import sip
from PyQt5.QtCore import QEvent, QObject, QRect, Qt, QTimer
from PyQt5.QtGui import QColor, QPainter
from PyQt5.QtWidgets import (QAbstractButton, QAbstractScrollArea, QAbstractSlider, QAbstractSpinBox,
                             QApplication, QComboBox, QLineEdit, QScrollBar, QWidget)

from app.input import Action, FocusManager, window_rect
from ui import key_focus
from ui.broadcast import draw_frame
from ui.theme import FG_PRIMARY

_MOVES = {Qt.Key_Up: Action.NAV_UP, Qt.Key_Down: Action.NAV_DOWN,
          Qt.Key_Left: Action.NAV_LEFT, Qt.Key_Right: Action.NAV_RIGHT,
          Qt.Key_PageUp: Action.NAV_LEFT, Qt.Key_PageDown: Action.NAV_RIGHT}
_SIDEWAYS = (Qt.Key_Left, Qt.Key_Right)
_PRESS = (Qt.Key_Return, Qt.Key_Enter)
_PLAIN = (QAbstractButton, QLineEdit, QAbstractSlider, QAbstractSpinBox, QComboBox)


class _Ring(QWidget):
    """The frame on the focused control: its sibling, so it scrolls with it."""

    def __init__(self):
        super().__init__()
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.NoFocus)
        self.hide()
        key_focus.state.changed.connect(self.update)

    def paintEvent(self, _event):
        if key_focus.shown():
            draw_frame(QPainter(self), self.rect(), QColor(FG_PRIMARY), 2)


class _Controls(FocusManager):
    def __init__(self, nav):
        super().__init__()
        self._nav = nav

    def alive(self, within=None):
        return self._nav.controls()


def is_overlay(widget):
    """A panel, dialog or list with keys of its own."""
    return bool(getattr(widget, "_overlay_nav", None) or getattr(widget, "takes_keys", False))


class OverlayNav(QObject):
    def __init__(self, overlay, first=None):
        super().__init__(overlay)
        self.overlay = overlay
        overlay._overlay_nav = self
        self.focus = _Controls(self)
        self.focus.first = first
        self._last, self._last_rect = first, QRect()
        self._ring = None
        self._before = QApplication.focusWidget()       # gets the focus back when the overlay closes
        app = QApplication.instance()
        app.installEventFilter(self)
        app.focusChanged.connect(self._focus_changed)
        self._framed_check = QTimer(self, singleShot=True, interval=0, timeout=self._settle)
        self._framed_check.start()

    # ── what there is ────────────────────────────────────────────────────
    @staticmethod
    def _is_control(w):
        from ui.editor_kit import FieldBase
        from ui.widgets import SettingRow
        return (isinstance(w, _PLAIN + (FieldBase, SettingRow)) and not isinstance(w, QScrollBar)
                or getattr(w, "pad_control", False))

    def _mine(self, w):
        """Whether `w` belongs to this overlay, not to a dialog over it."""
        while w is not None and w is not self.overlay:
            if is_overlay(w):
                return False
            w = w.parentWidget()
        return w is self.overlay

    def controls(self):
        out = []

        def walk(parent):
            for w in parent.children():
                if not isinstance(w, QWidget) or w.isHidden() or is_overlay(w) or w is self._ring:
                    continue
                if self._is_control(w):
                    if w.isVisible() and w.isEnabled():
                        out.append(w)
                else:
                    walk(w)
        walk(self.overlay)
        return out

    def _control_of(self, w):
        while w is not None and w is not self.overlay:
            if self._is_control(w):
                return w
            w = w.parentWidget()
        return None

    # ── keys ─────────────────────────────────────────────────────────────
    def eventFilter(self, watched, event):
        if event.type() == QEvent.Hide and watched is self.overlay:
            QTimer.singleShot(0, self._closed)
        if event.type() != QEvent.KeyPress or not isinstance(watched, QWidget) \
                or sip.isdeleted(self.overlay) or not self.overlay.isVisible() or not self._mine(watched):
            return False
        key = event.key()
        if event.modifiers() & (Qt.ControlModifier | Qt.AltModifier):
            return False
        if key in (Qt.Key_Tab, Qt.Key_Backtab):
            self.focus.step(1 if key == Qt.Key_Tab else -1)
            return True
        if isinstance(watched, _PLAIN):
            if key in _PRESS:
                return self._press(watched)
            if key in _SIDEWAYS and not isinstance(watched, QAbstractButton):
                if isinstance(watched, QAbstractSpinBox):
                    watched.stepBy(1 if key == Qt.Key_Right else -1)
                    return True
                if isinstance(watched, QComboBox):
                    i = watched.currentIndex() + (1 if key == Qt.Key_Right else -1)
                    if 0 <= i < watched.count():
                        watched.setCurrentIndex(i)
                    return True
                return False                    # a slider, a text cursor
        elif getattr(watched, "pad_control", False) and key in _PRESS and hasattr(watched, "clicked"):
            return self._press(watched)
        elif watched is not self.overlay and not isinstance(watched, QAbstractScrollArea):
            return False                        # its own use of the key first
        if key in _MOVES:
            self.focus.move(_MOVES[key])
            return True
        return False

    def _press(self, w):
        if isinstance(w, QAbstractButton):
            w.click()
        elif isinstance(w, QComboBox):
            w.showPopup()
        elif isinstance(w, (QLineEdit, QAbstractSlider, QAbstractSpinBox)):
            return isinstance(w, QAbstractSlider)       # Enter on a text field stays its own
        else:
            w.clicked.emit()
        self._framed_check.start()
        return True

    def _closed(self):
        before, self._before = self._before, None
        if before is not None and not sip.isdeleted(before) and before.isVisible() \
                and (sip.isdeleted(self.overlay) or not self.overlay.isVisible()):
            before.setFocus()

    # ── the focus stays inside, and shows ────────────────────────────────
    def _focus_changed(self, _old, _new):
        if not sip.isdeleted(self):
            self._framed_check.start()

    def _settle(self):
        """After a press or a focus change: on a control, framed. Where it was
        when that went away (a list rebuilt), else on what took its place."""
        if sip.isdeleted(self.overlay) or not self.overlay.isVisible():
            return
        focus = QApplication.focusWidget()
        if focus is None and QApplication.activePopupWidget() is not None:
            return
        if focus is not None and self.overlay.isAncestorOf(focus) and not self._mine(focus):
            return                              # in a dialog or a list over it
        if any(is_overlay(c) and isinstance(c, QWidget) and c.isVisible() for c in self.overlay.children()):
            return
        control = self._control_of(focus) if focus is not None and self._mine(focus) else None
        if control is None and self._foreign_overlay(focus):
            return
        if control is None:
            control = self._place_again()
            if control is None:
                return
            control.setFocus()
        self._last, self._last_rect = control, window_rect(control)
        self._frame(control)

    def _foreign_overlay(self, focus):
        """A list or the file browser opened on the window, over the overlay."""
        from ui.dropdown import PopupList
        if PopupList.any_open():
            return True
        while focus is not None:
            if is_overlay(focus) and focus is not self.overlay and not focus.isAncestorOf(self.overlay):
                return True
            focus = focus.parentWidget()
        return False

    def _place_again(self):
        controls = self.controls()
        if self._last is not None and not sip.isdeleted(self._last) and self._last in controls:
            return self._last
        if not controls:
            return None
        if self._last_rect.isNull():
            return self.focus.first if self.focus.first in controls else controls[0]
        at = self._last_rect.topLeft()
        return min(controls, key=lambda w: (window_rect(w).topLeft() - at).manhattanLength())

    def _frame(self, control):
        from ui.editor_kit import FieldBase
        from ui.widgets import SettingRow, StyledButton
        if self._ring is None or sip.isdeleted(self._ring):
            self._ring = _Ring()
        if isinstance(control, (StyledButton, FieldBase, SettingRow)) or getattr(control, "shows_focus", False):
            self._ring.hide()                   # these draw it themselves
            return
        self._ring.setParent(control.parentWidget())
        self._ring.setGeometry(control.geometry().adjusted(-2, -2, 2, 2))
        self._ring.show()
        self._ring.raise_()
