"""
screens/career/widgets.py — pieces of the career dashboard:

  TrophyCard      one competition on the cabinet's shelf: its emblem, how
                  many titles and when, the best run when there is none
  season_review() the season just finished, shown after NEXT SEASON: four
                  tiles (place, verdict or promotion, money or points,
                  trophies or security), goals, comings and goings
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


def _line(v, text, color=FG_SECONDARY):
    n = Note(text, color=color)
    n.setWordWrap(True)
    v.addWidget(n)


def _review_tiles(s):
    """The four big numbers of a season review."""
    from .cards import money
    if s.get("mode") == "world_league":
        moved = s.get("moved")
        return [{"label": s.get("division", ""), "value": ordinal(s["place"]) if s.get("place") else "–",
                 "note": f"of {s.get('of')}", "tone": "good" if s.get("place") == 1 else ""},
                {"label": "Next season", "value": {"up": "Promoted", "down": "Relegated"}.get(moved, "Stayed"),
                 "note": s.get("new_division", ""), "tone": {"up": "good", "down": "bad"}.get(moved, "")},
                {"label": "Points", "value": str(s.get("points", 0))},
                {"label": "Job security", "value": f"{round(s.get('security', 0))}", "meter": s.get("security", 0) / 100,
                 "tone": "bad" if s.get("security", 0) < 25 else "warn" if s.get("security", 0) < 45 else "good"}]
    b = s.get("board") or {}
    cash = (s.get("money") or {}).get("cash")
    verdict = b.get("verdict", "")
    return [{"label": "League", "value": ordinal(s["user_place"]) if s.get("user_place") else "–",
             "note": f"champions {s['champion']}" if s.get("champion") else "",
             "tone": "good" if s.get("user_place") == 1 else ""},
            {"label": "Board", "value": verdict.capitalize() or "–",
             "tone": {"delighted": "good", "disappointed": "bad"}.get(verdict, "")},
            {"label": "Funds", "value": money(cash) if cash is not None else "–",
             "tone": "bad" if cash is not None and cash < 0 else ""},
            {"label": "Trophies", "value": str(len(s.get("won") or []))}]


def season_review(screen, summary, club_name, on_close):
    """The season just finished, in a dialog over `screen`: four tiles, the
    goals met or missed, who came and went, who grew."""
    from .cards import TileRow
    s = summary or {}
    content = QWidget()
    content.setObjectName("seasonReview")
    content.setStyleSheet("QWidget#seasonReview { background: transparent; }")
    v = QVBoxLayout(content)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(6)
    tiles = TileRow(4)
    tiles.set_tiles(_review_tiles(s))
    v.addWidget(tiles)
    v.addSpacing(6)
    goals = s.get("goals") or (s.get("board") or {}).get("objectives") or []
    for o in goals:
        _line(v, ("✔  " if o.get("met") else "✘  ") + o["text"], GREEN if o.get("met") else DANGER_LITE)
    if (s.get("board") or {}).get("sacked"):
        _line(v, "Sacked", DANGER_LITE)
    if s.get("won"):
        _line(v, "Won: " + ", ".join(s["won"]), AWAY_TINT)
    if s.get("champions"):
        _line(v, "  ·  ".join(f"{k}: {x}" for k, x in s["champions"].items()), FG_TERTIARY)
    if s.get("cup"):
        _line(v, f"World League Cup: {s['cup']}", FG_TERTIARY)
    people = [("Left", s.get("leavers"), WARN), ("Retired", s.get("retired"), FG_SECONDARY),
              ("Academy", s.get("youth"), GREEN), ("Sponsors leaving", s.get("sponsors_left"), WARN)]
    for label, names, color in people:
        if names:
            _line(v, f"{label}: " + ", ".join(names), color)
    up = [f"{n} {d:+}" for d, n in s.get("progress_top") or [] if d > 0][:4]
    if up:
        _line(v, "Most improved: " + ", ".join(up), GREEN)
    v.addStretch(1)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QScrollArea.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
    scroll.viewport().setStyleSheet("background: transparent;")
    scroll.setWidget(content)
    scroll.setFixedHeight(min(content.sizeHint().height() + 8, max(220, screen.height() - 300)))
    season = s.get("season", "")
    label = f"{int(season) - 1}-{str(season)[-2:]}" if str(season).isdigit() else season
    ConfirmDialog(screen, f"Season {label} · {club_name}", "", [("NEW SEASON", "primary", "ok")],
                  lambda _r: on_close(), cancel_role="ok", content=scroll, width=820)
