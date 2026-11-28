"""
screens/career/dashboard.py — The running career.

The header (your club, the season, the date) over the tabs:

  Home         the next match with ONE primary action (PLAY MATCH in the
               game / CONTINUE to the next match / NEXT SEASON), ENTER
               RESULT and SIMULATE beside it, MORE for the rest (a week
               only, the rest of the season, undo your last match); the
               club at a glance and the latest news
  Squad        the default lineup (the tournament squad screen, on the
               competition of your next match)
  Players      contracts, wages, form, morale, fatigue: open a player to
               renew, release, list, retrain or set his training focus
  Competition  each competition of the season: table and fixtures
  Club         money, payroll and cap, the board, the ledger
  Market       other clubs' players and free agents (scouted ratings are
               ranges until scouted), offers for yours
  Staff        your staff and the ones you can hire
  Stadium      tickets, pitch, facilities, renting a bigger ground
  Sponsors     your deals and the offers
  Cabinet      your honours, awards and records
  News         everything that happened
  Nation       the national squad you pick (national coach only)

Every action goes through the CareerSession, which saves at each step.
Pad: Q/E switch tabs, A select, B back (to the main menu).
"""
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import QHBoxLayout, QStackedWidget, QVBoxLayout, QWidget

from app.career import club as C
from app.career import players as P
from app.input import KEYMAP, Action
from app.screen_base import Screen
from app.tournament import report
from ui.broadcast import Card, HintBar, display_label, eyebrow_label, page_header
from ui.dropdown import PopupList
from ui.editor_kit import (ChoiceField, ConfirmDialog, FormDialog, Note, NumberField, TabPage, TabStrip,
                           TextField, compact_button)
from ui.theme import ACCENT, BG_BASE, BTN_HEIGHT, DANGER_LITE, FG_PRIMARY, FG_SECONDARY, FG_TERTIARY, GREEN, INFO, WARN

from screens.tournament import moments
from screens.tournament.common import DataTable, Section, SectionTitle, clear_layout, hline, transparent
from screens.tournament.manual_result import ManualResultView
from screens.tournament.squad import TournamentSquadScreen

from .widgets import season_review, shelf_grid

TABS = ["Home", "Squad", "Players", "Competition", "Club", "Market", "Staff", "Stadium", "Sponsors",
        "Cabinet", "News", "Nation"]
(HOME, SQUAD, PLAYERS, COMP, CLUB, MARKET, STAFF, STADIUM, SPONSORS, CABINET, NEWS, NATION) = range(len(TABS))
CLUB_TABS = {PLAYERS, CLUB, MARKET, STAFF, STADIUM, SPONSORS}


def k(v) -> str:
    """Money: the career's neutral unit (thousands)."""
    if v is None:
        return "–"
    v = float(v)
    return f"{v / 1000:.2f}M" if abs(v) >= 1000 else f"{round(v)}k"


def pct(v) -> str:
    return "–" if v is None else f"{round(v * 100)}%"


class _Panel:
    """A titled block on a tab: title, optional note, a table, a button row."""

    def __init__(self, screen, layout, title, columns, stretch=1, widths=None, static=False, header=True):
        self.screen = screen
        self.title = SectionTitle(title)
        layout.addWidget(self.title)
        self.note = Note("", color=FG_TERTIARY)
        self.note.hide()
        layout.addWidget(self.note)
        self.table = DataTable(columns, stretch_col=stretch, widths=widths)
        if not header:
            self.table.horizontalHeader().hide()
        self._header = 34 if header else 0
        if static:
            self.table.set_static()
        else:
            screen.focus.register(self.table)
        layout.addWidget(self.table)
        self.buttons = QHBoxLayout()
        self.buttons.setSpacing(8)
        self.buttons.addStretch(1)
        layout.addLayout(self.buttons)

    def button(self, text, fn, variant="neutral"):
        b = compact_button(text, variant)
        b.clicked.connect(fn)
        self.buttons.addWidget(b)
        self.screen.focus.register(b)
        return b

    def set_note(self, text):
        self.note.setText(text or "")
        self.note.setVisible(bool(text))

    def set_rows(self, rows, keys=None, **kw):
        self.table.set_rows(rows, keys, **kw)
        self.table.setFixedHeight(min(560, self._header + DataTable.ROW_H * max(1, len(rows)) + 4))

    def key(self):
        return self.table.current_key()


class CareerDashboardScreen(Screen):
    def __init__(self, ds, on_back, on_play):
        super().__init__(on_back=on_back)
        self.ds = ds
        self.on_play = on_play          # fn(session, t, fixture): the game
        self.session = None
        self._message = ""
        self._pending = None            # (t, before, done, game): moments to play on show
        self._primary = None
        self._built_tabs = set()
        self._build()

    @property
    def career(self):
        return self.session.career if self.session else None

    # ── layout ───────────────────────────────────────────────────────────
    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.header_holder = QVBoxLayout()
        self.header_holder.setContentsMargins(0, 0, 0, 0)
        root.addLayout(self.header_holder)
        body = QWidget()
        body.setObjectName("careerBody")
        body.setStyleSheet(f"QWidget#careerBody {{ background: {BG_BASE}; }}")
        bv = QVBoxLayout(body)
        bv.setContentsMargins(40, 12, 40, 8)
        bv.setSpacing(8)
        self.tabs = TabStrip(TABS, font_size=12)
        self.tabs.changed.connect(self._tab_changed)
        self.focus.register(self.tabs)
        bv.addWidget(self.tabs)
        self.status = Note("", color=INFO)
        self.status.hide()
        bv.addWidget(self.status)
        self.stack = QStackedWidget()
        self.pages = [TabPage() for _ in TABS]
        for p in self.pages:
            p.layout_.setContentsMargins(0, 10, 10, 10)
            p.layout_.setSpacing(10)
            self.stack.addWidget(p)
        bv.addWidget(self.stack, stretch=1)
        root.addWidget(body, stretch=1)
        self.hints = HintBar()
        self.hints.set_hints([("Q/E", "tabs"), ("A", "select"), ("B", "back")])
        root.addWidget(self.hints)

        self._build_home(self.pages[HOME].layout_)
        self.squad = TournamentSquadScreen(on_back=lambda: self.tabs.setFocus(), embedded=True)
        self.pages[SQUAD].layout_.addWidget(self.squad, stretch=1)
        self._build_players(self.pages[PLAYERS].layout_)
        self._build_competition(self.pages[COMP].layout_)
        self._build_club(self.pages[CLUB].layout_)
        self._build_market(self.pages[MARKET].layout_)
        self._build_staff(self.pages[STAFF].layout_)
        self._build_stadium(self.pages[STADIUM].layout_)
        self._build_sponsors(self.pages[SPONSORS].layout_)
        self._build_cabinet(self.pages[CABINET].layout_)
        self._build_news(self.pages[NEWS].layout_)
        self._build_nation(self.pages[NATION].layout_)
        for p in self.pages:
            p.layout_.addStretch(1)

    def _build_home(self, v):
        self.hero = Card(stripe=ACCENT)
        hv = QVBoxLayout(self.hero)
        hv.setContentsMargins(26, 16, 26, 18)
        hv.setSpacing(8)
        self.hero_eyebrow = eyebrow_label("", color=ACCENT, size=13)
        hv.addWidget(self.hero_eyebrow)
        self.hero_title = display_label("", 30, QFont.Bold, track=1.0)
        self.hero_title.setWordWrap(True)
        hv.addWidget(self.hero_title)
        self.hero_info = Note("", color=FG_SECONDARY)
        hv.addWidget(self.hero_info)
        self.hero_day = Note("", color=FG_TERTIARY)
        hv.addWidget(self.hero_day)
        hv.addWidget(hline())
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addStretch(1)
        self.more_btn = compact_button("MORE  ▾", "neutral", height=BTN_HEIGHT)
        self.more_btn.clicked.connect(self._more_menu)
        self.sim_btn = compact_button("SIMULATE", "neutral", height=BTN_HEIGHT)
        self.sim_btn.clicked.connect(self._simulate)
        self.enter_btn = compact_button("ENTER RESULT", "neutral", height=BTN_HEIGHT)
        self.enter_btn.clicked.connect(self._enter_result)
        self.primary_btn = compact_button("PLAY MATCH", "primary", height=BTN_HEIGHT)
        self.primary_btn.setMinimumWidth(240)
        self.primary_btn.clicked.connect(lambda: self._primary and self._primary())
        for b in (self.more_btn, self.sim_btn, self.enter_btn, self.primary_btn):
            row.addWidget(b)
        for b in (self.primary_btn, self.enter_btn, self.sim_btn, self.more_btn):
            self.focus.register(b)
        hv.addLayout(row)
        v.addWidget(self.hero)
        cols = QHBoxLayout()
        cols.setSpacing(24)
        left = QVBoxLayout()
        self.glance = _Panel(self, left, "your club", ["", ""], stretch=1, widths={0: 200}, static=True, header=False)
        cols.addLayout(left, stretch=2)
        right = QVBoxLayout()
        self.headlines = _Panel(self, right, "news", ["Date", "Headline"], stretch=1, widths={0: 110}, static=True)
        cols.addLayout(right, stretch=3)
        v.addLayout(cols)

    def _build_players(self, v):
        self.players = _Panel(self, v, "squad", ["Pos", "Name", "Age", "Ovr", "Pot", "Form", "Mor", "Fat", "Status",
                                                 "Role", "Wage", "Until"], stretch=1, widths={0: 130})
        self.players.table.activated_row.connect(lambda _r: self._open_player(self.players.key()))
        self.players.button("PLAYER", lambda: self._open_player(self.players.key()), "primary")
        self.train_intensity = self.players.button("TRAINING: NORMAL", self._intensity)
        self.uniform_btn = self.players.button("BASELAYERS: TEAM COLOUR", self._uniform)

    def _build_competition(self, v):
        self.comp_pick = ChoiceField("Competition", allow_blank=False)
        self.comp_pick.edited.connect(lambda _v: self._refresh_competition())
        self.focus.register(self.comp_pick)
        v.addWidget(self.comp_pick)
        self.tables_holder = QVBoxLayout()
        self.tables_holder.setSpacing(8)
        v.addLayout(self.tables_holder)
        self.fixtures = _Panel(self, v, "fixtures", ["Date", "Round", "Home", "Score", "Away", "Venue"],
                               stretch=2, static=True)

    def _build_club(self, v):
        self.money = _Panel(self, v, "money", ["", ""], stretch=1, widths={0: 260}, static=True, header=False)
        self.board = _Panel(self, v, "board objectives", ["Objective", "Target"], stretch=0, static=True)
        self.season_money = _Panel(self, v, "this season", ["What", "Amount"], stretch=0, static=True)
        self.ledger = _Panel(self, v, "ledger", ["Date", "What", "Amount", "Cash"], stretch=1, static=True)
        self.league_money = _Panel(self, v, "the league", ["Club", "Cash", "Payroll", "Reputation", "Popularity"],
                                   stretch=0, static=True)

    def _build_market(self, v):
        row = QHBoxLayout()
        self.mk_pos = ChoiceField("Position", allow_blank=True, blank_label="all")
        self.mk_kind = ChoiceField("Show", options=["all", "free", "listed"], allow_blank=False)
        self.mk_kind.set_value("all")
        self.mk_text = TextField("Name", placeholder="any")
        for f in (self.mk_pos, self.mk_kind, self.mk_text):
            f.edited.connect(lambda _v: self._refresh_market())
            row.addWidget(f)
            self.focus.register(f)
        v.addLayout(row)
        self.market = _Panel(self, v, "players", ["Name", "Pos", "Age", "Ovr", "Pot", "Club", "Wage", "Until",
                                                  "Fee", "Asks"], stretch=5, widths={0: 170, 1: 130})
        self.market.table.activated_row.connect(lambda _r: self._open_player(self.market.key()))
        self.market.button("PLAYER", lambda: self._open_player(self.market.key()))
        self.market.button("SCOUT", lambda: self._act("scout", pid=self.market.key()) if self.market.key() else None)
        self.market.button("MAKE OFFER", lambda: self._bid(self.market.key()), "primary")
        self.offers = _Panel(self, v, "offers for your players", ["Player", "Club", "Fee", "Expires"], stretch=0)
        self.offers.button("REJECT", lambda: self._offer(False))
        self.offers.button("ACCEPT", lambda: self._offer(True), "primary")

    def _build_staff(self, v):
        self.staff = _Panel(self, v, "your staff", ["Role", "Name", "Skill", "Wage", "Until", "Effect"], stretch=5,
                            static=True)
        self.pool = _Panel(self, v, "available", ["Role", "Name", "Skill", "Age", "Wage"], stretch=1)
        self.pool.button("HIRE", self._hire, "primary")

    def _build_stadium(self, v):
        self.ground = _Panel(self, v, "your ground", ["", ""], stretch=1, widths={0: 260}, static=True, header=False)
        self.ground.button("TICKET PRICE", self._ticket_price)
        self.facilities = _Panel(self, v, "facilities", ["Facility", "Level", "Effect", "Cost"], stretch=2)
        self.facilities.button("BUILD", self._build_facility, "primary")
        self.homes = _Panel(self, v, "home matches · rent a bigger ground",
                            ["Date", "Opponent", "Weeks", "Venue", "Fee", "Expected"], stretch=1)
        self.homes.button("CANCEL RENTAL", self._cancel_rental)
        self.homes.button("MARKETING", lambda: self._act("marketing", fixture=self.homes.key())
                          if self.homes.key() else None)
        self.homes.button("RENT A GROUND", self._rent, "primary")
        self.crowds = _Panel(self, v, "crowds", ["Date", "Venue", "Attendance", "Fill", "Net"], stretch=1,
                             static=True)

    def _build_sponsors(self, v):
        self.sponsors = _Panel(self, v, "your sponsors", ["Slot", "Sponsor", "Per season", "Bonus", "Until",
                                                         "In game"], stretch=5, static=True)
        self.sp_offers = _Panel(self, v, "offers", ["Slot", "Sponsor", "Per season", "Bonus", "Years"], stretch=1)
        self.sp_offers.button("DECLINE", lambda: self._sponsor(False))
        self.sp_offers.button("ACCEPT", lambda: self._sponsor(True), "primary")

    def _build_cabinet(self, v):
        v.addWidget(SectionTitle("trophy cabinet"))
        self.shelf_note = Note("", color=FG_TERTIARY)
        v.addWidget(self.shelf_note)
        self.shelf_holder = QVBoxLayout()
        v.addLayout(self.shelf_holder)
        self.editions = _Panel(self, v, "season by season", ["Season", "Competition", "Team", "Result", "Final",
                                                            "Top scorer"], stretch=1, static=True)
        self.awards = _Panel(self, v, "awards", ["Season", "Competition", "Award", "Player", "Team", ""], stretch=3,
                             static=True)
        self.records = _Panel(self, v, "records", ["Team", "Record", ""], stretch=2, static=True)

    def _build_news(self, v):
        self.news = _Panel(self, v, "news", ["Date", "", "Headline"], stretch=2, widths={0: 110, 1: 90},
                           static=True)

    def _build_nation(self, v):
        self.nation = _Panel(self, v, "players you can call", ["", "Pos", "Name", "Age", "Ovr", "Club", "Caps"],
                             stretch=2)
        self.nation.table.activated_row.connect(lambda _r: self._toggle_call())
        self.nation.button("AUTO PICK", lambda: self._act("calls", auto=True))
        self.nation.button("CALL / DROP", self._toggle_call, "primary")
        self.nation_fx = _Panel(self, v, "matches", ["Date", "Competition", "Home", "Score", "Away"], stretch=2,
                                static=True)

    # ── entry ────────────────────────────────────────────────────────────
    def set_session(self, session, message=""):
        self.session = session
        self._message = message
        self._pending = None
        c = session.career
        hidden = set()
        if not c.user_club:
            hidden |= CLUB_TABS
        if not c.user_nation:
            hidden.add(NATION)
        self.tabs.set_hidden(hidden)
        self.tabs.set_index(HOME, notify=False)
        self.stack.setCurrentIndex(HOME)
        self._squad_team = None

    def set_message(self, text):
        self._message = text or ""

    def queue_moments(self, t, before, done, game=None):
        self._pending = (t, before, done, game)

    def on_show(self):
        super().on_show()
        if not self.session:
            return
        self.refresh()
        if self._pending:
            t, before, done, game = self._pending
            self._pending = None
            self._play_moments(t, before, done, game)
        elif self.primary_btn.isVisible():
            self.primary_btn.setFocus()

    def _tab_changed(self, i):
        self.stack.setCurrentIndex(i)
        self.refresh()

    def keyPressEvent(self, event):
        action = KEYMAP.get(event.key())
        if action == Action.BACK:
            self._leave()
            event.accept()
            return
        if action in (Action.TAB_PREV, Action.TAB_NEXT):
            self.tabs.step(1 if action == Action.TAB_NEXT else -1)
            event.accept()
            return
        if (action == Action.NAV_DOWN and self.tabs.index() == SQUAD and self.squad.session
                and not self.squad.has_focus_inside()):
            self.squad.enter()
            event.accept()
            return
        if action == Action.AUX and self.tabs.index() == HOME and self.more_btn.isVisible():
            self._more_menu()
            event.accept()
            return
        super().keyPressEvent(event)

    # ── refresh ──────────────────────────────────────────────────────────
    def refresh(self):
        c = self.career
        if c is None:
            return
        clear_layout(self.header_holder)
        me = c.clubs.get(c.user_club) or c.clubs.get(c.user_nation) or {}
        season = f"{int(c.season) - 1}-{c.season[-2:]}"
        self.header_holder.addWidget(page_header(
            c.data.get("name", "Career"), right=f"{me.get('name', '')}  ·  SEASON {season}  ·  {c.data['date']}",
            on_back=self._leave))
        self.status.setText(self._message)
        self.status.setVisible(bool(self._message))
        i = self.tabs.index()
        {HOME: self._refresh_home, SQUAD: self._refresh_squad, PLAYERS: self._refresh_players,
         COMP: self._refresh_competition, CLUB: self._refresh_club, MARKET: self._refresh_market,
         STAFF: self._refresh_staff, STADIUM: self._refresh_stadium, SPONSORS: self._refresh_sponsors,
         CABINET: self._refresh_cabinet, NEWS: self._refresh_news, NATION: self._refresh_nation}[i]()

    def _say(self, text):
        self._message = text or ""
        self.status.setText(self._message)
        self.status.setVisible(bool(self._message))

    def _act(self, name, **kw):
        r = self.session.act(name, **kw)
        self._say(r.get("text") or ("" if r.get("ok", True) else "Not possible."))
        self.refresh()
        return r

    # ── home ─────────────────────────────────────────────────────────────
    def _refresh_home(self):
        c = self.career
        h = self.session.view("home")
        due_t, due_f = self.session.due()
        nxt = h.get("next")
        self.sim_btn.setVisible(due_f is not None)
        self.enter_btn.setVisible(due_f is not None)
        if h.get("sacked"):
            self.hero_eyebrow.setText("SACKED")
            self.hero_title.setText("The board has let you go.")
            self.hero_info.setText("Your career at the club is over.")
            self.hero_day.setText("")
            self._set_primary("", None)
        elif h.get("season_over"):
            self.hero_eyebrow.setText(f"SEASON {int(c.season) - 1}-{c.season[-2:]} OVER")
            champs = [f"{tt['name']}: {tt['champion']}" for tt in h["tournaments"] if tt.get("champion")]
            self.hero_title.setText("The season is over.")
            self.hero_info.setText("  ·  ".join(champs))
            self.hero_day.setText("NEXT SEASON: contracts end, players age and progress, youth joins, "
                                  "the board reviews your season.")
            self._set_primary("NEXT SEASON", self._next_season)
        elif nxt:
            self.hero_eyebrow.setText(f"{nxt['competition']}  ·  {nxt.get('round') or ''}".upper())
            self.hero_title.setText(f"{nxt['home_name']}  v  {nxt['away_name']}")
            bits = [nxt.get("date"), nxt.get("venue") or nxt.get("stadium"), nxt.get("forecast")]
            self.hero_info.setText("  ·  ".join(b for b in bits if b))
            day = []
            if nxt.get("attendance") is not None:
                day.append(f"Crowd {nxt['attendance']:,} / {nxt['capacity']:,} ({nxt.get('crowd')})")
            if nxt.get("condition"):
                day.append(f"Pitch {nxt['condition']}" + (f" (health {round(nxt['pitch_health'])})"
                                                          if nxt.get("pitch_health") is not None else ""))
            if nxt.get("win_probability") is not None:
                day.append(f"Win chance {pct(nxt['win_probability'])}")
            if nxt.get("rental"):
                day.append("Rented ground")
            t_n, f_n = self.session.next_match()
            team = next((x for x in (f_n.home, f_n.away) if x in c.human_ids()), None) if f_n is not None else None
            if team:
                from app.career import looks
                worn = looks.for_match(c, t_n, f_n, team)["players"].values()
                counts = {}
                for items in worn:
                    for x in items:
                        key = ("baselayers" if "baselayer" in x else "gloves" if x == "gloves"
                               else "straps" if "strap" in x else "scrum caps" if x == "scrum cap" else None)
                        if key:
                            counts[key] = counts.get(key, 0) + 1
                if counts:
                    day.append("Kit: " + ", ".join(f"{n} {k}" for k, n in counts.items()))
            if f_n is not None:
                from app.career.dressing import on_show
                shown = on_show(c, f_n)
                if shown:
                    day.append("On show: " + "; ".join(f"{k} {v}" for k, v in shown.items()))
            self.hero_day.setText("  ·  ".join(day))
            if due_f is not None:
                self._set_primary("PLAY MATCH", self._play)
            else:
                self._set_primary("CONTINUE", self._advance)
        else:
            self.hero_eyebrow.setText(f"{(h.get('window') or '').upper()} WINDOW" if h.get("window") else "")
            self.hero_title.setText("No match for you yet.")
            self.hero_info.setText("")
            self.hero_day.setText("")
            self._set_primary("CONTINUE", self._advance)
        ending = (sum(1 for pid in c.clubs[c.user_club]["squad"]
                      if int((c.cc(pid).get("contract") or {}).get("until") or 9999) <= int(c.season))
                  if c.user_club else 0)
        conf = h.get("confidence")
        rows = [["Cash", k(h.get("cash"))] if h.get("cash") is not None else None,
                ["Board confidence", f"{round(conf)} / 100"] if conf is not None else None,
                ["Popularity", f"{round(h['popularity'])}"] if h.get("popularity") is not None else None,
                ["Transfer window", (h.get("window") or "closed").upper()],
                ["Offers for your players", str(h.get("offers", 0))] if c.user_club else None,
                ["Contracts ending this season", (str(ending), WARN if ending else FG_PRIMARY)] if c.user_club else None,
                ["National team", h.get("nation")] if h.get("nation") else None]
        for tt in h["tournaments"]:
            rows.append([tt["name"], f"won by {tt['champion']}" if tt.get("champion") else
                         ("finished" if tt["finished"] else "under way")])
        self.glance.set_rows([r for r in rows if r])
        self.headlines.set_rows([[n["date"], n["text"]] for n in h["inbox"][:10]])

    def _set_primary(self, text, action):
        self._primary = action
        self.primary_btn.setText(text)
        self.primary_btn.setVisible(bool(text))

    def _advance(self):
        before_date = self.career.data["date"]
        r = self.session.advance()
        weeks = 0
        try:
            from datetime import date
            weeks = (date.fromisoformat(self.career.data["date"]) - date.fromisoformat(before_date)).days // 7
        except ValueError:
            pass
        self._say({"human": f"{weeks} week(s) later: your match is due." if weeks else "Your match is due.",
                   "season_end": "The season is over.", "stuck": "Nothing left to play.",
                   "week": "A week went by."}.get(r.get("stop"), ""))
        self.refresh()
        if self.primary_btn.isVisible():
            self.primary_btn.setFocus()

    def _play(self):
        t, f = self.session.due()
        if f is not None:
            self._message = ""
            self.on_play(self.session, t, f)

    def _played_since(self, t, before_ids):
        return [f for f in t.fixtures if f.played and f.id not in before_ids]

    def _run_match(self, t, action):
        before = moments.snapshot(t)
        before_ids = {f.id for f in t.fixtures if f.played}
        action()
        self._message = ""
        self._play_moments(t, before, self._played_since(t, before_ids))

    def _play_moments(self, t, before, done, game=None):
        found = moments.moments_after(self.ds, t, before, done, game)
        self.refresh()
        if not found:
            return

        def finished():
            self.tabs.set_index(HOME)
            self.refresh()
            if self.primary_btn.isVisible():
                self.primary_btn.setFocus()
        moments.play_moments(self, found, finished)

    def _simulate(self):
        t, f = self.session.due()
        if f is None:
            return

        def go(role):
            if role == "ok":
                self._run_match(t, lambda: self.session.simulate(t, f))
        ConfirmDialog(self, "Simulate your match?", f"{report.fixture_caption(t, f)}: the result is decided "
                      "without you. MORE > Undo last match puts it back.",
                      [("CANCEL", "neutral", "cancel"), ("SIMULATE", "primary", "ok")], go)

    def _enter_result(self):
        t, f = self.session.due()
        if f is None:
            return
        self.session.prepare(t, f)
        view = ManualResultView(t, f)
        view.auto_generate()

        def go(role):
            if role == "ok":
                self._run_match(t, lambda: self.session.enter_result(t, f, view.result()))
        ConfirmDialog(self, "Enter the result", f"{report.fixture_caption(t, f)}: AUTO-GENERATE draws a result; "
                      "change any event, or type the whole match in. The score follows the events.",
                      [("CANCEL", "neutral", "cancel"), ("RECORD", "primary", "ok")], go, content=view, width=820)

    def _next_season(self):
        c = self.career
        club = (c.clubs.get(c.user_club) or c.clubs.get(c.user_nation) or {}).get("name", "")
        r = self.session.next_season()
        if not r.get("ok"):
            self._say(r.get("text", ""))
            return
        s = r.get("summary") or {}
        self.tabs.set_index(HOME)
        self._say(f"Season {int(c.season) - 1}-{c.season[-2:]} starts: pre-season, the transfer window is open.")
        self.refresh()
        season_review(self, s, club, lambda: self.primary_btn.setFocus())

    def _more_menu(self):
        items = [("week", "Advance one week"), ("season", "Simulate the rest of the season")]
        if self.session.can_undo_match():
            items.append(("undo", "Undo your last match"))

        def pick(key):
            if key == "week":
                r = self.session.advance_week()
                self._say("A week went by." if r.get("stop") == "week" else "Your match is due.")
                self.refresh()
            elif key == "season":
                ConfirmDialog(self, "Simulate the rest of the season?",
                              "Every match, yours included, is simulated to the end of the season.",
                              [("CANCEL", "neutral", "cancel"), ("SIMULATE", "primary", "ok")],
                              lambda role: role == "ok" and (self.session.simulate_season(), self.refresh()))
            elif key == "undo":
                ConfirmDialog(self, "Undo your last match?", "The career goes back to just before it.",
                              [("CANCEL", "neutral", "cancel"), ("UNDO", "danger", "ok")],
                              lambda role: role == "ok" and (self.session.undo_match(), self._say("Undone."),
                                                             self.refresh()))
        popup = PopupList(self, width=460, height=260, own_keys=True)
        popup.set_title("more")
        for key, label in items:
            popup.add_row(label, key)
        popup.size_to(len(items))
        # after the popup has closed: a dialog opened from inside the pick
        # would lose its focus to the popup's own teardown
        popup.picked.connect(lambda key: QTimer.singleShot(0, lambda: pick(key)))
        popup.closed.connect(self.more_btn.setFocus)
        popup.open_at(self.more_btn, self)
        popup.set_highlight(0)
        self._more_popup = popup

    def _choose(self, title, items, on_pick, current=None):
        """A choice among [(key, label)] in a dialog."""
        field = ChoiceField(title, options=[key for key, _ in items], allow_blank=False)
        labels = dict(items)
        field.display = lambda key: labels.get(key, str(key))
        field.set_value(current if current in labels else items[0][0])
        FormDialog(self, title, "", {"choice": field}, [("CANCEL", "neutral", "cancel"), ("OK", "primary", "ok")],
                   lambda role: role == "ok" and on_pick(field.value()))

    # ── squad (lineups) ──────────────────────────────────────────────────
    def _refresh_squad(self):
        c = self.career
        team = c.user_club or c.user_nation
        t, f = self.session.next_match()
        if t is None or team not in t.teams:
            from app.career.api import _team_tournament
            t = _team_tournament(c, team)
        elif f is not None:
            team = next((x for x in (f.home, f.away) if x in c.human_ids()), team)
        session = self.session.team_session(t)
        self.squad.set_team(session, team)

    # ── players ──────────────────────────────────────────────────────────
    def _refresh_players(self):
        s = self.session.view("squad")
        rows, keys = [], []
        for r in s["players"]:
            status = r["unavailable"] or ("listed" if r["listed"] else "") or ("wants out" if r["asked_out"] else "")
            con = r.get("contract") or {}
            rows.append([r["position"].replace("_", " "), r["name"], r["age"], r["ovr"], r.get("potential") or "", r["form"],
                         r["morale"], r["fatigue"], (status, WARN) if status else "", r.get("role") or "",
                         k(con.get("wage")), con.get("until") or ""])
            keys.append(r["pid"])
        self.players.set_rows(rows, keys)
        fc = (s.get("looks") or {}).get("forecast")
        self.players.set_note(f"{len(rows)} players. Training {s['intensity']}."
                              + (f" Next match: {fc}." if fc else ""))
        self.train_intensity.setText(f"TRAINING: {s['intensity'].upper()}")
        team = self.career.data["setup"].get("uniform", "team") == "team"
        self.uniform_btn.setText("BASELAYERS: TEAM COLOUR" if team else "BASELAYERS: OWN CHOICE")

    def _intensity(self):
        items = [("light", "Light: fresher, slower progress"), ("normal", "Normal"),
                 ("hard", "Hard: faster progress, more fatigue")]
        self._choose("Training intensity", items, lambda v: self._act("intensity", value=v),
                     self.career.data["setup"].get("intensity", "normal"))

    def _uniform(self):
        items = [("team", "Team colour: everyone who wears one wears the club's"),
                 ("free", "Own choice: each player picks his colour")]
        self._choose("Baselayers", items, lambda v: self._act("uniform", value=v),
                     self.career.data["setup"].get("uniform", "team"))

    def _open_player(self, pid):
        if not pid:
            return
        from app.career import api
        p = api.player(self.career, pid)
        mine = p.get("mine")
        con = p.get("contract") or {}
        lines = [f"{p['position']} ({', '.join(p.get('positions') or [])})  ·  age {p['age']}  ·  "
                 f"{p.get('nationality') or ''}  ·  {p.get('club') or 'free agent'}",
                 f"Overall {p['ovr']}" + (f" (scouted {p['ovr_range'][0]}-{p['ovr_range'][1]})"
                                         if p.get("ovr_range") else "")
                 + (f"  ·  potential {p['potential']}" if p.get("potential") else ""),
                 f"Form {p['form']}  ·  morale {p['morale']}  ·  fatigue {p['fatigue']}"
                 + (f"  ·  {p['unavailable']}" if p.get("unavailable") else ""),
                 f"Contract {k(con.get('wage'))} a season until {con.get('until', '–')}  ·  "
                 f"value {k(p.get('wage_value'))}  ·  release fee {k(p.get('release_fee'))}"]
        line = p.get("season_line") or {}
        if line:
            lines.append("This season: " + ", ".join(f"{key} {v}" for key, v in line.items() if v))
        if p.get("fam"):
            lines.append("Positions learnt: " + ", ".join(f"{q} {v}" for q, v in p["fam"].items()))
        sq = self.session.view("squad") if mine else {}
        wear = [x for x in ((sq.get("looks") or {}).get("players") or {}).get(pid, []) if x != "captain"]
        if wear:
            lines.append("Next match he wears: " + ", ".join(wear))
        if p.get("focus") or p.get("retrain"):
            lines.append(f"Training focus: {p.get('focus') or 'none'}  ·  learning: {p.get('retrain') or 'none'}")
        if mine:
            buttons = [("CLOSE", "neutral", "close"), ("RELEASE", "danger", "release"),
                       ("UNLIST" if p.get("listed") else "LIST", "neutral", "list"), ("FOCUS", "neutral", "focus"),
                       ("RETRAIN", "neutral", "retrain"), ("RENEW", "primary", "renew")]
        else:
            buttons = [("CLOSE", "neutral", "close"), ("SCOUT", "neutral", "scout"), ("MAKE OFFER", "primary", "bid")]

        def go(role):
            if role == "renew":
                self._renew(pid, p)
            elif role == "release":
                ConfirmDialog(self, f"Release {p['name']}?", f"His contract is paid off ({k(p.get('release_fee'))}).",
                              [("CANCEL", "neutral", "cancel"), ("RELEASE", "danger", "ok")],
                              lambda r: r == "ok" and self._act("release", pid=pid))
            elif role == "list":
                self._act("list", pid=pid, on=not p.get("listed"))
            elif role == "focus":
                groups = [("", "none")] + [(g, g.replace("_", " ")) for g in self.session.view("squad")["focus_groups"]]
                self._choose("Training focus", groups, lambda g: self._act("focus", pid=pid, group=g or None),
                             p.get("focus") or "")
            elif role == "retrain":
                opts = [("", "none")] + [(q, q) for q in p.get("learnable") or []]
                self._choose("Learn a position", opts, lambda q: self._act("retrain", pid=pid, position=q or None),
                             p.get("retrain") or "")
            elif role == "scout":
                self._act("scout", pid=pid)
            elif role == "bid":
                self._bid(pid)
        ConfirmDialog(self, p["name"], "\n".join(lines), buttons, go, cancel_role="close", width=760)

    def _numbers(self, title, text, specs, on_ok, ok="OK"):
        """FormDialog of NumberFields: specs = [(key, label, lo, hi, default)]."""
        fields = {}
        for key, label, lo, hi, default in specs:
            f = NumberField(label, lo=lo, hi=hi, allow_blank=False)
            f.set_value(str(int(default)))
            fields[key] = f

        def go(role):
            if role == "ok":
                on_ok({key: int(f.value() or 0) for key, f in fields.items()})
        FormDialog(self, title, text, fields, [("CANCEL", "neutral", "cancel"), (ok, "primary", "ok")], go)

    def _renew(self, pid, p):
        ask = P.asking_wage(self.career, self.career.players[pid], self.career.user_club)
        self._numbers(f"Renew {p['name']}", f"He asks about {k(ask)} a season.",
                      [("wage", "Wage (k a season)", 1, 5000, ask), ("years", "Years", 1, 5, 2)],
                      lambda v: self._act("renew", pid=pid, wage=v["wage"], years=v["years"],
                                          role=p.get("role") or "first"), ok="OFFER")

    def _bid(self, pid):
        if not pid:
            return
        c = self.career
        pl = c.players[pid]
        cc = c.cc(pid)
        fee = 0 if not pl.team_id else P.release_fee(c, pl)
        ask = P.asking_wage(c, pl, c.user_club)
        self._numbers(f"Offer for {pl.name}", "A transfer fee to his club (0 for a free agent), then his wage.",
                      [("fee", "Fee (k)", 0, 20000, fee), ("wage", "Wage (k a season)", 1, 5000, ask),
                       ("years", "Years", 1, 5, 2)],
                      lambda v: self._act("bid", pid=pid, fee=v["fee"], wage=v["wage"], years=v["years"],
                                          role=cc.get("role") or "first"), ok="OFFER")

    # ── competition ──────────────────────────────────────────────────────
    def _refresh_competition(self):
        view = self.session.view("competition")
        tours = view["tournaments"]
        names = {t["id"]: t["name"] for t in tours}
        self.comp_pick.display = lambda tid: names.get(tid, tid)
        self.comp_pick.set_options(list(names))
        if self.comp_pick.value() not in names and names:
            self.comp_pick.set_value(next(iter(names)))
        cur = next((t for t in tours if t["id"] == self.comp_pick.value()), None)
        clear_layout(self.tables_holder)
        if cur is None:
            return
        for tab in cur["tables"]:
            box = transparent(QWidget(), "careerTable")
            bv = QVBoxLayout(box)
            bv.setContentsMargins(0, 0, 0, 0)
            panel = _Panel(self, bv, tab["name"] or "table", ["#", "Team", "P", "W", "D", "L", "PF", "PA", "BP",
                                                              "Pts"], stretch=1, static=True)
            panel.set_rows([[i + 1, r["name"], r["p"], r["w"], r["d"], r["l"], r["pf"], r["pa"], r["bp"],
                             {"text": r["pts"], "bold": True}] for i, r in enumerate(tab["rows"])],
                           tint={i: GREEN for i, r in enumerate(tab["rows"]) if r["mine"]})
            self.tables_holder.addWidget(box)
        rows, last = [], None
        for f in cur["fixtures"]:
            if f["round"] != last:
                rows.append(Section(f["round"] or ""))
                last = f["round"]
            rows.append([f["date"], "", f["home_name"], f["score"] or "–", f["away_name"], f["stadium"]])
        self.fixtures.set_rows(rows, bold={i for i, r in enumerate(rows) if not isinstance(r, Section)
                                           and any(n in (r[2], r[4]) for n in self._my_names())})
        if cur.get("champion"):
            self.fixtures.set_note(f"Champion: {cur['champion']}")
        else:
            self.fixtures.set_note("")

    def _my_names(self):
        c = self.career
        return {c.clubs[x]["name"] for x in c.human_ids() if x in c.clubs}

    # ── club ─────────────────────────────────────────────────────────────
    def _refresh_club(self):
        fin = self.session.view("finance")
        b = fin.get("board") or {}
        self.money.set_rows([["Cash", k(fin["cash"])], ["Payroll (a season)", k(fin["payroll"])],
                             ["Salary cap", k(fin["cap"])], ["Room under the cap", k(fin["cap_room"])],
                             ["Staff wages", k(fin["staff_cost"])], ["Running costs a week", k(fin["weekly_cost"])],
                             ["Board confidence", f"{round(b.get('confidence', 0))} / 100"],
                             ["Transfer budget", f"{k((b.get('spent') or {}).get('transfers'))} of "
                                                 f"{k((b.get('budget') or {}).get('transfers'))}"],
                             ["Infrastructure budget", f"{k((b.get('spent') or {}).get('infrastructure'))} of "
                                                       f"{k((b.get('budget') or {}).get('infrastructure'))}"]])
        self.board.set_rows([[o["text"], o["target"]] for o in b.get("objectives") or []])
        season = sorted(fin["season"].items(), key=lambda kv: kv[1])
        self.season_money.set_rows([[what, (k(v), GREEN if v >= 0 else DANGER_LITE)] for what, v in season])
        self.ledger.set_rows([[e["date"], e["what"], (k(e["amount"]), GREEN if e["amount"] >= 0 else DANGER_LITE),
                               k(e["cash"])] for e in fin["ledger"][:60]])
        self.league_money.set_rows([[c["name"], k(c["cash"]), k(c["payroll"]), round(c["reputation"]),
                                     c["popularity"]] for c in sorted(fin["league"], key=lambda c: -c["cash"])])

    # ── market ───────────────────────────────────────────────────────────
    def _refresh_market(self):
        positions = P.all_positions()
        self.mk_pos.set_options(positions)
        m = self.session.view("market", position=self.mk_pos.value() or "", kind=self.mk_kind.value() or "all",
                              text=self.mk_text.value() or "")
        rows, keys = [], []
        for r in m["rows"]:
            lo, hi = r["ovr"]
            rows.append([r["name"], r["position"].replace("_", " "), r["age"], f"{lo}" if lo == hi else f"{lo}-{hi}", r["potential"],
                         r["club"], k(r["wage"]), r["until"] or "", k(r["fee"]) if r.get("club_id") else "free",
                         k(r.get("asking"))])
            keys.append(r["pid"])
        self.market.set_rows(rows, keys)
        window = (m.get("window") or "").upper()
        self.market.set_note(f"Transfer window {window or 'CLOSED'} (free agents any time)  ·  "
                             f"cash {k(m['cash'])}  ·  room under the cap {k(m['cap_room'])}")
        offers = m.get("offers") or []
        self.offers.set_rows([[o.get("player") or o.get("pid"), o.get("club_name") or o.get("club"), k(o.get("fee")),
                               o.get("expires", "")] for o in offers], [o.get("id") for o in offers])

    def _offer(self, accept):
        oid = self.offers.key()
        if oid:
            self._act("offer", offer=oid, accept=accept)

    # ── staff ────────────────────────────────────────────────────────────
    def _refresh_staff(self):
        s = self.session.view("staff")
        self.staff.set_rows([[x["role_name"], x["name"], x["skill"], k(x["wage"]), x.get("until", ""), x["effect"]]
                             for x in s["staff"]])
        self.pool.set_rows([[x["role_name"], x["name"], x["skill"], x.get("age", ""), k(x["wage"])]
                            for x in s["pool"]], [x["id"] for x in s["pool"]])

    def _hire(self):
        sid = self.pool.key()
        if sid:
            ConfirmDialog(self, "Hire?", "The one in the role now is paid half a season to leave.",
                          [("CANCEL", "neutral", "cancel"), ("HIRE", "primary", "ok")],
                          lambda r: r == "ok" and self._act("hire", staff_id=sid))

    # ── stadium ──────────────────────────────────────────────────────────
    def _refresh_stadium(self):
        s = self.session.view("stadium")
        self._stadium = s
        pitch = s.get("pitch") or {}
        self.ground.set_rows([["Stadium", s["stadium"]], ["Capacity", f"{s['capacity']:,}"],
                              ["Ticket price", f"{s['ticket_price']} (usual {s['reference_price']})"],
                              ["Popularity", s["popularity"]], ["Pitch", f"{s['surface']}, health "
                                                                         f"{round(pitch.get('health', 0))}"],
                              ["Budget (infrastructure)", f"{k((s.get('spent') or {}).get('infrastructure'))} of "
                                                          f"{k((s.get('budget') or {}).get('infrastructure'))}"]])
        self.facilities.set_rows([[f["label"], f"{f['level']} / {f['max']}" + (" (building)" if f["building"] else ""),
                                   f["effect"], k(f["cost"]) if f["cost"] is not None else "–"]
                                  for f in s["facilities"]], [f["key"] for f in s["facilities"]])
        rows, keys = [], []
        for f in s["home_fixtures"]:
            b = f.get("rental") or {}
            fc = b.get("forecast") or {}
            rows.append([f["date"], f["away_name"], f["weeks"], b.get("stadium") or ("–" if f["bookable"] else
                                                                                   "too late to rent"),
                         k(b.get("fee")) if b else "", f"{fc.get('expected', 0):,}" if fc else ""])
            keys.append(f["id"])
        self.homes.set_rows(rows, keys)
        self.homes.set_note(f"Book at least {s['booking_weeks']} weeks ahead. A rented ground costs a fee, "
                            "costs per spectator and a deposit: a half-empty one loses money.")
        self.crowds.set_rows([[c.get("date", "")[:10] if c.get("date") else "", c.get("stadium", ""),
                               f"{c['attendance']:,}", pct(c.get("fill")), k(c.get("net"))]
                              for c in reversed(s["played"])])

    def _ticket_price(self):
        s = self._stadium
        self._numbers("Ticket price", f"The usual price here is {s['reference_price']}.",
                      [("price", "Price", 1, 500, s["ticket_price"])], lambda v: self._act("price", price=v["price"]))

    def _build_facility(self):
        key = self.facilities.key()
        if not key:
            return
        f = next(x for x in self._stadium["facilities"] if x["key"] == key)
        if f["cost"] is None:
            return
        ConfirmDialog(self, f"Build {f['label']}?", f"Cost {k(f['cost'])}: {f['effect']}.",
                      [("CANCEL", "neutral", "cancel"), ("BUILD", "primary", "ok")],
                      lambda r: r == "ok" and self._act("build", key=key))

    def _rent(self):
        fid = self.homes.key()
        if not fid:
            return
        venues = self._stadium["venues"]
        if not venues:
            self._say("No bigger ground to rent.")
            return
        field = ChoiceField("Ground", options=[v["id"] for v in venues], allow_blank=False)
        names = {v["id"]: f"{v['name']} ({v['capacity']:,}, {v['country']})" for v in venues}
        field.display = lambda sid: names.get(sid, sid)
        field.set_value(venues[0]["id"])
        price = NumberField("Ticket price", lo=1, hi=500, allow_blank=False)
        price.set_value(str(int(self._stadium["ticket_price"])))

        def forecast(role):
            if role != "ok":
                return
            r = self.session.act("rental_forecast", fixture=fid, stadium=field.value(), price=int(price.value() or 1))
            fc = r["forecast"]
            text = (f"{fc['stadium']}: expected {fc['expected']:,} ({fc['low']:,}-{fc['high']:,}) of "
                    f"{fc['capacity']:,}. Fee {k(fc['fee'])}, deposit {k(fc['deposit'])} now. Break-even "
                    f"{fc.get('break_even', 0):,} spectators. Expected profit {k(fc['profit_expected'])} "
                    f"(at home: {k(fc['home_net_expected'])}), chance of a loss {pct(fc.get('loss_chance'))}.")
            ConfirmDialog(self, "Rent this ground?", text, [("CANCEL", "neutral", "cancel"), ("BOOK", "primary", "ok")],
                          lambda r2: r2 == "ok" and self._act("rent", fixture=fid, stadium=field.value(),
                                                              price=int(price.value() or 1)), width=720)
        FormDialog(self, "Rent a bigger ground", "", {"venue": field, "price": price},
                   [("CANCEL", "neutral", "cancel"), ("FORECAST", "primary", "ok")], forecast)

    def _cancel_rental(self):
        fid = self.homes.key()
        if fid and fid in self.career.data["rentals"]:
            ConfirmDialog(self, "Cancel the rental?", "The deposit is lost.",
                          [("KEEP IT", "neutral", "cancel"), ("CANCEL RENTAL", "danger", "ok")],
                          lambda r: r == "ok" and self._act("rent_cancel", fixture=fid))

    # ── sponsors ─────────────────────────────────────────────────────────
    def _refresh_sponsors(self):
        s = self.session.view("sponsors")
        bonus = lambda o: f"{k(o['bonus']['amount'])} {o['bonus']['label']}"
        self.sponsors.set_rows([[o["slot"].replace("_", " "), o["name"], k(o["fixed"]), bonus(o), o.get("until", ""),
                                 s["slots"].get(o["slot"], "")] for o in s["current"]])
        self.sp_offers.set_rows([[o["slot"].replace("_", " "), o["name"], k(o["fixed"]), bonus(o), o["years"]]
                                 for o in s["offers"]], [o["id"] for o in s["offers"]])
        self.sp_offers.set_note(f"Prestige {s['prestige']}: winning and full stands bring better offers.")

    def _sponsor(self, accept):
        oid = self.sp_offers.key()
        if oid:
            self._act("sponsor", offer=oid, accept=accept)

    # ── cabinet ──────────────────────────────────────────────────────────
    def _refresh_cabinet(self):
        cab = self.session.view("cabinet")
        clear_layout(self.shelf_holder)
        if cab["shelves"]:
            self.shelf_holder.addWidget(shelf_grid(self.ds, cab["shelves"]))
            titles = sum(g["wins"] for g in cab["shelves"])
            self.shelf_note.setText(f"{titles} title{'s' if titles != 1 else ''} in "
                                    f"{len(cab['shelves'])} competition{'s' if len(cab['shelves']) != 1 else ''}.")
        else:
            self.shelf_note.setText("Nothing yet: every competition you play goes on the shelf once it is over.")
        eds = sorted((e for g in cab["shelves"] for e in g["editions"]), key=lambda e: e["season"], reverse=True)
        res = {"winner": ("CHAMPIONS", GREEN), "runner_up": ("runner-up", FG_PRIMARY)}
        self.editions.set_rows([[e["season"], e["competition"], e["team_name"],
                                 res.get(e["result"], (e["result"].replace("_", " ")
                                                       + (f" ({e['place']})" if e["result"] == "pool" else ""),
                                                       FG_SECONDARY)),
                                 f"{e['final']['score']} v {e['final']['opponent']}" if e.get("final") else "",
                                 f"{e['top_scorer'][0]} {e['top_scorer'][1]}" if e.get("top_scorer") else ""]
                                for e in eds])
        self.awards.set_rows([[a["season"], a["name"], a["award"], a.get("player") or
                               f"{a.get('yours', 0)} of yours", a.get("team", ""), a.get("value", "")]
                              for a in reversed(cab["awards"]) if a.get("player") or a.get("yours")])
        rec_rows = []
        for team, rec in cab["records"].items():
            if rec.get("attendance"):
                rec_rows.append([team, "Best crowd", f"{rec['attendance']['value']:,} ({rec['attendance'].get('stadium')})"])
            if rec.get("biggest_win"):
                w = rec["biggest_win"]
                rec_rows.append([team, "Biggest win", f"{w['score']} v {w.get('opponent')} ({w.get('date')})"])
            if rec.get("best_streak"):
                rec_rows.append([team, "Longest winning run", rec["best_streak"]])
        self.records.set_rows(rec_rows)

    # ── news ─────────────────────────────────────────────────────────────
    def _refresh_news(self):
        inbox = self.session.view("inbox")["inbox"]
        self.news.set_rows([[n["date"], n.get("kind", ""), n["text"]] for n in inbox[:200]])

    # ── nation ───────────────────────────────────────────────────────────
    def _refresh_nation(self):
        v = self.session.view("international")
        if not v.get("nation"):
            return
        self._nation = v
        self.nation.set_rows([["✔" if r["called"] else "", r["position"], r["name"], r["age"], r["ovr"], r["club"],
                               r.get("caps", 0)] for r in v["pool"]], [r["pid"] for r in v["pool"]],
                             bold={i for i, r in enumerate(v["pool"]) if r["called"]})
        self.nation.set_note(f"{v['nation']}: {len(v['calls'])} called.")
        self.nation_fx.set_rows([[f["date"], self._tournament_name(f["tournament"]), f["home_name"], f["score"] or "–",
                                  f["away_name"]] for f in v["fixtures"]])

    def _tournament_name(self, tid):
        t = self.career.tournament(tid)
        return t.name if t else ""

    def _toggle_call(self):
        pid = self.nation.key()
        if not pid:
            return
        calls = list(self._nation["calls"])
        calls = [x for x in calls if x != pid] if pid in calls else calls + [pid]
        self._act("calls", players=calls)

    # ── leaving ──────────────────────────────────────────────────────────
    def _leave(self):
        self.session.save()
        if self.on_back_cb:
            self.on_back_cb()
