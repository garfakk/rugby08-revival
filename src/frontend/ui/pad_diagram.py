"""ui/pad_diagram.py — a gamepad drawing for Settings > Controller

A plain gamepad (shoulders, triggers, d-pad, sticks, face buttons, the
middle buttons, the back paddles under the grips) with, beside each pad
button, the game buttons it plays. The game button being set (the focused
row) is lit, with its pad button; a click on a pad button gives it to that
game button (`picked`), a click on a label picks that game button
(`game_clicked`).

Drawn on a fixed 600 x 250 canvas scaled into the widget, the pad itself
on the 48 x 32 grid of ui.controller_board's icon.
"""
from PyQt5.QtCore import Qt, QPointF, QRectF, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import QSizePolicy, QWidget

from shared.pad_buttons import GAME_BUTTONS, button_map
from ui.theme import ACCENT, BG_RAISED, DIVIDER, FG_MUTED, FG_PRIMARY, FG_SECONDARY, FONT_DISPLAY, STOCK

CANVAS_W, CANVAS_H = 600.0, 250.0
_S = 5.0                        # pad grid unit, in canvas pixels
_ORIGIN = QPointF(CANVAS_W / 2 - 24 * _S, 42.0)
_LABEL_X = 150.0                # left labels end here, right labels start at the mirror
_LABEL_GAP = 21.0               # least distance between two labels of a side

_BODY = QColor("#262626" if STOCK else "#1b2e1d")
_PART = QColor("#4c4c4c" if STOCK else "#2c4a2f")
_INK = QColor(FG_SECONDARY)

# pad button -> (kind, x, y, w, h) on the pad grid (x, y the centre)
_SHAPES = {
    "lt": ("pill", 12.5, -2.5, 8, 4), "rt": ("pill", 35.5, -2.5, 8, 4),
    "lb": ("pill", 12.5, 3.2, 10, 3.2), "rb": ("pill", 35.5, 3.2, 10, 3.2),
    "dpup": ("rect", 12, 9.6, 3.2, 3.4), "dpdown": ("rect", 12, 16.4, 3.2, 3.4),
    "dpleft": ("rect", 8.6, 13, 3.4, 3.2), "dpright": ("rect", 15.4, 13, 3.4, 3.2),
    "y": ("dot", 36, 9.6, 3.4, 3.4), "a": ("dot", 36, 16.4, 3.4, 3.4),
    "x": ("dot", 32.6, 13, 3.4, 3.4), "b": ("dot", 39.4, 13, 3.4, 3.4),
    "ls": ("dot", 18.5, 20, 6.4, 6.4), "rs": ("dot", 29.5, 20, 6.4, 6.4),
    "touchpad": ("rect", 24, 6.4, 7, 2.8),
    "back": ("pill", 20, 10.6, 3, 1.8), "start": ("pill", 28, 10.6, 3, 1.8),
    "guide": ("dot", 24, 11.2, 3, 3), "misc1": ("pill", 24, 14.6, 2.4, 1.4),
    "paddle3": ("pill", 9, 34, 3.4, 2.2), "paddle4": ("pill", 13.4, 34, 3.4, 2.2),
    "paddle1": ("pill", 39, 34, 3.4, 2.2), "paddle2": ("pill", 34.6, 34, 3.4, 2.2),
}
# the face buttons' letters, the paddles' numbers
_MARKS = {"a": "A", "b": "B", "x": "X", "y": "Y",
          "paddle1": "1", "paddle2": "2", "paddle3": "3", "paddle4": "4"}
# which side a pad button's label goes
_LEFT = {"lt", "lb", "dpup", "dpdown", "dpleft", "dpright", "ls", "back",
         "paddle3", "paddle4"}
_MIDDLE = {"touchpad", "guide", "misc1"}        # left or right, whichever has room


def _grid(x, y):
    return QPointF(_ORIGIN.x() + x * _S, _ORIGIN.y() + y * _S)


def _shape_rect(pad):
    _kind, x, y, w, h = _SHAPES[pad]
    return QRectF(_grid(x - w / 2, y - h / 2), _grid(x + w / 2, y + h / 2))


def _body_path():
    path = QPainterPath()
    path.moveTo(_grid(13, 4))
    path.lineTo(_grid(35, 4))
    path.cubicTo(_grid(42, 4), _grid(45, 7), _grid(46.4, 13))
    path.cubicTo(_grid(48, 21), _grid(48.2, 28), _grid(44.5, 30.2))
    path.cubicTo(_grid(41, 32), _grid(37.5, 28.5), _grid(34.5, 24.5))
    path.lineTo(_grid(13.5, 24.5))
    path.cubicTo(_grid(10.5, 28.5), _grid(7, 32), _grid(3.5, 30.2))
    path.cubicTo(_grid(-0.2, 28), _grid(0, 21), _grid(1.6, 13))
    path.cubicTo(_grid(3, 7), _grid(6, 4), _grid(13, 4))
    path.closeSubpath()
    return path


class PadDiagram(QWidget):
    picked = pyqtSignal(str)            # a pad button clicked
    game_clicked = pyqtSignal(str)      # a game button's label clicked

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFixedHeight(int(CANVAS_H))
        self.setFocusPolicy(Qt.NoFocus)
        self._map = button_map()
        self._selected = None
        self._hover = None
        self._labels = []               # (game, QRectF) of the last paint

    # ── state ──
    def set_buttons(self, overrides):
        self._map = button_map(overrides)
        self.update()

    def set_selected(self, game):
        self._selected = game
        self.update()

    def selected(self):
        return self._selected

    def games_on(self, pad):
        """The game buttons `pad` plays, in the Settings row order."""
        return [g for g, _label in GAME_BUTTONS if self._map.get(g) == pad]

    # ── geometry ──
    def _transform(self):
        scale = min(self.width() / CANVAS_W, self.height() / CANVAS_H)
        dx = (self.width() - CANVAS_W * scale) / 2
        dy = (self.height() - CANVAS_H * scale) / 2
        return scale, dx, dy

    def _to_canvas(self, pos):
        scale, dx, dy = self._transform()
        return QPointF((pos.x() - dx) / scale, (pos.y() - dy) / scale)

    def _pad_at(self, point):
        for pad in _SHAPES:
            if _shape_rect(pad).adjusted(-2, -2, 2, 2).contains(point):
                return pad
        return None

    def _game_at(self, point):
        return next((game for game, rect in self._labels if rect.contains(point)), None)

    # ── mouse ──
    def mouseMoveEvent(self, event):
        point = self._to_canvas(event.pos())
        hover = self._pad_at(point)
        if hover != self._hover:
            self._hover = hover
            self.update()
        clickable = hover is not None or self._game_at(point) is not None
        self.setCursor(Qt.PointingHandCursor if clickable else Qt.ArrowCursor)

    def leaveEvent(self, event):
        self._hover = None
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        point = self._to_canvas(event.pos())
        pad = self._pad_at(point)
        if pad is not None:
            self.picked.emit(pad)
            return
        game = self._game_at(point)
        if game is not None:
            self.game_clicked.emit(game)

    # ── paint ──
    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        scale, dx, dy = self._transform()
        p.translate(dx, dy)
        p.scale(scale, scale)
        lit_pad = self._map.get(self._selected) if self._selected else None

        p.setPen(Qt.NoPen)
        for pad in ("lt", "rt", "lb", "rb"):           # behind the body
            self._paint_button(p, pad, pad == lit_pad)
        p.setBrush(_BODY)
        p.setPen(QPen(QColor(DIVIDER).lighter(160), 1.2))
        p.drawPath(_body_path())
        layout = self._layout_labels()
        for side, pad, _games, y in layout:             # lines under the buttons
            self._paint_line(p, side, pad, y, pad == lit_pad)
        for pad in _SHAPES:
            if pad not in ("lt", "rt", "lb", "rb"):
                self._paint_button(p, pad, pad == lit_pad)
        font = QFont(FONT_DISPLAY)
        font.setPixelSize(15)
        font.setBold(True)
        p.setFont(font)
        metrics = QFontMetricsF(font)
        self._labels = []
        for side, pad, games, y in layout:
            self._paint_label(p, metrics, side, games, y)
        p.end()

    def _paint_button(self, p, pad, lit):
        kind, *_ = _SHAPES[pad]
        rect = _shape_rect(pad)
        used = bool(self.games_on(pad))
        fill = QColor(ACCENT) if lit else (_PART.lighter(140) if pad == self._hover else _PART)
        p.setBrush(fill)
        p.setPen(QPen(QColor(FG_SECONDARY if used or lit else FG_MUTED), 1.0))
        if kind == "dot":
            p.drawEllipse(rect)
        elif kind == "pill":
            p.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
        else:
            p.drawRoundedRect(rect, 2, 2)
        if pad in ("ls", "rs"):                         # the stick's cap
            p.setBrush(_BODY)
            p.setPen(Qt.NoPen)
            p.drawEllipse(rect.center(), rect.width() / 4, rect.height() / 4)
        mark = _MARKS.get(pad)
        if mark:
            font = QFont(FONT_DISPLAY)
            font.setPixelSize(int(rect.height() * 0.72))
            font.setBold(True)
            p.setFont(font)
            p.setPen(QColor(FG_PRIMARY if lit else _INK))
            p.drawText(rect, Qt.AlignCenter, mark)

    def _layout_labels(self):
        """[(side, pad, games, y)]: each used pad button's label, on its
        side, as near its button's height as the labels above it allow."""
        sides = {"L": [], "R": []}
        for pad in _SHAPES:
            games = self.games_on(pad)
            if not games:
                continue
            side = "L" if pad in _LEFT else "R"
            if pad in _MIDDLE:
                side = "L" if len(sides["L"]) <= len(sides["R"]) else "R"
            sides[side].append((pad, games))
        out = []
        for side, items in sides.items():
            items.sort(key=lambda item: _shape_rect(item[0]).center().y())
            ys, y = [], 8.0
            for pad, _games in items:
                y = max(y, _shape_rect(pad).center().y())
                ys.append(y)
                y += _LABEL_GAP
            overflow = ys[-1] - (CANVAS_H - 10) if ys else 0
            if overflow > 0:                            # pushed off the bottom: slide all up
                ys = [max(8.0 + i * _LABEL_GAP, v - overflow) for i, v in enumerate(ys)]
            out += [(side, pad, games, y) for (pad, games), y in zip(items, ys)]
        return out

    def _paint_line(self, p, side, pad, y, lit):
        anchor = _shape_rect(pad)
        start = anchor.center()
        if pad in ("lt", "rt", "lb", "rb"):             # drawn before the lines: from their edge
            start = QPointF(anchor.left() if side == "L" else anchor.right(), start.y())
        edge = _LABEL_X if side == "L" else CANVAS_W - _LABEL_X
        bend = QPointF(edge + (8 if side == "L" else -8), y)
        elbow = QPointF(bend.x() + (start.x() - bend.x()) * 0.5, y)
        p.setPen(QPen(QColor(ACCENT if lit else FG_MUTED), 1.0))
        p.setBrush(Qt.NoBrush)
        p.drawPolyline(start, elbow, bend)

    def _paint_label(self, p, metrics, side, games, y):
        edge = _LABEL_X if side == "L" else CANVAS_W - _LABEL_X
        x = edge
        names = [(g, label) for g, label in GAME_BUTTONS if g in games]
        if side == "L":
            names.reverse()
        for i, (game, label) in enumerate(names):
            text = label.upper()
            width = metrics.horizontalAdvance(text)
            rect = QRectF(x - width if side == "L" else x, y - 9, width, 18)
            chosen = game == self._selected
            if chosen:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(BG_RAISED))
                p.drawRoundedRect(rect.adjusted(-4, -1, 4, 1), 3, 3)
            p.setPen(QColor(ACCENT if chosen else FG_PRIMARY))
            p.drawText(rect, Qt.AlignVCenter | (Qt.AlignRight if side == "L" else Qt.AlignLeft), text)
            self._labels.append((game, rect))
            step = width + 14
            x = x - step if side == "L" else x + step
            if i < len(names) - 1:
                p.setPen(QColor(FG_MUTED))
                dot = QPointF(x + (7 if side == "L" else -7), y)
                p.setBrush(QColor(FG_MUTED))
                p.drawEllipse(dot, 1.4, 1.4)
