"""
screens/career/dashboard.py — The running career, built
as the tournament dashboard is.

The header (your crest and name, the season, the date) over the tabs:

  Home       the next match, its goal and ONE primary action (PLAY MATCH /
             CONTINUE / NEXT SEASON), SIMULATE, MORE (a week, the rest of the
             season, undo; expert: enter a result); four tiles; to do; table;
             headlines
  Squad      the team sheet (the tournament squad screen)
  Transfers  targets, find, your squad, offers
  Club       overview (money, board, sponsor, academy), staff, stadium
  Season     table, fixtures, bracket, trophies, news, your career
  Nation     the national squad you pick (national coach only)

Tabs carry a count of what waits there (the to-do list). Every action
goes through the CareerSession, which saves at each step.
Pad: LB/RB switch tabs, A select, X change view, Y more, B back (to the main
menu, asked first). In the Rugby 08 menu style the tabs are a menu
(ui/stock_screens.career).
"""
from datetime import date

from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import QHBoxLayout, QStackedWidget, QVBoxLayout, QWidget

from app.career import jobs
from app.input import KEYMAP, Action
from app.screen_base import Screen
from app.season import season_label
from app.tournament import report
from shared.user_prefs import user_prefs
from ui import motion, stock_screens
from ui.broadcast import Card, HintBar, page_header
from ui.dropdown import PopupList
from ui.editor_kit import ConfirmDialog, Note, TabPage, TabStrip
from ui.theme import BG_PAGE, EXPERT, FG_PRIMARY, FG_SECONDARY, INFO, STOCK

from screens.tournament import moments
from screens.tournament.common import clear_layout, team_crest, transparent
from screens.tournament.manual_result import ManualResultView
from screens.tournament.squad import TournamentSquadScreen

from .cards import fee_field, money, player_sheet
from .tabs.club import ClubTab
from .tabs.home import HomeTab
from .tabs.nation import NationTab
from .tabs.season import SeasonTab
from .tabs.transfers import TransfersTab
from .widgets import season_review

TABS = ["Home", "Squad", "Transfers", "Club", "Season", "Nation"]
HOME, SQUAD, TRANSFERS, CLUB, SEASON, NATION = range(len(TABS))
NARROW = 1120
TAB_KEYS = {"home": HOME, "squad": SQUAD, "transfers": TRANSFERS, "club": CLUB, "season": SEASON, "nation": NATION}


class CareerDashboardScreen(Screen):
    def __init__(self, ds, on_back, on_play):
        super().__init__(on_back=on_back)
        self.ds = ds
        self.on_play = on_play          # fn(session, t, fixture): the game
        self.session = None
        self._message = ""
        self._pending = None            # (t, before, done, game): moments to play on show
        self._playing = False           # moments on screen
        self._header_for = None
        self.waiting = {}               # {tab: how many things want a decision there}
        self.primary_action = None
        self._build()

    @property
    def career(self):
        return self.session.career if self.session else None

    def season_label(self):
        return season_label(self.career.season)

    def title(self):
        from app.career.views import name
        c = self.career
        return name(c, c.user_club or c.user_nation)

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
        body.setStyleSheet(f"QWidget#careerBody {{ background: {BG_PAGE}; }}")
        bv = QVBoxLayout(body)
        bv.setContentsMargins(60, 10, 60, 6)
        bv.setSpacing(8)
        self.tabs = TabStrip(TABS)
        self.tabs.changed.connect(self._tab_changed)
        self.focus.register(self.tabs)
        bv.addWidget(self.tabs)
        # what the last action did, over any tab
        self.banner = Card(stripe=INFO, translucent=True)
        bl = QHBoxLayout(self.banner)
        bl.setContentsMargins(20, 6, 20, 6)
        self.banner_text = Note("", color=FG_PRIMARY)
        bl.addWidget(self.banner_text)
        self.banner.hide()
        bv.addWidget(self.banner)
        self.stack = QStackedWidget()
        self.pages = [TabPage() for _ in TABS]
        for p in self.pages:
            p.layout_.setContentsMargins(0, 8, 10, 4)
            self.stack.addWidget(p)
        bv.addWidget(self.stack, stretch=1)
        root.addWidget(body, stretch=1)

        self.home = HomeTab(self)
        self.squad = TournamentSquadScreen(on_back=self._squad_back, embedded=True,
                                           on_hints=lambda: self._update_hints())
        self.transfers = TransfersTab(self)
        self.club = ClubTab(self)
        self.season = SeasonTab(self)
        self.nation = NationTab(self)
        self.views = [self.home, self.squad, self.transfers, self.club, self.season, self.nation]
        for page, w in zip(self.pages, self.views):
            page.layout_.addWidget(w, stretch=1)
        self.hints = HintBar()
        root.addWidget(self.hints)
        if STOCK:
            stock_screens.career(self, bv)
        self._update_hints()

    @property
    def primary_btn(self):
        return self.home.primary_btn

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # no room for a readable table in the smallest window: Season has it
        self.home.side.setVisible(self.width() >= NARROW)

    # ── entry ────────────────────────────────────────────────────────────
    def set_session(self, session, message=""):
        self.session = session
        self._message = message
        self._pending = None
        c = session.career
        hidden = set()
        if not c.user_club:
            hidden |= {TRANSFERS, CLUB}
        if not c.user_nation:
            hidden.add(NATION)
        self.tabs.set_hidden(hidden)
        self.tabs.set_index(HOME, notify=False)
        self.stack.setCurrentIndex(HOME)
        self.season.set_session()
        self.transfers.set_session()
        self.club.set_session()

    def set_message(self, text):
        self._message = text or ""

    def queue_moments(self, t, before, done, game=None):
        self._pending = (t, before, done, game)
        self._message = self._goal_text(done)

    def _goal_text(self, done):
        """What the match goal paid, when `done` has your match."""
        r = self.career.data.get("goal_result") if self.career else None
        if not r or r["fixture"] not in {f.id for f in done}:
            return ""
        return f"Goal met: {r['text']}  ·  +{money(r['reward'])}" if r["met"] else f"Goal missed: {r['text']}"

    def on_show(self):
        super().on_show()
        if not self.session:
            return
        self.refresh()
        self._focus_main()
        if self._pending:
            t, before, done, game = self._pending
            self._pending = None
            # after the screen has settled and painted once, as the tournament's
            QTimer.singleShot(0, lambda: self._play_moments(t, before, done, game, refresh=False))

    def _focus_main(self):
        """On what the tab is for: its menu or its primary button."""
        if STOCK:
            stock_screens.focus_dashboard(self)
        elif self.tabs.index() == HOME and self.primary_btn.isVisible():
            self.primary_btn.setFocus()

    def _tab_changed(self, i):
        self.stack.setCurrentIndex(i)
        self._message = ""
        self.refresh()
        motion.fade_in(self.stack.currentWidget(), ms=180)
        if STOCK:
            stock_screens.focus_dashboard(self)

    def _go_tab(self, i):
        self.tabs.set_index(i)

    def open_view(self, view):
        """A view of the Season tab."""
        self.season.set_view(view, refresh=False)
        if self.tabs.index() != SEASON:
            self.tabs.set_index(SEASON)
        else:
            self.refresh()

    def _back(self):
        """Rugby 08 style: a page goes back to the menu."""
        if STOCK and self.tabs.index() != HOME:
            self.tabs.set_index(HOME)
        else:
            self._leave()

    def _squad_back(self):
        if STOCK:
            self._back()
            return
        self.tabs.setFocus()
        self._update_hints()

    def _update_hints(self):
        if not hasattr(self, "hints"):
            return
        i = self.tabs.index()
        if i == SQUAD and self.squad.has_focus_inside():
            self.hints.set_hints(self.squad.hint_items())
            return
        hints = [("A", "select"), ("LB", "prev tab"), ("RB", "next tab")]
        if i in (TRANSFERS, CLUB, SEASON):
            hints.append(("X", "change view"))
        elif i == SQUAD:
            hints.append(("↓", "edit the squad"))
        elif i == HOME and not self.home.more_btn.isHidden():
            hints.append(("Y", "more"))
        self.hints.set_hints(hints + [("B", "back")])

    def keyPressEvent(self, event):
        action = KEYMAP.get(event.key())
        i = self.tabs.index()
        if action == Action.BACK:
            self._back()
        elif action in (Action.TAB_PREV, Action.TAB_NEXT):
            self.tabs.step(1 if action == Action.TAB_NEXT else -1)
            if not STOCK:
                self.tabs.setFocus()        # what had it is on the tab just left
        elif (action == Action.NAV_DOWN and i == SQUAD and self.squad.session
                and not self.squad.has_focus_inside()):
            self.squad.enter()
        elif action == Action.ALT and i in (TRANSFERS, CLUB, SEASON):
            self.views[i].next_view()
        elif action == Action.AUX and i == HOME and not self.home.more_btn.isHidden():
            self.more_menu()
        else:
            super().keyPressEvent(event)
            return
        event.accept()

    def focusNextPrevChild(self, forward):
        if self.tabs.index() == SQUAD and self.squad.session and not self.squad.has_focus_inside():
            self.squad.enter()
            return True
        return super().focusNextPrevChild(forward)

    # ── refresh ──────────────────────────────────────────────────────────
    def _refresh_header(self):
        """Only built again when what it says changed."""
        from app.tournament.calendar import short_date
        c = self.career
        team = c.user_club or c.user_nation
        says = (c.id, team, f"{self.season_label()}  ·  {short_date(c.today)}")
        if says == self._header_for:
            return
        self._header_for = says
        club = c.clubs.get(team) or {}
        clear_layout(self.header_holder)
        self.header = page_header(
            self.title(), right=says[2], on_back=self._back if STOCK else self._leave,
            back_text="‹ BACK" if STOCK else "‹ BACK TO MAIN MENU",
            icon=None if STOCK else team_crest(self.ds, team, club.get("kit_season"), 52))
        self.header_holder.addWidget(self.header)

    def refresh(self):
        c = self.career
        if c is None:
            return
        self._refresh_header()
        self._show_message()
        counts = {}
        for it in self.session.view("todo"):
            i = TAB_KEYS.get(it.get("tab"), HOME)
            n, sev = counts.get(i, (0, None))
            counts[i] = (n + 1, "warn" if it.get("severity") in ("warn", "bad") else sev or "info")
        self.waiting = {i: n for i, (n, _sev) in counts.items()}
        for i in range(len(TABS)):
            n, sev = counts.get(i, (0, None))
            self.tabs.set_count(i, n if i != HOME else 0, sev)
        i = self.tabs.index()
        if i == SQUAD:
            self._refresh_squad()
        else:
            self.views[i].refresh()
        if STOCK:
            if i != HOME:
                self.home.refresh()
            stock_screens.refresh_career(self)
        self._update_hints()

    def _show_message(self):
        self.banner_text.setText(self._message)
        self.banner.setVisible(bool(self._message))

    def say(self, text):
        self._message = text or ""
        self._show_message()

    def act(self, name, **kw):
        r = self.session.act(name, **kw)
        self.say(r.get("text") or ("" if r.get("ok", True) else "Not possible."))
        self.refresh()
        return r

    def set_primary(self, text, action):
        self.primary_action = action
        self.primary_btn.setText(text)
        self.primary_btn.setVisible(bool(text))

    def open_todo(self, item):
        if item.get("kind") == "sponsor":
            self.tabs.set_index(CLUB)
            self.club.show_sponsors()
        elif item.get("kind") == "job":
            self.job_offers()
        elif item.get("kind") == "story":
            self.open_story()
        else:
            tab = TAB_KEYS.get(item.get("tab"), HOME)
            if tab == TRANSFERS:
                self.transfers.open_for(item["kind"])
            elif item.get("kind") == "staff":
                self.club.show_staff()
            self.tabs.set_index(tab)

    # ── squad (lineups) ──────────────────────────────────────────────────
    def _refresh_squad(self):
        c = self.career
        team = c.user_club or c.user_nation
        t, f = self.session.next_match()
        if t is None or team not in t.teams:
            from app.career.views import team_tournament
            t = team_tournament(c, team)
        elif f is not None:
            team = next((x for x in (f.home, f.away) if x in c.human_ids()), team)
        self.squad.set_team(self.session.team_session(t), team)

    # ── the match flow ───────────────────────────────────────────────────
    def advance(self):
        before = self.career.data["date"]
        r = self.session.advance()
        weeks = (date.fromisoformat(self.career.data["date"]) - date.fromisoformat(before)).days // 7
        self.say({"human": f"{weeks} weeks later" if weeks > 1 else "",
                  "season_end": "Season over", "stuck": "Nothing left to play"}.get(r.get("stop"), ""))
        self.refresh()
        self._focus_main()

    def play(self):
        t, f = self.session.due()
        if f is not None:
            self._message = ""
            self.on_play(self.session, t, f)

    def _run_match(self, t, action):
        before = moments.snapshot(t)
        before_ids = {f.id for f in t.fixtures if f.played}
        action()
        done = [f for f in t.fixtures if f.played and f.id not in before_ids]
        self._message = self._goal_text(done)
        self._play_moments(t, before, done)

    def _play_moments(self, t, before, done, game=None, refresh=True):
        found = moments.moments_after(self.ds, t, before, done, game)
        if refresh or not found:
            self.refresh()
        if not found:
            self._focus_main()
            return
        self._playing = True

        def finished():
            self._playing = False
            self.tabs.set_index(HOME)
            self.refresh()
            self._focus_main()
        moments.play_moments(self, found, finished)

    def simulate(self):
        t, f = self.session.due()
        if f is not None:
            self._run_match(t, lambda: self.session.simulate(t, f))

    def enter_result(self):
        t, f = self.session.due()
        if f is None:
            return
        self.session.prepare(t, f)
        view = ManualResultView(t, f)
        view.auto_generate()
        ConfirmDialog(self, "Enter the result", report.fixture_caption(t, f),
                      [("CANCEL", "neutral", "cancel"), ("RECORD", "primary", "ok")],
                      lambda role: role == "ok" and self._run_match(t, lambda: self.session.enter_result(
                          t, f, view.result())), content=view, width=820)

    def next_season(self):
        c = self.career
        club = (c.clubs.get(c.user_club) or c.clubs.get(c.user_nation) or {}).get("name", "")
        r = self.session.next_season()
        if not r.get("ok"):
            self.say(r.get("text", ""))
            return
        self.tabs.set_index(HOME)
        self._message = ""
        self.refresh()
        season_review(self, r.get("summary") or {}, club, self._focus_main)

    # ── goal and story ───────────────────────────────────────────────────
    def pick_goal(self):
        """The match goals as a list (the Rugby 08 menu; Home has the cards)."""
        g = (self.session.view("home").get("next") or {}).get("goal")
        if not g:
            return
        popup = PopupList(self, width=460, height=240, own_keys=True)
        popup.set_title("match goal")
        for i, o in enumerate(g["options"]):
            popup.add_row(o["text"], i, tag=f"+{money(o['reward'])}")
        popup.size_to(len(g["options"]))
        anchor = self.menu["goal"] if STOCK else self.home.goals[0]

        def chosen(i):
            self.session.act("goal", i=i)
            self.refresh()
        popup.picked.connect(lambda i: QTimer.singleShot(0, lambda: chosen(i)))
        popup.closed.connect(anchor.setFocus)
        popup.open_at(anchor, self)
        popup.set_highlight(g["picked"])
        self._goal_popup = popup

    def open_story(self):
        s = self.career.data.get("story")
        if not s:
            return
        a, b = s["choices"]
        content = transparent(QWidget(), "story")
        v = QVBoxLayout(content)
        v.setContentsMargins(0, 0, 0, 0)
        if s.get("text"):
            v.addWidget(Note(s["text"], color=FG_PRIMARY))
        for c in (a, b):
            v.addWidget(Note(f"{c['label']}: {c['effect']}", color=FG_SECONDARY))

        def choose(role):
            if role != "cancel":
                self.act("story", choice=role)
            self._focus_main()
        ConfirmDialog(self, s["title"], "", [("LATER", "neutral", "cancel"), (b["label"].upper(), "neutral", 1),
                                              (a["label"].upper(), "primary", 0)], choose, content=content, width=640)

    # ── jobs ────────────────────────────────────────────────
    def has_job_offers(self):
        return bool(jobs.offers(self.career))

    def job_offers(self):
        c = self.career
        offers = jobs.offers(c)
        if not offers:
            self.say("No offers")
            return
        sacked = bool(c.data.get("sacked"))
        buttons = [] if sacked else [("NOT NOW", "neutral", "cancel")]
        buttons += [(jobs.where(o).upper(), "primary" if i == 0 else "neutral",
                     o["id"]) for i, o in enumerate(offers)]
        text = "  ·  ".join(f"{o['club_name']}: +{money(o['bonus'])}" for o in offers)

        def choose(role):
            # sacked, B closes the list too: the job is still to be chosen
            if role != "cancel":
                self.act("job", offer=role, accept=True)
                self._focus_main()
        ConfirmDialog(self, "Job offers", text, buttons, choose, width=760)

    # ── MORE ─────────────────────────────────────────────────────────────
    def more_menu(self):
        _t, due = self.session.due()
        over = self.session.view("home")["state"] == "season_over"
        items = [] if over else [("week", "Advance one week"), ("season", "Simulate the rest of the season")]
        if self.session.can_undo_match():
            items.append(("undo", "Undo your last match"))
        if due is not None and user_prefs.expert_mode:
            items.append(("enter", "Enter a result"))

        def week():
            r = self.session.advance_week()
            self.say("" if r.get("stop") == "week" else "Your match is due")
            self.refresh()
            self._focus_main()

        def ask(title, button, variant, action):
            def go(role):
                if role == "ok":
                    action()
                    self.refresh()
                self._focus_main()
            ConfirmDialog(self, title, "", [("CANCEL", "neutral", "cancel"), (button, variant, "ok")], go)
        picks = {"week": week, "enter": self.enter_result,
                 "season": lambda: ask("Simulate the rest of the season?", "SIMULATE", "primary",
                                       self.session.simulate_season),
                 "undo": lambda: ask("Undo your last match?", "UNDO", "danger", self.session.undo_match)}
        anchor = self.menu["more"] if STOCK else self.home.more_btn
        popup = PopupList(self, width=420, height=240, own_keys=True)
        popup.set_title("more")
        for key, label in items:
            expert = key == "enter"
            popup.add_row(label, key, tag="EXPERT" if expert else "", tag_color=EXPERT if expert else None)
        popup.size_to(len(items))
        # after the popup has closed: a dialog opened from inside the pick
        # would lose its focus to the popup's own teardown
        popup.picked.connect(lambda key: QTimer.singleShot(0, picks[key]))
        popup.closed.connect(lambda: anchor.setFocus() if not self._playing else None)
        popup.open_at(anchor, self)
        popup.set_highlight(0)
        self._more_popup = popup

    # ── the player sheet ─────────────────────────────────────────────────
    def open_player(self, pid):
        p = self.session.view("player", pid=pid)
        acts = p.get("actions") or []
        buttons, lines, fee = [("CLOSE", "neutral", "close")], [], None
        if p.get("mine"):
            ren = p.get("renew") or {}
            if p.get("until"):
                lines.append(f"{money(p.get('wage'))} a season until {p['until']}")
            lines.append(ren["why"] if ren.get("why") else f"renewal {money(ren.get('wage'))} a season")
            buttons.append(("RELEASE", "danger", "release"))
            if "list" in acts:
                buttons.append(("KEEP" if p.get("listed") else "FOR SALE", "neutral", "list"))
            if "renew" in acts:
                buttons.append(("RENEW", "primary", "renew"))
        else:
            sign, talks = p.get("sign") or {}, p.get("talks") or {}
            if sign:
                lines.append(f"Fee {money(sign['fee']) if sign['fee'] else 'none'}")
                lines.append(f"wage {money(sign['wage'])} a season")
                if talks.get("off"):
                    lines.append("Talks are over")
                elif not acts:
                    lines.append(sign["why"])
            if talks.get("rival") and "offer" in acts:
                lines.append(f"{talks['rival']} want him too")
            if "presign" in acts:
                buttons.append(("SIGN FOR NEXT SEASON", "neutral" if len(acts) > 1 else "primary", "presign"))
            if "sign" in acts:
                buttons.append(("SIGN", "primary", "sign"))
            if "offer" in acts:
                buttons.append(("MAKE OFFER", "primary", "make_offer"))
                fee = fee_field(sign["fee"])
        body, years = player_sheet(p, years=bool({"renew", "sign", "offer", "presign"} & set(acts)),
                                   terms="  ·  ".join(x for x in lines if x), fee=fee,
                                   patience=(talks["patience"], talks["of"]) if fee is not None else None)

        def go(role):
            y = int(years.value()) if years is not None else 2
            if role == "sign":
                self.act("bid", pid=pid, years=y)
            elif role in ("renew", "presign"):
                self.act(role, pid=pid, years=y)
            elif role == "make_offer":
                r = self.act("make_offer", pid=pid, fee=fee.as_int() or 0, years=y)
                if r.get("ok") and r.get("signed") is False:
                    QTimer.singleShot(0, lambda: self.open_player(pid))       # the talks go on
            elif role == "list":
                self.act("list", pid=pid, on=not p.get("listed"))
            elif role == "release":
                ConfirmDialog(self, f"Release {p['name']}?", "",
                              [("CANCEL", "neutral", "cancel"), ("RELEASE", "danger", "ok")],
                              lambda r: r == "ok" and self.act("release", pid=pid))
        ConfirmDialog(self, p["name"], "", buttons, go, cancel_role="close", content=body, width=720)

    # ── leaving ──────────────────────────────────────────────────────────
    def _leave(self):
        def go(role):
            if role == "ok":
                self.session.save()
                self.on_back_cb()
        ConfirmDialog(self, "Back to the main menu?", "Your progress is saved.",
                      [("STAY", "neutral", "cancel"), ("MAIN MENU", "primary", "ok")], go)
