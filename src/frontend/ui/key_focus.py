"""
ui/key_focus.py — the white frame on the focused control, for the keys only
===========================================================================
`shown()` is True while the player uses the keyboard or a pad, False once the
mouse moves, clicks or scrolls. MainWindow reports every input to `note`; a
pad's presses come from app/gamepad.py.
"""
from PyQt5.QtCore import QEvent, QObject, Qt, pyqtSignal
from PyQt5.QtGui import QCursor
from PyQt5.QtWidgets import QApplication

_NOT_NAVIGATION = (Qt.Key_Alt, Qt.Key_AltGr, Qt.Key_Control, Qt.Key_Shift, Qt.Key_Meta)
_MOUSE = (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick, QEvent.Wheel)
_JITTER = 6             # px: a nudged desk is not the mouse in use


class _State(QObject):
    changed = pyqtSignal()


state = _State()
_shown = False
_mouse_at = None        # the pointer at the last key


def shown():
    return _shown


def set_shown(on):
    global _shown, _mouse_at
    if on:
        _mouse_at = QCursor.pos()
    if on == _shown:
        return
    _shown = on
    focus = QApplication.focusWidget()
    if focus is not None:
        focus.update()
    state.changed.emit()


def note(event):
    """Any event of the app: whether it tells keys or mouse."""
    kind = event.type()
    if kind == QEvent.KeyPress:
        if event.key() not in _NOT_NAVIGATION:
            set_shown(True)
    elif _shown and (kind in _MOUSE or kind == QEvent.MouseMove
                     and (event.globalPos() - _mouse_at).manhattanLength() > _JITTER):
        set_shown(False)
