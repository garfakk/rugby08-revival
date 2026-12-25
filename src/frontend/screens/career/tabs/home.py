"""
screens/career/tabs/home.py — Home: the next match (crests, form, win
chance, a goal to pick, PLAY) over four tiles and the to-do list; at the right your table and
three headlines. The tournament Home's pieces.
"""
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout, QWidget

from ui.broadcast import Card, display_label, eyebrow_label
from ui.editor_kit import Note, compact_button
from ui.theme import (ACCENT, BORDER_EM, BTN_HEIGHT, FG_MUTED, FG_SECONDARY, FG_TERTIARY, INFO)

from screens.tournament.common import NewsItem, clear_layout, section, standings_table, transparent
from screens.tournament.dashboard import TeamBlock

from ..cards import TileRow, TodoRow
from ..pieces import GoalCard

NEWS_KIND = {"Transfers": "stage", "Squad": "injury", "Club": "result", "Board": "suspension", "Season": "champion"}
CREST = 72
TODO_SHOWN = 3


class HomeTab(QWidget):
    def __init__(self, screen, parent=None):
        super().__init__(parent)
        self.screen = screen
        self.shown = (None, None)       # (tournament, fixture) on the hero
        transparent(self, "careerHome")
        cols = QHBoxLayout(self)
        cols.setContentsMargins(0, 0, 0, 0)
        cols.setSpacing(18)
        left = QVBoxLayout()
        left.setSpacing(10)
        cols.addLayout(left, stretch=3)

        # the hero
        self.hero = Card(stripe=ACCENT)
        hv = QVBoxLayout(self.hero)
        hv.setContentsMargins(18, 10, 16, 12)
        hv.setSpacing(8)
        top = QHBoxLayout()
        top.setSpacing(14)
        self.eyebrow = display_label("", 15, QFont.Bold, track=1.0, color=ACCENT)
        self.eyebrow.setWordWrap(True)
        top.addWidget(self.eyebrow, stretch=1)
        where = QVBoxLayout()
        where.setSpacing(2)
        self.venue = eyebrow_label("", color=FG_TERTIARY, size=10)
        self.weather = eyebrow_label("", color=INFO, size=9)
        for w in (self.venue, self.weather):
            w.setAlignment(Qt.AlignRight)
            where.addWidget(w)
        top.addLayout(where)
        hv.addLayout(top)
        self.match = transparent(QWidget(), "careerMatch")
        mh = QHBoxLayout(self.match)
        mh.setContentsMargins(0, 0, 0, 0)
        mh.setSpacing(12)
        self.home = TeamBlock("home", CREST, 22)
        self.away = TeamBlock("away", CREST, 22)
        mid = QVBoxLayout()
        mid.setSpacing(2)
        mid.addStretch(1)
        vs = display_label("vs", 26, QFont.Bold, track=2.0, color=FG_TERTIARY)
        self.chance = eyebrow_label("", color=FG_SECONDARY, size=10)
        for w in (vs, self.chance):
            w.setAlignment(Qt.AlignCenter)
            mid.addWidget(w)
        mid.addStretch(1)
        mh.addWidget(self.home, stretch=1)
        mh.addLayout(mid)
        mh.addWidget(self.away, stretch=1)
        hv.addWidget(self.match)
        self.goal_row = transparent(QWidget(), "careerGoals")
        gh = QHBoxLayout(self.goal_row)
        gh.setContentsMargins(0, 0, 0, 0)
        gh.setSpacing(8)
        self.goals = []
        for i in range(3):
            g = GoalCard()
            g.activated.connect(lambda i=i: self._pick_goal(i))
            gh.addWidget(g, stretch=1)
            self.goals.append(g)
        hv.addWidget(self.goal_row)
        self.title = display_label("", 30, QFont.Bold, track=1.0)
        self.title.setWordWrap(True)
        hv.addWidget(self.title)
        self.info = Note("", color=FG_SECONDARY)
        hv.addWidget(self.info)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.more_btn = compact_button("MORE  ▾", "neutral", height=BTN_HEIGHT)
        self.sim_btn = compact_button("SIMULATE", "neutral", height=BTN_HEIGHT)
        self.primary_btn = compact_button("PLAY MATCH", "primary", height=BTN_HEIGHT)
        self.more_btn.setMinimumWidth(110)
        self.sim_btn.setMinimumWidth(110)
        self.primary_btn.setMinimumWidth(220)
        self.more_btn.clicked.connect(screen.more_menu)
        self.sim_btn.clicked.connect(screen.simulate)
        self.primary_btn.clicked.connect(lambda: screen.primary_action and screen.primary_action())
        row.addStretch(1)
        for b in (self.more_btn, self.sim_btn, self.primary_btn):
            row.addWidget(b)
        # Registration order = where focus starts: the primary action first.
        for b in (self.primary_btn, self.sim_btn, self.more_btn, *self.goals):
            screen.focus.register(b)
        hv.addLayout(row)
        left.addWidget(self.hero)

        self.tiles = TileRow(4, height=66)
        left.addWidget(self.tiles)
        self.todo, tv = section("to do")
        self.todo_rows = QVBoxLayout()
        self.todo_rows.setSpacing(5)
        tv.setSpacing(6)
        tv.addLayout(self.todo_rows)
        left.addWidget(self.todo)
        left.addStretch(1)

        self.side = transparent(QWidget(), "careerSide")
        side = QHBoxLayout(self.side)
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(18)
        rule = QFrame()
        rule.setFixedWidth(1)
        rule.setStyleSheet(f"background: {BORDER_EM}; border: none;")
        side.addWidget(rule)

        right = QVBoxLayout()
        right.setSpacing(4)
        side.addLayout(right, stretch=1)
        cols.addWidget(self.side, stretch=2)
        self.table_section, sv = section("table")
        sv.setSpacing(4)
        self.table_holder = QVBoxLayout()
        sv.addLayout(self.table_holder)
        self.table_more = compact_button("FULL TABLE  →", "ghost")
        self.table_more.clicked.connect(self._full_table)
        sv.addWidget(self.table_more, alignment=Qt.AlignRight)
        right.addWidget(self.table_section)
        news, nv = section("headlines")
        nv.setSpacing(4)
        card = Card(translucent=True)
        self.news_rows = QVBoxLayout(card)
        self.news_rows.setContentsMargins(6, 2, 6, 2)
        self.news_rows.setSpacing(0)
        nv.addWidget(card)
        self.news_more = compact_button("ALL NEWS  →", "ghost")
        self.news_more.clicked.connect(self._all_news)
        nv.addWidget(self.news_more, alignment=Qt.AlignRight)
        right.addWidget(news)
        right.addStretch(1)
        for b in (self.table_more, self.news_more):
            screen.focus.register(b)
        self._todo_widgets = []

    def _pick_goal(self, i):
        self.screen.session.act("goal", i=i)
        self._show_goals(self.screen.session.view("home").get("next"))

    def _show_goals(self, nxt):
        g = (nxt or {}).get("goal")
        self.goal_row.setVisible(bool(g))
        for i, card in enumerate(self.goals):
            here = bool(g) and i < len(g["options"])
            card.setVisible(here)
            if here:
                card.selected = i == g["picked"]
                card.set_data(g["options"][i])

    def _full_table(self):
        from .season import TABLE
        self.screen.season.set_competition(self._table_of)
        self.screen.open_view(TABLE)

    def _all_news(self):
        from .season import NEWS
        self.screen.open_view(NEWS)

    # ── refresh ──────────────────────────────────────────────────────────
    def refresh(self):
        s = self.screen
        c = s.career
        h = s.session.view("home")
        _due_t, due_f = s.session.due()
        nxt = h.get("next")
        state = h["state"]
        match = state == "match" and nxt is not None
        self.shown = c.find_fixture(nxt["id"]) if match else (None, None)
        self.sim_btn.setVisible(match and due_f is not None)
        self.more_btn.setVisible(state != "sacked" and (state != "season_over" or s.session.can_undo_match()))
        self.match.setVisible(match)
        self.title.setVisible(not match)
        self._show_goals(nxt if match else None)
        for w in (self.venue, self.weather, self.info):
            w.setText("")
        if match:
            self._show_match(nxt)
            if due_f is not None:
                s.set_primary("PLAY MATCH", s.play)
            else:
                s.set_primary("CONTINUE", s.advance)
        elif state == "sacked":
            self.eyebrow.setText("SACKED")
            self.title.setText(f"{h.get('club') or ''} let you go".upper())
            s.set_primary("JOB OFFERS", s.job_offers)
        elif state == "season_over":
            self.eyebrow.setText(f"SEASON {s.season_label()} OVER")
            champ = next((x["champion"] for x in h["champions"]), None)
            self.title.setText((h.get("headline") or (f"Champions: {champ}" if champ else "Season over")).upper())
            self.info.setText("  ·  ".join(f"{x['competition']}: {x['champion']}" for x in h["champions"][:3]))
            s.set_primary("NEXT SEASON", s.next_season)
        else:
            win = h.get("window")
            self.eyebrow.setText(f"{win.upper()} TRANSFER WINDOW" if win else "NEXT WEEK")
            self.title.setText("NO MATCH THIS WEEK")
            s.set_primary("CONTINUE", s.advance)
        self.info.setVisible(bool(self.info.text()))
        self.tiles.set_tiles(h["tiles"])
        self._fill_todo(h["todo"])
        self._fill_table(h.get("mini_table"))
        clear_layout(self.news_rows)
        for n in h["news"]:
            self.news_rows.addWidget(NewsItem({"kind": NEWS_KIND.get(n["kind"], ""), "text": n["text"]},
                                              compact=True, show_day=False))
        if not h["news"]:
            self.news_rows.addWidget(Note("  No news yet.", color=FG_MUTED))
        self.news_more.setVisible(bool(h["news"]))

    def _show_match(self, nxt):
        from app.tournament.calendar import fixture_date, short_date
        t, f = self.shown
        self.eyebrow.setText("  ·  ".join(x for x in (t.name, f.label, "Derby" if nxt.get("rival") else "") if x)
                             .upper())
        self.venue.setText("  ·  ".join(x for x in (short_date(fixture_date(t, f)), nxt.get("venue")) if x).upper())
        crowd = f"{nxt['attendance']:,} crowd" if nxt.get("attendance") else ""
        self.weather.setText("  ·  ".join(x for x in (nxt.get("forecast"), crowd) if x).upper())
        for block, tid in ((self.home, f.home), (self.away, f.away)):
            block.set_team(self.screen.ds, t, tid)
        wp = nxt.get("win_probability")
        self.chance.setText(f"{round(wp * 100)}% WIN CHANCE" if wp is not None else "")

    def _fill_table(self, mt):
        clear_layout(self.table_holder)
        self.table_section.setVisible(bool(mt))
        if not mt:
            return
        c = self.screen.career
        t = c.tournament(mt["id"])
        stage = next(s for s in t.stages if s.kind == "round_robin")
        keep = {r["team"] for r in mt["rows"]}
        self._table_of = t.id
        self.table_section.title.set_title(mt["name"])
        self.table_holder.addWidget(standings_table(
            self.screen.ds, t, stage, stage.groups[0], c.human_ids(), compact=True, form=False,
            up=mt["zones"]["up"] or None, down=mt["zones"]["down"],
            only=lambda tab: [x for x in tab if x[1].team_id in keep]))
        self.table_holder.itemAt(0).widget().set_static()

    def _fill_todo(self, items):
        for w in self._todo_widgets:
            self.screen.focus.unregister(w)
        self._todo_widgets = []
        clear_layout(self.todo_rows)
        self.todo.setVisible(bool(items))
        for it in items[:TODO_SHOWN]:
            row = TodoRow(it)
            row.activated.connect(lambda it=it: self.screen.open_todo(it))
            self.todo_rows.addWidget(row)
            self.screen.focus.register(row)
            self._todo_widgets.append(row)
