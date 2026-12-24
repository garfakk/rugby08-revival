"""
screens/career/cards.py — The career screens' building blocks: a number
with a word (Tile), a bar with a word (Meter), a to-do line, an upgrade
track, a block title, the player sheet.
"""
from PyQt5.QtCore import QRectF, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QPainter
from PyQt5.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from ui.broadcast import draw_frame, tracked_font
from ui.editor_kit import SegmentField, compact_button
from ui.theme import (ACCENT, BG_CARD, BG_RAISED, BORDER, DANGER_LITE, FG_MUTED, FG_PRIMARY, FG_SECONDARY,
                      FG_TERTIARY, FONT_BODY, FONT_DISPLAY, GREEN, INFO, WARN)

from screens.tournament.common import ActivatableCard

TONES = {"good": GREEN, "warn": WARN, "bad": DANGER_LITE, "info": INFO, "": FG_PRIMARY, None: FG_PRIMARY}


def money(v) -> str:
    """The career's money (thousands): 950k, 3.1M."""
    if v is None:
        return "–"
    v = float(v)
    return f"{v / 1000:.1f}M" if abs(v) >= 1000 else f"{round(v)}k"


class Block(QWidget):
    """A plain card with a small title: the body is `self.body` (a VBox)."""

    def __init__(self, title="", right="", parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, False)
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 10, 16, 12)
        v.setSpacing(8)
        self._title, self._right = title.upper(), right
        if title:
            v.addSpacing(16)
        self.body = v

    def set_right(self, text):
        self._right = text or ""
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(BG_CARD))
        draw_frame(p, self.rect(), BORDER)
        if self._title:
            p.setFont(tracked_font(FONT_DISPLAY, 10, QFont.Bold, 1.6))
            p.setPen(QColor(ACCENT))
            p.drawText(QRectF(16, 8, self.width() - 32, 18), Qt.AlignLeft | Qt.AlignVCenter, self._title)
            if self._right:
                p.setPen(QColor(FG_TERTIARY))
                p.drawText(QRectF(16, 8, self.width() - 32, 18), Qt.AlignRight | Qt.AlignVCenter,
                           self._right.upper())


class Tile(QWidget):
    """A big number, a caption, an optional bar and a short note."""

    def __init__(self, parent=None, height=74):
        super().__init__(parent)
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.data = {}

    def set_data(self, d):
        self.data = dict(d or {})
        self.setToolTip(self.data.get("tip", ""))
        self.update()

    def paintEvent(self, event):
        d = self.data
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        h = r.height()
        p.fillRect(r, QColor(BG_RAISED))
        tone = TONES.get(d.get("tone"), FG_PRIMARY)
        p.fillRect(QRectF(0, 0, 3, h), QColor(tone if d.get("tone") else BORDER))
        p.setFont(tracked_font(FONT_DISPLAY, 9, QFont.Bold, 1.6))
        p.setPen(QColor(FG_TERTIARY))
        p.drawText(QRectF(14, 5, r.width() - 24, 15), Qt.AlignLeft | Qt.AlignVCenter, str(d.get("label", "")).upper())
        extra = d.get("meter") is not None or d.get("note")
        big = QRectF(14, 19, r.width() - 24, (h - 40) if extra else (h - 24))
        p.setFont(tracked_font(FONT_DISPLAY, 22, QFont.Bold, 0.4))
        p.setPen(QColor(tone))
        p.drawText(big, Qt.AlignLeft | Qt.AlignVCenter, str(d.get("value", "–")))
        if d.get("meter") is not None:
            y = h - 13
            p.fillRect(QRectF(14, y, r.width() - 28, 5), QColor(FG_MUTED).darker(140))
            p.fillRect(QRectF(14, y, (r.width() - 28) * max(0.0, min(1.0, d["meter"])), 5), QColor(tone))
        elif d.get("note"):
            p.setFont(tracked_font(FONT_BODY, 9, QFont.Normal, 0.2))
            p.setPen(QColor(FG_SECONDARY))
            p.drawText(QRectF(14, h - 20, r.width() - 24, 16), Qt.AlignLeft | Qt.AlignVCenter,
                       p.fontMetrics().elidedText(str(d["note"]), Qt.ElideRight, int(r.width() - 24)))


class TileRow(QWidget):
    def __init__(self, n=4, parent=None, height=74):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        self.tiles = [Tile(height=height) for _ in range(n)]
        for t in self.tiles:
            h.addWidget(t, stretch=1)

    def set_tiles(self, rows):
        for i, t in enumerate(self.tiles):
            t.setVisible(i < len(rows))
            if i < len(rows):
                t.set_data(rows[i])


class Meter(QWidget):
    """A label, a bar and a word: JOB SECURITY ▬▬▬▬▬▬░░ Stable."""

    def __init__(self, label="", parent=None):
        super().__init__(parent)
        self.setFixedHeight(40)
        self.label, self.value, self.word, self.tone = label, 0.0, "", ""

    def set_value(self, value, word="", tone=""):
        self.value, self.word, self.tone = max(0.0, min(1.0, float(value or 0))), word, tone
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        r = QRectF(self.rect())
        p.setFont(tracked_font(FONT_DISPLAY, 9, QFont.Bold, 1.6))
        p.setPen(QColor(FG_TERTIARY))
        p.drawText(QRectF(0, 0, r.width(), 16), Qt.AlignLeft | Qt.AlignVCenter, self.label.upper())
        color = QColor(TONES.get(self.tone, FG_PRIMARY))
        p.setFont(tracked_font(FONT_DISPLAY, 12, QFont.Bold, 0.6))
        p.setPen(color)
        p.drawText(QRectF(0, 0, r.width(), 16), Qt.AlignRight | Qt.AlignVCenter, self.word)
        p.fillRect(QRectF(0, 24, r.width(), 8), QColor(FG_MUTED).darker(140))
        p.fillRect(QRectF(0, 24, r.width() * self.value, 8), color)


class TodoRow(ActivatableCard):
    """One thing that wants a decision: a stripe in its colour and the text."""

    def __init__(self, item, parent=None):
        super().__init__(parent, stripe=TONES.get(item.get("severity"), INFO))
        self.item = item
        self.setFixedHeight(38)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def paintEvent(self, event):
        p = QPainter(self)
        self.paint_background(p)
        p.setFont(tracked_font(FONT_BODY, 11, QFont.DemiBold, 0.2))
        p.setPen(QColor(FG_PRIMARY))
        p.drawText(QRectF(16, 0, self.width() - 44, self.height()), Qt.AlignLeft | Qt.AlignVCenter,
                   self.item.get("text", ""))
        p.setPen(QColor(FG_TERTIARY))
        p.drawText(QRectF(0, 0, self.width() - 14, self.height()), Qt.AlignRight | Qt.AlignVCenter, "›")


class Pips(QWidget):
    """Level as filled squares: ■■■□□."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(14)
        self.level, self.max, self.building = 0, 5, False

    def set_level(self, level, mx, building=False):
        self.level, self.max, self.building = level, mx, building
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        for i in range(self.max):
            r = QRectF(i * 20, 1, 16, 12)
            if i < self.level:
                p.fillRect(r, QColor(GREEN))
            elif i == self.level and self.building:
                p.fillRect(r, QColor(WARN))
            else:
                draw_frame(p, r.toRect(), FG_MUTED)


class TrackTile(QWidget):
    """An upgrade track: name, pips, what it does, the UPGRADE button."""

    upgrade = pyqtSignal(str)

    def __init__(self, key, parent=None):
        super().__init__(parent)
        self.key = key
        self.setFixedHeight(96)
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 10, 14, 10)
        v.setSpacing(6)
        top = QHBoxLayout()
        from ui.broadcast import eyebrow_label
        self.name = eyebrow_label("", color=FG_PRIMARY, size=12)
        top.addWidget(self.name)
        top.addStretch(1)
        self.pips = Pips()
        self.pips.setFixedWidth(100)
        top.addWidget(self.pips)
        v.addLayout(top)
        bottom = QHBoxLayout()
        self.effect = eyebrow_label("", color=FG_TERTIARY, size=9)
        bottom.addWidget(self.effect)
        bottom.addStretch(1)
        self.button = compact_button("UPGRADE", "neutral")
        self.button.setToolTip("Upgrade")
        self.button.clicked.connect(lambda: self.upgrade.emit(self.key))
        bottom.addWidget(self.button)
        v.addLayout(bottom)

    def set_track(self, t):
        self.name.setText(t["label"].upper())
        self.pips.set_level(t["level"], t["max"], t.get("building"))
        self.effect.setText(t["effect"])
        if t.get("building"):
            self.button.setText("READY NEXT SEASON")
            self.button.setEnabled(False)
        elif t.get("cost") is None:
            self.button.setText("MAX")
            self.button.setEnabled(False)
        else:
            self.button.setText(f"▲  {money(t['cost'])}")
            self.button.setEnabled(bool(t.get("affordable")))

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(BG_RAISED))


class PlayerHead(QWidget):
    """The player sheet's top: big overall, name, position · age · club."""

    def __init__(self, p, parent=None):
        super().__init__(parent)
        self.p = p
        self.setFixedHeight(64)

    def paintEvent(self, event):
        p, d = QPainter(self), self.p
        p.setRenderHint(QPainter.Antialiasing)
        box = QRectF(0, 0, 64, 64)
        p.fillRect(box, QColor(BG_RAISED))
        p.setFont(tracked_font(FONT_DISPLAY, 28, QFont.Bold, 0.2))
        p.setPen(QColor(FG_PRIMARY))
        p.drawText(box, Qt.AlignCenter, str(d.get("ovr", "")))
        p.setFont(tracked_font(FONT_DISPLAY, 9, QFont.Bold, 1.4))
        p.setPen(QColor(FG_TERTIARY))
        p.drawText(QRectF(0, 46, 64, 16), Qt.AlignCenter, "OVR")
        x = 80
        bits = [str(d.get("position", "")).replace("_", " "), f"age {d.get('age')}", d.get("club", "")]
        if d.get("lock"):
            bits.append({"elite": "Elite only", "d1": "Division 1+", "d2": "Division 2+"}.get(d["lock"], ""))
        p.setFont(tracked_font(FONT_BODY, 11, QFont.Normal, 0.2))
        p.setPen(QColor(FG_SECONDARY))
        p.drawText(QRectF(x, 0, self.width() - x, 64), Qt.AlignLeft | Qt.AlignVCenter,
                   "  ·  ".join(b for b in bits if b))


def player_sheet(p, years=True, terms=""):
    """The player sheet's body: (widget, years field or None)."""
    from screens.tournament.squad import StatTiles
    w = QWidget()
    w.setAttribute(Qt.WA_StyledBackground, False)
    v = QVBoxLayout(w)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(10)
    v.addWidget(PlayerHead(p))
    caps = ["Form", "Morale", "Fitness", "Potential"] if p.get("potential") else ["Form", "Morale", "Fitness"]
    tiles = StatTiles(caps)
    vals = [p.get("form"), p.get("morale"), p.get("fitness")] + ([p.get("potential")] if p.get("potential") else [])
    tiles.set_values(vals)
    v.addWidget(tiles)
    line = p.get("season_line") or {}
    if any(line.values()):
        season = StatTiles(["Games", "Tries", "Tackles", "Player of the match"])
        season.set_values([line.get("apps", 0), line.get("tries", 0), line.get("tackles", 0), line.get("motm", 0)])
        v.addWidget(season)
    if terms:
        from ui.editor_kit import Note
        v.addWidget(Note(terms, color=FG_SECONDARY))
    field = None
    if years:
        field = SegmentField("Years", [1, 2, 3], display=lambda y: f"{y} year{'s' if y > 1 else ''}")
        field.set_value(2)
        v.addWidget(field)
    return w, field
