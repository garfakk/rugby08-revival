"""
screens/career/pieces.py — cards you pick: a match goal, a transfer target,
one of your staff, a work at the ground; and the crowds of the season.
"""
from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QColor, QFont, QPainter, QPolygonF
from PyQt5.QtWidgets import QSizePolicy, QWidget

from ui.broadcast import draw_frame, tracked_font
from ui.theme import (ACCENT, BG_RAISED, BORDER_EM, FG_MUTED, FG_PRIMARY, FG_SECONDARY, FG_TERTIARY, FONT_BODY,
                      FONT_DISPLAY, GREEN, WARN)

from screens.tournament.common import ActivatableCard

from .cards import money

KIND = {"best": "Best", "cheap": "Bargain", "young": "Prospect"}


def _text(p, rect, text, size, color=FG_PRIMARY, weight=QFont.Bold, align=Qt.AlignLeft, face=FONT_DISPLAY, track=0.4,
          smallest=None):
    """One line in `rect`: smaller down to `smallest`, then cut with an ellipsis."""
    text = str(text)
    for s in range(size, (smallest or size) - 1, -1):
        p.setFont(tracked_font(face, s, weight, track))
        if p.fontMetrics().horizontalAdvance(text) <= rect.width():
            break
    p.setPen(QColor(color))
    p.drawText(rect, align | Qt.AlignVCenter, p.fontMetrics().elidedText(text, Qt.ElideRight, int(rect.width())))


class PickCard(ActivatableCard):
    """A card of a fixed height whose data can change."""

    HEIGHT = 44

    def __init__(self, parent=None):
        super().__init__(parent)
        self.data = {}
        self.setFixedHeight(self.HEIGHT)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_data(self, d):
        self.data = dict(d or {})
        self.setAccessibleName(str(self.data.get("text") or self.data.get("name") or self.data.get("label") or ""))
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        self.paint_background(p)
        if self.data:
            self.draw(p, self.data, self.width(), self.height())


class GoalCard(PickCard):
    HEIGHT = 50

    def draw(self, p, d, w, h):
        on = self.selected
        _text(p, QRectF(14, 6, w - 24, 20), d["text"], 12, FG_PRIMARY if on else FG_SECONDARY, QFont.DemiBold,
              face=FONT_BODY, track=0.1, smallest=8)
        _text(p, QRectF(14, 26, w - 24, 18), f"+{money(d['reward'])}", 13, GREEN if on else FG_TERTIARY)


class TargetCard(PickCard):
    HEIGHT = 150

    def draw(self, p, d, w, h):
        x, wide = 16, w - 32
        _text(p, QRectF(x, 10, wide, 16), KIND.get(d["kind"], "").upper(), 10, ACCENT, track=1.6)
        when = {"next": "NEXT SEASON", "closed": "WINDOW CLOSED"}.get(d["when"], "")
        _text(p, QRectF(x, 10, wide, 16), when, 9, WARN, align=Qt.AlignRight, track=1.2)
        _text(p, QRectF(x, 30, wide - 60, 30), d["name"], 18, smallest=12)
        _text(p, QRectF(x, 30, wide, 30), d["ovr"], 24, align=Qt.AlignRight)
        _text(p, QRectF(x, 62, wide - 60, 18), f"{d['club'] or 'Free agent'}  ·  {d['age']}", 11, FG_SECONDARY,
              QFont.Normal, face=FONT_BODY, smallest=9)
        gain = d["gain"]
        _text(p, QRectF(x, 60, wide, 20), f"{gain:+d}", 13, GREEN if gain > 0 else FG_TERTIARY, align=Qt.AlignRight)
        p.fillRect(QRectF(x, 92, wide, 1), QColor(BORDER_EM))
        for i, (label, value) in enumerate((("FEE", money(d["fee"]) if d["fee"] else "Free"),
                                            ("WAGE", money(d["wage"])))):
            r = QRectF(x + i * wide / 2, 100, wide / 2 - 6, 14)
            _text(p, r, label, 9, FG_TERTIARY, track=1.4)
            _text(p, r.translated(0, 18).adjusted(0, 0, 0, 6), value, 15)


def stars(p, x, y, n, size=12, of=5):
    """n of 5 stars from x, y."""
    from math import cos, pi, sin
    for i in range(of):
        cx, cy, r = x + size / 2 + i * (size + 3), y + size / 2, size / 2
        pts = [QPointF(cx + (r if k % 2 == 0 else r * 0.45) * sin(k * pi / 5),
                       cy - (r if k % 2 == 0 else r * 0.45) * cos(k * pi / 5)) for k in range(10)]
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(WARN if i < n else FG_MUTED))
        p.drawPolygon(QPolygonF(pts))
    p.setBrush(Qt.NoBrush)


class PersonCard(PickCard):
    """One of your staff: what he does, his name, stars and perk."""

    HEIGHT = 128

    def draw(self, p, d, w, h):
        x, wide, who = 18, w - 36, d.get("who")
        _text(p, QRectF(x, 12, wide, 16), d["label"].upper(), 10, FG_TERTIARY, track=1.6)
        _text(p, QRectF(x, 32, wide, 28), who["name"] if who else "Vacant", 18, FG_PRIMARY if who else WARN,
              smallest=12)
        if who:
            stars(p, x, 66, who["stars"], 14)
            _text(p, QRectF(x, 90, wide - 90, 24), who["perk_text"], 13, GREEN, smallest=10)
        _text(p, QRectF(x, 90, wide, 24), "CHANGE  ›" if who else "HIRE  ›", 11, ACCENT, align=Qt.AlignRight, track=1.2)


class WorkCard(PickCard):
    """Something to build at the ground, its levels as squares, or a new ground."""

    HEIGHT = 64

    def draw(self, p, d, w, h):
        x, wide = 16, w - 32
        p.setFont(tracked_font(FONT_DISPLAY, 14, QFont.Bold, 0.4))
        room = wide - max(96, p.fontMetrics().horizontalAdvance(d["value"])) - 12
        note = d.get("note", "")
        _text(p, QRectF(x, 8, room, 20) if note else QRectF(x, 0, room, h), d["label"], 14, smallest=10)
        _text(p, QRectF(x, 30, room, 18), note, 10, FG_SECONDARY, QFont.Normal, face=FONT_BODY, track=0.1, smallest=8)
        for i in range(d.get("max", 0) if d.get("max", 0) > 1 else 0):
            r = QRectF(x + room - 60 + i * 18, h / 2 - 6, 14, 11)
            if i < d["level"]:
                p.fillRect(r, QColor(GREEN))
            else:
                draw_frame(p, r.toRect(), WARN if d.get("ready") and i == d["level"] else FG_MUTED)
        tone = WARN if d.get("ready") else FG_TERTIARY if not d.get("on") else ACCENT
        _text(p, QRectF(x + wide * 0.5, 0, wide * 0.5, h), d["value"], 14, tone, align=Qt.AlignRight, smallest=10)


class SpotCard(WorkCard):
    """A place for a sponsor: its deal, or free."""

    HEIGHT = 35

    def draw(self, p, d, w, h):
        room, tone = w - 32 - 110, WARN if d.get("ready") else ACCENT if d.get("on") else FG_TERTIARY
        _text(p, QRectF(16, 2, room, 18), d["label"], 12, FG_PRIMARY if d["value"] != "Locked" else FG_TERTIARY,
              smallest=9)
        _text(p, QRectF(16, 18, room, 15), d["note"], 9, FG_SECONDARY, QFont.Normal, face=FONT_BODY, track=0.1)
        _text(p, QRectF(16, 0, w - 32, h), d["value"], 13, tone, align=Qt.AlignRight)


class CrowdView(QWidget):
    """How full your ground was, a bar a home match of the season."""

    SLOTS = 18

    def __init__(self, parent=None):
        super().__init__(parent)
        self.fills = []
        self.setMinimumSize(300, 150)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_fills(self, fills):
        self.fills = list(fills or [])[-self.SLOTS:]
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(BG_RAISED))
        w, h = self.width(), self.height()
        if not self.fills:
            _text(p, QRectF(0, 0, w, h), "No home match yet", 11, FG_TERTIARY, QFont.Normal, Qt.AlignHCenter, FONT_BODY)
            return
        area = QRectF(16, 16, w - 32, h - 32)
        step = area.width() / self.SLOTS
        p.fillRect(QRectF(area.x(), area.y(), area.width(), 1), QColor(BORDER_EM))         # sold out
        for i in range(self.SLOTS):
            x = area.x() + i * step
            if i < len(self.fills):
                fill = max(0.02, min(1.0, self.fills[i]))
                p.fillRect(QRectF(x + 2, area.bottom() - area.height() * fill, step - 4, area.height() * fill),
                           QColor(GREEN if fill >= 0.9 else ACCENT if fill < 0.5 else WARN))
            p.fillRect(QRectF(x + 2, area.bottom(), step - 4, 2), QColor(FG_MUTED))
