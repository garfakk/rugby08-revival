"""
screens/career/tabs/home.py — Home: the next match (crests, form, win
chance, PLAY), four tiles, the to-do list, your table, three headlines.
"""
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ui.broadcast import Card, display_label, eyebrow_label
from ui.editor_kit import Note, compact_button
from ui.theme import ACCENT, BTN_HEIGHT, DANGER_LITE, FG_MUTED, FG_SECONDARY, FG_TERTIARY, GREEN

from screens.tournament.common import (YOU_TINT, DataTable, FormStrip, NewsItem, PixmapLabel, ProgressStrip, clear_layout,
                                       tournament_crest)

from ..cards import Block, TileRow, TodoRow

NEWS_KIND = {"Transfers": "stage", "Squad": "injury", "Club": "result", "Board": "suspension", "Season": "champion"}


class _Side(QWidget):
    """One team of the hero: crest, name, form."""

    def __init__(self, right=False, parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(14)
        self.crest = PixmapLabel(52)
        col = QVBoxLayout()
        col.setSpacing(4)
        self.name = display_label("", 24, QFont.Bold, track=0.6)
        self.form = FormStrip(cell=14, align_right=right)
        col.addStretch(1)
        col.addWidget(self.name, alignment=Qt.AlignRight if right else Qt.AlignLeft)
        col.addWidget(self.form)
        col.addStretch(1)
        if right:
            h.addStretch(1)
            h.addLayout(col)
            h.addWidget(self.crest)
        else:
            h.addWidget(self.crest)
            h.addLayout(col)
            h.addStretch(1)

    def set_team(self, pix, name, form):
        self.crest.set_pixmap(pix)
        self.name.setText(name.upper())
        self.form.set_form(form)


class HomeTab(QWidget):
    def __init__(self, screen, parent=None):
        super().__init__(parent)
        self.screen = screen
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)

        self.hero = Card(stripe=ACCENT)
        hv = QVBoxLayout(self.hero)
        hv.setContentsMargins(22, 10, 22, 10)
        hv.setSpacing(4)
        top = QHBoxLayout()
        self.eyebrow = eyebrow_label("", color=ACCENT, size=12)
        self.when = eyebrow_label("", color=FG_SECONDARY, size=12)
        top.addWidget(self.eyebrow)
        top.addStretch(1)
        top.addWidget(self.when)
        hv.addLayout(top)
        self.match = QWidget()
        self.match.setAttribute(Qt.WA_TranslucentBackground)
        self.match.setStyleSheet("background: transparent;")
        mh = QHBoxLayout(self.match)
        mh.setContentsMargins(0, 0, 0, 0)
        mh.setSpacing(18)
        self.home = _Side()
        self.away = _Side(right=True)
        mid = QVBoxLayout()
        mid.setSpacing(4)
        self.vs = display_label("V", 22, QFont.Bold, color=FG_MUTED)
        self.vs.setAlignment(Qt.AlignHCenter)
        self.chance = eyebrow_label("", color=FG_SECONDARY, size=10)
        self.chance.setAlignment(Qt.AlignHCenter)
        self.chance_bar = ProgressStrip(height=5, color=GREEN)
        self.chance_bar.setFixedWidth(150)
        mid.addStretch(1)
        mid.addWidget(self.vs, alignment=Qt.AlignHCenter)
        mid.addWidget(self.chance_bar, alignment=Qt.AlignHCenter)
        mid.addWidget(self.chance, alignment=Qt.AlignHCenter)
        mid.addStretch(1)
        mh.addWidget(self.home, stretch=1)
        mh.addLayout(mid)
        mh.addWidget(self.away, stretch=1)
        hv.addWidget(self.match)
        self.title = display_label("", 26, QFont.Bold, track=0.8)
        self.title.setWordWrap(True)
        hv.addWidget(self.title)
        bottom = QHBoxLayout()
        bottom.setSpacing(10)
        self.info = Note("", color=FG_TERTIARY)
        bottom.addWidget(self.info, stretch=1)
        self.more_btn = compact_button("MORE  ▾", "neutral", height=BTN_HEIGHT)
        self.sim_btn = compact_button("SIMULATE", "neutral", height=BTN_HEIGHT)
        self.primary_btn = compact_button("PLAY MATCH", "primary", height=BTN_HEIGHT)
        self.primary_btn.setMinimumWidth(220)
        self.more_btn.clicked.connect(screen.more_menu)
        self.sim_btn.clicked.connect(screen.simulate)
        self.primary_btn.clicked.connect(lambda: screen.primary_action and screen.primary_action())
        for b in (self.more_btn, self.sim_btn, self.primary_btn):
            bottom.addWidget(b)
        for b in (self.primary_btn, self.sim_btn, self.more_btn):
            screen.focus.register(b)
        hv.addLayout(bottom)
        v.addWidget(self.hero)

        self.tiles = TileRow(4)
        v.addWidget(self.tiles)

        row = QHBoxLayout()
        row.setSpacing(10)
        self.todo = Block("to do")
        self.todo_rows = QVBoxLayout()
        self.todo_rows.setSpacing(6)
        self.todo.body.addLayout(self.todo_rows)
        self.todo.body.addStretch(1)
        row.addWidget(self.todo, stretch=3)
        self.table_block = Block("table")
        self.table = DataTable(["#", "Team", "P", "PD", "Pts"], stretch_col=1, widths={0: 28, 2: 30, 3: 56, 4: 40})
        self.table.set_static()
        self.table.horizontalHeader().hide()
        self.table.ROW_H = 28
        self.table_block.body.addWidget(self.table)
        self.table_block.body.addStretch(1)
        row.addWidget(self.table_block, stretch=4)
        self.news = Block("news")
        self.news_rows = QVBoxLayout()
        self.news_rows.setSpacing(0)
        self.news.body.addLayout(self.news_rows)
        self.news.body.addStretch(1)
        row.addWidget(self.news, stretch=4)
        v.addLayout(row, stretch=1)
        self._todo_widgets = []

    # ── refresh ──────────────────────────────────────────────────────────
    def refresh(self):
        s = self.screen
        c = s.career
        h = s.session.view("home")
        due_t, due_f = s.session.due()
        nxt = h.get("next")
        state = h["state"]
        self.sim_btn.setVisible(due_f is not None)
        self.match.setVisible(state == "match" and nxt is not None)
        self.title.setVisible(not self.match.isVisible())
        self.when.setText("")
        if state == "sacked":
            self.eyebrow.setText("SACKED")
            self.title.setText(f"{h.get('club') or ''} let you go".upper())
            self.info.setText("")
            s.set_primary("JOB OFFERS" if c.mode == "world_league" else "", s.job_offers)
        elif state == "season_over":
            self.eyebrow.setText(f"SEASON {s.season_label()} OVER")
            champ = next((x["champion"] for x in h["champions"]), None)
            self.title.setText((h.get("headline") or (f"Champions: {champ}" if champ else "Season over")).upper())
            self.info.setText("  ·  ".join(f"{x['competition']}: {x['champion']}" for x in h["champions"][:3]))
            s.set_primary("NEXT SEASON", s.next_season)
        elif state == "match" and nxt:
            t, f = c.find_fixture(nxt["id"])
            self.eyebrow.setText(f"{nxt['competition']}  ·  {nxt.get('round') or ''}".upper())
            from app.tournament.calendar import fixture_date, short_date
            self.when.setText(short_date(fixture_date(t, f)).upper())
            self.home.set_team(tournament_crest(s.ds, t, f.home, 52), nxt["home_name"], nxt.get("home_form") or [])
            self.away.set_team(tournament_crest(s.ds, t, f.away, 52), nxt["away_name"], nxt.get("away_form") or [])
            wp = nxt.get("win_probability")
            self.chance_bar.setVisible(wp is not None)
            self.chance.setText(f"{round(wp * 100)}% WIN CHANCE" if wp is not None else "")
            if wp is not None:
                self.chance_bar.set_value(wp)
            bits = [nxt.get("venue")]
            if nxt.get("attendance"):
                bits.append(f"{nxt['attendance']:,} crowd")
            bits.append(nxt.get("forecast"))
            self.info.setText("  ·  ".join(b for b in bits if b))
            if due_f is not None:
                s.set_primary("PLAY MATCH", s.play)
            else:
                s.set_primary("CONTINUE", s.advance)
        else:
            win = h.get("window")
            self.eyebrow.setText(f"{win.upper()} TRANSFER WINDOW" if win else "")
            self.title.setText("NO MATCH THIS WEEK")
            self.info.setText("")
            s.set_primary("CONTINUE", s.advance)
        self.tiles.set_tiles(h["tiles"])
        self._fill_todo(h["todo"])
        mt = h.get("mini_table")
        self.table_block.setVisible(bool(mt))
        if mt:
            self.table_block._title = mt["name"].upper()
            self.table_block.update()
            z = mt.get("zones") or {}
            zone = lambda pos: (GREEN if pos <= z.get("up", 0) else
                                DANGER_LITE if pos > z.get("n", 99) - z.get("down", 0) else None)
            rows = [[(r["pos"], zone(r["pos"])) if zone(r["pos"]) else r["pos"], r["name"], r["p"], f"{r['pd']:+}" if r["p"] else "0", {"text": r["pts"], "bold": True}]
                    for r in mt["rows"]]
            self.table.set_rows(rows, tint={i: YOU_TINT for i, r in enumerate(mt["rows"]) if r["mine"]})
            self.table.setFixedHeight(self.table.ROW_H * len(rows) + 4)
        clear_layout(self.news_rows)
        for n in h["news"]:
            self.news_rows.addWidget(NewsItem({"kind": NEWS_KIND.get(n["kind"], ""), "text": n["text"]},
                                              compact=True, show_day=False))
        if not h["news"]:
            self.news_rows.addWidget(Note("No news yet", color=FG_TERTIARY))

    def _fill_todo(self, items):
        for w in self._todo_widgets:
            self.screen.focus.unregister(w)
        self._todo_widgets = []
        clear_layout(self.todo_rows)
        for it in items[:4]:
            row = TodoRow(it)
            row.activated.connect(lambda it=it: self.screen.open_todo(it))
            self.todo_rows.addWidget(row)
            self.screen.focus.register(row)
            self._todo_widgets.append(row)
        if not items:
            self.todo_rows.addWidget(Note("All done", color=FG_TERTIARY))
