"""
screens/career/widgets.py — pieces of the career dashboard:

  TrophyCard      one competition on the cabinet's shelf: its emblem, how
                  many titles and when, the best run when there is none
  season_review() the season just finished, shown after NEXT SEASON: the
                  final place and champion, the board's verdict, the money,
                  who left, retired and came up from the academy, who
                  progressed most
"""
from PyQt5.QtCore import QRectF, Qt
from PyQt5.QtGui import QColor, QFont, QPainter
from PyQt5.QtWidgets import QGridLayout, QScrollArea, QVBoxLayout, QWidget

from ui.broadcast import eyebrow_label, tracked_font
from ui.editor_kit import ConfirmDialog, Note
from ui.theme import (ACCENT, AWAY_TINT, BG_PANEL, BORDER, DANGER_LITE, FG_PRIMARY, FG_SECONDARY,
                      FG_TERTIARY, FONT_DISPLAY, GREEN, WARN)

from screens.tournament.common import competition_emblem

RESULT_LABEL = {"winner": "champions", "runner_up": "runner-up", "semi_final": "semi-final",
                "quarter_final": "quarter-final", "pool": "pool"}
RESULT_RANK = {"winner": 0, "runner_up": 1, "semi_final": 2, "quarter_final": 3, "pool": 4}


def ordinal(n):
    n = int(n)
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


class TrophyCard(QWidget):
    """A shelf entry: the competition's emblem, its titles (with the years)
    or, with none, its best run."""

    W, H = 236, 214

    def __init__(self, ds, shelf, parent=None):
        super().__init__(parent)
        self.setFixedSize(self.W, self.H)
        self.shelf = shelf
        self._emblem = competition_emblem(ds, {"branding": shelf.get("family") or shelf.get("trophy"),
                                               "name": shelf["competition"]}, 92)
        eds = shelf["editions"]
        self._won = sorted(str(e["season"]) for e in eds if e["result"] == "winner")
        best = min(eds, key=lambda e: (RESULT_RANK.get(e["result"], 9), e.get("place") or 99))
        self._best = (RESULT_LABEL.get(best["result"], best["result"])
                      + (f" ({ordinal(best['place'])})" if best["result"] == "pool" and best.get("place") else "")
                      + f" · {best['season']}")
        self.setToolTip("\n".join(f"{e['season']}: {RESULT_LABEL.get(e['result'], e['result'])}" for e in eds))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        w, h = self.width(), self.height()
        won = bool(self._won)
        p.setPen(QColor(AWAY_TINT if won else BORDER))
        p.setBrush(QColor(BG_PANEL))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 6, 6)
        if not won:
            p.setOpacity(0.45)
        p.drawPixmap(int((w - self._emblem.width()) / 2), 14, self._emblem)
        p.setOpacity(1.0)
        p.setPen(QColor(FG_PRIMARY))
        p.setFont(tracked_font(FONT_DISPLAY, 11, QFont.Bold, 0.8))
        p.drawText(QRectF(8, 112, w - 16, 22), Qt.AlignCenter,
                   p.fontMetrics().elidedText(self.shelf["competition"].upper(), Qt.ElideRight, w - 16))
        p.setPen(QColor(AWAY_TINT if won else FG_TERTIARY))
        p.setFont(tracked_font(FONT_DISPLAY, 20 if won else 12, QFont.Bold, 1.0))
        n = len(self._won)
        p.drawText(QRectF(8, 136, w - 16, 32), Qt.AlignCenter,
                   (f"{n} TITLE" + ("S" if n > 1 else "")) if won else "NO TITLE YET")
        p.setPen(QColor(FG_SECONDARY))
        p.setFont(tracked_font(FONT_DISPLAY, 10, QFont.DemiBold, 0.6))
        sub = "  ".join(self._won[-6:]) if won else f"best: {self._best}"
        p.drawText(QRectF(8, 172, w - 16, 30), Qt.AlignCenter | Qt.TextWordWrap, sub)


def shelf_grid(ds, shelves, columns=4):
    """A widget with a TrophyCard per shelf, in rows of `columns`."""
    holder = QWidget()
    holder.setObjectName("trophyShelf")
    holder.setStyleSheet("QWidget#trophyShelf { background: transparent; }")
    grid = QGridLayout(holder)
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setHorizontalSpacing(14)
    grid.setVerticalSpacing(14)
    for i, sh in enumerate(shelves):
        grid.addWidget(TrophyCard(ds, sh), i // columns, i % columns, alignment=Qt.AlignLeft)
    grid.setColumnStretch(columns, 1)
    return holder


def _block(v, title, lines, color=FG_SECONDARY):
    if not lines:
        return
    v.addWidget(eyebrow_label(title, color=ACCENT, size=11))
    for text, c in lines:
        n = Note(text, color=c or color)
        n.setWordWrap(True)
        v.addWidget(n)


def season_review(screen, summary, club_name, on_close):
    """The season just finished, in a dialog over `screen`."""
    s = summary or {}
    content = QWidget()
    content.setObjectName("seasonReview")
    content.setStyleSheet("QWidget#seasonReview { background: transparent; }")
    v = QVBoxLayout(content)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(4)
    place = s.get("user_place")
    head = []
    if place:
        head.append((f"{club_name}: {ordinal(place)} in the league", GREEN if place <= 2 else FG_PRIMARY))
    if s.get("champion"):
        head.append((f"Champions: {s['champion']}", AWAY_TINT))
    _block(v, "the league", head)
    b = s.get("board") or {}
    if b:
        lines = [(f"The board is {b['verdict']} (confidence {round(b.get('confidence', 0))}/100)",
                  GREEN if b["verdict"] == "delighted" else WARN if b["verdict"] == "disappointed" else FG_PRIMARY)]
        for o in b.get("objectives") or []:
            lines.append((("✔ " if o.get("met") else "✘ ") + o["text"], GREEN if o.get("met") else DANGER_LITE))
        if b.get("sacked"):
            lines.append(("You are sacked.", DANGER_LITE))
        _block(v, "the board", lines)
    money = s.get("money") or {}
    if money:
        lines = sorted(money.get("lines", {}).items(), key=lambda kv: kv[1])
        text = "  ·  ".join(f"{k} {round(x / 1000, 2)}M" if abs(x) >= 1000 else f"{k} {x}k" for k, x in lines)
        _block(v, "money", [(f"Cash at the end of the season: {money['cash']}k", GREEN if money["cash"] >= 0
                             else DANGER_LITE), (text, FG_TERTIARY)])
    people = []
    if s.get("leavers"):
        people.append(("Contracts ended: " + ", ".join(s["leavers"]), WARN))
    if s.get("retired"):
        people.append(("Retiring: " + ", ".join(s["retired"]), FG_SECONDARY))
    if s.get("youth"):
        people.append(("From the academy: " + ", ".join(s["youth"]), GREEN))
    if s.get("sponsors_left"):
        people.append(("Sponsors leaving: " + ", ".join(s["sponsors_left"]), WARN))
    _block(v, "comings and goings", people)
    prog = []
    up = [f"{n} {d:+}" for d, n in s.get("progress_top") or [] if d > 0][:4]
    down = [f"{n} {d:+}" for d, n in s.get("progress_bottom") or [] if d < 0][-4:]
    if up:
        prog.append(("Most improved: " + ", ".join(up), GREEN))
    if down:
        prog.append(("Declined: " + ", ".join(down), FG_TERTIARY))
    _block(v, "the squad", prog)
    v.addStretch(1)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QScrollArea.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
    scroll.viewport().setStyleSheet("background: transparent;")
    scroll.setWidget(content)
    # fits a laptop window (1280x690): the rest scrolls
    scroll.setFixedHeight(min(content.sizeHint().height() + 8, max(220, screen.height() - 300)))
    ConfirmDialog(screen, f"Season {s.get('season', '')} review · {club_name}", "", [("NEW SEASON", "primary", "ok")],
                  lambda _r: on_close(), cancel_role="ok", content=scroll, width=860)
