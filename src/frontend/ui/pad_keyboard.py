"""
ui/pad_keyboard.py — typing with a gamepad
===========================================
An on-screen keyboard for the text field being edited (a QLineEdit). It opens
by itself when a pad button opened that field, or with A on a search box, and
takes the pad's buttons while it is up (app.gamepad.GamepadNavigator.keyboard):

    arrows  pick a key       A  type it        X  delete       Y  space
    LB / RB move the cursor  LT capitals       RT accents
    START   done (Enter)     B  cancel (Escape)

The field keeps the focus throughout, so it commits, cancels and filters as it
does with a real keyboard. A real key or a mouse click puts it away.
"""
from PyQt5 import sip
from PyQt5.QtCore import QEvent, QPoint, QRectF, Qt
from PyQt5.QtGui import QColor, QFont, QKeyEvent, QPainter
from PyQt5.QtWidgets import QApplication, QLineEdit, QWidget

from app import gamepad
from ui.broadcast import HintBar, draw_frame, tracked_font
from ui.theme import (ACCENT, BG_BASE, BG_CARD, BG_HIGHLIGHT, BG_RAISED, BORDER, FG_PRIMARY,
                      FG_SECONDARY, FONT_DISPLAY)

LETTERS = ("1234567890", "qwertyuiop", "asdfghjkl-", "zxcvbnm.',")
ACCENTS = ("àáâãäåæçčć", "èéêëìíîïñń", "òóôõöøœšß_", "ùúûüýž&/()")
SHIFT, ACCENT_KEYS, SPACE, DELETE, DONE = "shift", "accents", "space", "delete", "done"
BOTTOM = ((SHIFT, "LT  ABC", 2), (ACCENT_KEYS, "RT  ÀÉ", 2), (SPACE, "Y  SPACE", 3), (DELETE, "X  DELETE", 2),
          (DONE, "START  DONE", 3))
KEY_W, KEY_H, GAP, PAD = 58, 40, 6, 14
HINT_H = 44


class PadKeyboard(QWidget):
    def __init__(self, window):
        super().__init__(window)
        self.setFocusPolicy(Qt.NoFocus)
        self.edit = None
        self._capitals = False
        self._accents = False
        self._row, self._col = 1, 0
        self._hints = HintBar(self, framed=False)
        self._hints.set_hints([("A", "type"), ("LB RB", "cursor"), ("START", "done"), ("B", "cancel")])
        self.hide()
        QApplication.instance().installEventFilter(self)

    # ── opening and closing ──────────────────────────────────────────────
    @staticmethod
    def _typing_in():
        """The text field a pad would type in now: the search box of the open
        list, else the focused field."""
        from ui.dropdown import PopupList
        popup = next((p for p in reversed(PopupList._open_stack) if p.isVisible()), None)
        if popup is not None and popup._own_keys:
            return popup.search_box or (popup.pad_box() if popup.pad_box else None)
        focus = QApplication.focusWidget()
        if isinstance(focus, QLineEdit) and not focus.isReadOnly() and focus.isVisible():
            return focus
        return None

    def offer(self):
        """After a pad press: a field it opened (not a list's search box,
        which has its own button: Y) gets the keyboard."""
        from ui.dropdown import PopupList
        if not self.isVisible() and not PopupList.any_open():
            edit = self._typing_in()
            if edit is not None:
                self.open_for(edit)

    def open_for(self, edit):
        self.edit = edit
        self._capitals = self._accents = False
        self._row, self._col = 1, 0
        self._place()
        self.show()
        self.raise_()
        self.update()

    def _place(self):
        win = self.parentWidget()
        rows = len(LETTERS) + 1
        width = 11 * KEY_W + 10 * GAP + 2 * PAD
        height = rows * (KEY_H + GAP) + PAD + HINT_H
        self.resize(min(width, win.width() - 16), height)
        self._hints.setGeometry(2, height - HINT_H, self.width() - 4, HINT_H - 2)
        x = (win.width() - self.width()) // 2
        # at the bottom, or the top when the field being typed in is there
        field = self.edit.mapTo(self.edit.window(), QPoint(0, 0)).y() if self.edit is not None else 0
        below = win.height() - height - 8
        self.move(x, 8 if field + self.edit.height() + 8 > below else below)

    def close_keyboard(self):
        self.hide()
        self.edit = None

    def eventFilter(self, _watched, event):
        kind = event.type()
        if kind == QEvent.MouseButtonPress or (kind == QEvent.KeyPress and event.spontaneous()):
            gamepad.set_in_use(False)
            if self.isVisible() and not (kind == QEvent.MouseButtonPress
                                         and self.rect().contains(self.mapFromGlobal(event.globalPos()))):
                self.close_keyboard()
        return False

    # ── the pad ──────────────────────────────────────────────────────────
    def take(self, name, repeat=False):
        """A pad press while typing: True when the keyboard used it."""
        if self.isVisible() and (self.edit is None or sip.isdeleted(self.edit) or not self.edit.isVisible()
                                 or self._typing_in() is not self.edit):
            self.close_keyboard()           # the field went away meanwhile
        if not self.isVisible():
            from ui.dropdown import PopupList
            edit = self._typing_in() if name == ("y" if PopupList.any_open() else "a") else None
            if edit is None:
                return False
            self.open_for(edit)
            return True
        moves = {"up": (-1, 0), "down": (1, 0), "left": (0, -1), "right": (0, 1)}
        if name in moves:
            self._move(*moves[name])
        elif name == "a":
            self._press(self._keys()[self._row][self._col][0])
        elif name == "x":
            self._press(DELETE)
        elif name == "y":
            self._press(SPACE)
        elif name == "lt":
            if not repeat:
                self._press(SHIFT)
        elif name == "rt":
            if not repeat:
                self._press(ACCENT_KEYS)
        elif name in ("lb", "rb"):
            (self.edit.cursorBackward if name == "lb" else self.edit.cursorForward)(False)
        elif name == "select":
            self._change(self.edit.clear)
        elif name == "start":
            self._press(DONE)
        elif name == "b":
            self._finish(Qt.Key_Escape)
        self.update()
        return True

    def _move(self, down, right):
        rows = self._rects()
        if right:
            self._col = (self._col + right) % len(rows[self._row])
            return
        x = rows[self._row][self._col].center().x()     # the key above or below, whatever its width
        self._row = (self._row + down) % len(rows)
        self._col = min(range(len(rows[self._row])),
                        key=lambda i: abs(rows[self._row][i].center().x() - x))

    def _change(self, action):
        """Change the text as typing would (textEdited: live filters)."""
        before = self.edit.text()
        action()
        if self.edit is not None and self.edit.text() != before:
            self.edit.textEdited.emit(self.edit.text())

    def _press(self, key):
        if key == SHIFT:
            self._capitals = not self._capitals
        elif key == ACCENT_KEYS:
            self._accents = not self._accents
        elif key == DELETE:
            self._change(self.edit.backspace)
        elif key == DONE:
            self._finish(Qt.Key_Return)
        else:
            text = " " if key == SPACE else key
            self._change(lambda: self.edit.insert(text))

    def _finish(self, key):
        """Done or cancel: the field takes Enter or Escape as from a real
        keyboard. A search box only loses the keyboard: the list keeps what
        was typed (Escape empties it)."""
        from ui.dropdown import PopupList
        edit, in_list = self.edit, PopupList.any_open()
        self.close_keyboard()
        if in_list:
            if key == Qt.Key_Escape:
                edit.clear()
            return
        from ui.editor_kit import FieldBase
        from ui.form import TextRow
        if isinstance(edit.parentWidget(), (FieldBase, TextRow)):
            QApplication.sendEvent(edit, QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier, ""))
        elif key == Qt.Key_Return:
            edit.returnPressed.emit()

    # ── keys ─────────────────────────────────────────────────────────────
    def _keys(self):
        rows = ACCENTS if self._accents else LETTERS
        return [[(c.upper() if self._capitals and c != "ß" else c,) * 2 for c in row] for row in rows] + [
            [(k, label) for k, label, _span in BOTTOM]]

    def _rects(self):
        out = []
        for r, row in enumerate(self._keys()):
            y = PAD + r * (KEY_H + GAP)
            spans = [s for _k, _l, s in BOTTOM] if r == len(LETTERS) else [1] * len(row)
            unit = (self.width() - 2 * PAD + GAP) / sum(spans)
            x, line = PAD, []
            for s in spans:
                line.append(QRectF(x, y, unit * s - GAP, KEY_H))
                x += unit * s
            out.append(line)
        return out

    def mousePressEvent(self, event):
        for r, row in enumerate(self._rects()):
            for c, rect in enumerate(row):
                if rect.contains(event.pos()):
                    self._row, self._col = r, c
                    self._press(self._keys()[r][c][0])
                    self.update()
                    return

    def paintEvent(self, _event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(BG_BASE))
        draw_frame(p, self.rect(), ACCENT, 2)
        for r, (keys, rects) in enumerate(zip(self._keys(), self._rects())):
            for c, ((key, label), rect) in enumerate(zip(keys, rects)):
                here = (r, c) == (self._row, self._col)
                lit = (key == SHIFT and self._capitals) or (key == ACCENT_KEYS and self._accents)
                p.fillRect(rect, QColor(ACCENT if here else BG_HIGHLIGHT if lit else
                                        BG_CARD if r < len(LETTERS) else BG_RAISED))
                draw_frame(p, rect, ACCENT if here or lit else BORDER)
                big = r < len(LETTERS)
                p.setFont(tracked_font(FONT_DISPLAY, 16 if big else 11, QFont.Bold, track=0 if big else 1.2))
                p.setPen(QColor(BG_BASE if here else FG_PRIMARY if big or lit else FG_SECONDARY))
                p.drawText(rect, Qt.AlignCenter, label)
