"""
screens/career/hub.py — Career mode's front door: NEW, then
the saved careers, newest first (club, nation or
division, season, date in the career, last played), each with a delete
zone. Pad: A open, X delete, Y new, B back.
"""
from datetime import date

from PyQt5.QtCore import QRectF, Qt
from PyQt5.QtGui import QColor, QFont, QPainter
from PyQt5.QtWidgets import QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from app.career.session import CareerSession
from app.input import KEYMAP, Action
from app.screen_base import Screen
from app.season import season_label
from app.tournament.calendar import short_date
from shared.log import get_logger
from ui import motion, stock_screens
from ui.broadcast import HintBar, page_header, tracked_font
from ui.editor_kit import ConfirmDialog
from ui.theme import BG_PAGE, FG_MUTED, FG_PRIMARY, FG_SECONDARY, FG_TERTIARY, FONT_DISPLAY, STOCK, WARN

from screens.tournament.common import ActivatableCard, SectionTitle, clear_layout, team_crest, transparent
from screens.tournament.hub import DeleteZone, NewTile, relative_time

log = get_logger(__name__)


class CareerCard(ActivatableCard):
    """One saved career, as the tournaments' cards: the crest, its name, the
    team(s); the season and the date on the right, and when it was last played."""

    def __init__(self, ds, save, parent=None):
        super().__init__(parent)
        self.save = save
        self.setFixedHeight(108)
        crests = save.get("crests") or []
        self._crest = team_crest(ds, *crests[0], 76) if crests else None
        self.delete_zone = DeleteZone(self)
        self.delete_zone.setToolTip("Delete this career")

    def resizeEvent(self, event):
        self.delete_zone.setGeometry(self.width() - DeleteZone.WIDTH, 0, DeleteZone.WIDTH, self.height())
        super().resizeEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        self.paint_background(p)
        s, w = self.save, self.width() - DeleteZone.WIDTH
        x = 28
        if self._crest is not None:
            p.drawPixmap(20, (self.height() - 76) // 2, self._crest)
            x = 116
        p.setFont(tracked_font(FONT_DISPLAY, 20, QFont.Bold, 0.8))
        p.setPen(QColor(FG_PRIMARY))
        p.drawText(QRectF(x, 20, w - x - 270, 30), Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(s.get("name", "").upper(), Qt.ElideRight, w - x - 270))
        if s.get("error"):
            p.setPen(QColor(WARN))
            p.setFont(tracked_font(FONT_DISPLAY, 11, QFont.DemiBold, 1.4))
            p.drawText(QRectF(x, 60, w - x, 24), Qt.AlignLeft | Qt.AlignVCenter, "SAVE CAN'T BE READ")
            return
        # the club once: not again under a save named after it
        name = s.get("name", "").upper()
        league = "World League" if s.get("division") else ""
        teams = [n for n in (s.get("club"), s.get("nation"), league, s.get("division")) if n and n.upper() not in name]
        p.setFont(tracked_font(FONT_DISPLAY, 12, QFont.Bold, 0.6))
        p.setPen(QColor(FG_SECONDARY))
        p.drawText(QRectF(x, 58, w - x - 270, 26), Qt.AlignLeft | Qt.AlignVCenter, "  ·  ".join(teams).upper())
        season = str(s.get("season") or "")
        p.setFont(tracked_font(FONT_DISPLAY, 10, QFont.Bold, 1.4))
        p.setPen(QColor(FG_TERTIARY))
        try:
            when = short_date(date.fromisoformat(s.get("date", "")[:10]))
        except ValueError:
            when = ""
        if season.isdigit():
            p.drawText(QRectF(w - 270, 26, 250, 18), Qt.AlignRight | Qt.AlignVCenter,
                       "  ·  ".join(b for b in (season_label(season), when) if b).upper())
        p.setFont(tracked_font(FONT_DISPLAY, 10, QFont.DemiBold, 1.0))
        p.setPen(QColor(FG_MUTED))
        p.drawText(QRectF(w - 270, 60, 250, 24), Qt.AlignRight | Qt.AlignVCenter,
                   relative_time(s.get("updated")).upper())


class CareerHubScreen(Screen):
    def __init__(self, ds, on_back, on_new, on_open):
        super().__init__(on_back=on_back)
        self.ds = ds
        self.on_new = on_new
        self.on_open = on_open          # fn(CareerSession, message)
        self._saves = []
        self._cards = []
        self._selected = None
        self._build()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(page_header("Career", on_back=self.on_back_cb))
        body = QWidget()
        body.setObjectName("careerHubBody")
        body.setStyleSheet(f"QWidget#careerHubBody {{ background: {BG_PAGE}; }}")
        bl = QHBoxLayout(body)
        bl.setContentsMargins(80, 28, 80, 24)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        scroll.setMaximumWidth(1200)
        self._scroll = scroll
        holder = transparent(QWidget(), "careerSaves")
        hv = QVBoxLayout(holder)
        hv.setContentsMargins(0, 0, 8, 0)
        hv.setSpacing(10)
        self.new_tile = NewTile(title="NEW CAREER")
        self.new_tile.activated.connect(self.on_new)
        self.new_tile.focused.connect(lambda: self._select(None))
        self.focus.register(self.new_tile)
        self.create_tile = None
        top = QHBoxLayout()
        top.addWidget(self.new_tile)
        hv.addLayout(top)
        hv.addSpacing(30)
        section = transparent(QWidget(), "hub_careers")
        sv = QVBoxLayout(section)
        sv.setContentsMargins(0, 0, 0, 18)
        sv.setSpacing(10)
        self.saves_title = SectionTitle("your careers")
        sv.addWidget(self.saves_title)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(10)
        sv.addLayout(self.rows)
        hv.addWidget(section)
        self.sections = {"saves": (section, self.saves_title, self.rows)}
        hv.addStretch(1)
        scroll.setWidget(holder)
        scroll.viewport().setStyleSheet("background: transparent;")
        if not STOCK:
            bl.addStretch(1)
        bl.addWidget(scroll, stretch=100)
        if not STOCK:
            bl.addStretch(1)
        root.addWidget(body, stretch=1)
        self.hints = HintBar()
        root.addWidget(self.hints)
        if STOCK:
            stock_screens.hub(self, bl, top)

    def on_show(self):
        super().on_show()
        self.reload()
        (self._cards[0] if self._cards else self.new_tile).setFocus()
        motion.stagger_in([self.new_tile] + self._cards[:8], step=55)

    def reload(self):
        self._saves = CareerSession.list_saves()
        for w in self._cards:
            self.focus.unregister(w)
        self._cards = []
        clear_layout(self.rows)
        for s in self._saves:
            card = CareerCard(self.ds, s)
            card.activated.connect(lambda s=s: (self._select(s), self._continue()))
            card.focused.connect(lambda s=s: self._select(s))
            card.delete_zone.clicked.connect(lambda s=s, c=card: (c.setFocus(), self._select(s), self._delete()))
            self.rows.addWidget(card)
            self.focus.register(card)
            self._cards.append(card)
        self.sections["saves"][0].setVisible(bool(self._cards))
        self.saves_title.set_right(str(len(self._cards)))
        self._select(None, force=True)

    def _select(self, s, force=False):
        if s is self._selected and not force:
            return
        self._selected = s
        for c in self._cards:
            c.selected = c.save is s
            c.update()
        self.new_tile.selected = s is None
        self.new_tile.update()
        self.hints.set_hints([("A", "continue"), ("X", "delete"), ("Y", "new"), ("B", "back")] if s
                             else [("A", "new career"),
                                   ("B", "back")])

    def keyPressEvent(self, event):
        action = KEYMAP.get(event.key())
        if action == Action.ALT and self._selected:
            self._delete(); event.accept(); return
        if action == Action.AUX:
            self.on_new(); event.accept(); return
        super().keyPressEvent(event)

    def _continue(self):
        s = self._selected
        if not s or s.get("error"):
            return
        try:
            session = CareerSession.load(s["id"], self.ds)
        except Exception as e:
            log.exception("loading career %s", s["id"])
            ConfirmDialog(self, "Can't open this career", str(e), [("OK", "primary", "ok")],
                          lambda _r: None, cancel_role="ok")
            return
        interrupted = session.has_snapshot("prematch")
        if interrupted:
            session.abandon_game()
        self.on_open(session, "Your last match wasn't finished. It's still to play." if interrupted else "")

    def _delete(self):
        s = self._selected
        if not s:
            return

        def done(role):
            if role == "ok":
                CareerSession.delete(s["id"])
                self._selected = None
                self.reload()
                (self._cards[0] if self._cards else self.new_tile).setFocus()
            else:
                card = next((c for c in self._cards if c.save is s), None)
                if card is not None:
                    card.setFocus()
        ConfirmDialog(self, "Delete career?", f"“{s['name']}” and all its progress will be lost.",
                      [("CANCEL", "neutral", "cancel"), ("DELETE", "danger", "ok")], done)
