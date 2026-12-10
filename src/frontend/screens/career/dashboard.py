"""
screens/career/dashboard.py — The running career (and World League).

The header (the career, your club, the season, the date) over the tabs:

  Home       the next match and ONE primary action (PLAY MATCH / CONTINUE
             / NEXT SEASON), SIMULATE, MORE (a week, enter a result, the
             rest of the season, undo); four tiles; to do; table; news
  Squad      the team sheet (the tournament squad screen)
  Transfers  find, your squad, offers (World League: points)
  Club       money, the board, the four upgrades, sponsor, ground
  Season     competitions, trophies, news
  Nation     the national squad you pick (national coach only)

Tabs carry a count of what waits there (the to-do list). Every action
goes through the CareerSession, which saves at each step.
Pad: Q/E switch tabs, A select, B back (to the main menu), Y more.
"""
from datetime import date

from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import QStackedWidget, QVBoxLayout, QWidget

from app.input import KEYMAP, Action
from app.screen_base import Screen
from app.tournament import report
from ui.broadcast import HintBar, page_header
from ui.dropdown import PopupList
from ui.editor_kit import ConfirmDialog, Note, TabPage, TabStrip
from ui.theme import BG_BASE, INFO

from screens.tournament import moments
from screens.tournament.manual_result import ManualResultView
from screens.tournament.squad import TournamentSquadScreen

from .cards import money, player_sheet
from .tabs.club import ClubTab
from .tabs.home import HomeTab
from .tabs.nation import NationTab
from .tabs.season import SeasonTab
from .tabs.transfers import TransfersTab
from .widgets import season_review

TABS = ["Home", "Squad", "Transfers", "Club", "Season", "Nation"]
HOME, SQUAD, TRANSFERS, CLUB, SEASON, NATION = range(len(TABS))
TAB_KEYS = {"home": HOME, "squad": SQUAD, "transfers": TRANSFERS, "club": CLUB, "season": SEASON, "nation": NATION}


class CareerDashboardScreen(Screen):
    def __init__(self, ds, on_back, on_play):
        super().__init__(on_back=on_back)
        self.ds = ds
        self.on_play = on_play          # fn(session, t, fixture): the game
        self.session = None
        self._message = ""
        self._pending = None            # (t, before, done, game): moments to play on show
        self.primary_action = None
        self._build()

    @property
    def career(self):
        return self.session.career if self.session else None

    def season_label(self):
        s = self.career.season
        return f"{int(s) - 1}-{s[-2:]}"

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
        bv.setContentsMargins(32, 10, 32, 8)
        bv.setSpacing(8)
        self.tabs = TabStrip(TABS, font_size=13)
        self.tabs.changed.connect(self._tab_changed)
        self.focus.register(self.tabs)
        bv.addWidget(self.tabs)
        self.status = Note("", color=INFO)
        self.status.hide()
        bv.addWidget(self.status)
        self.stack = QStackedWidget()
        self.pages = [TabPage() for _ in TABS]
        for p in self.pages:
            p.layout_.setContentsMargins(0, 6, 4, 4)
            self.stack.addWidget(p)
        bv.addWidget(self.stack, stretch=1)
        root.addWidget(body, stretch=1)
        self.hints = HintBar()
        self.hints.set_hints([("Q/E", "tabs"), ("A", "select"), ("Y", "more"), ("B", "back")])
        root.addWidget(self.hints)

        self.home = HomeTab(self)
        self.squad = TournamentSquadScreen(on_back=lambda: self.tabs.setFocus(), embedded=True)
        self.transfers = TransfersTab(self)
        self.club = ClubTab(self)
        self.season = SeasonTab(self)
        self.nation = NationTab(self)
        self.views = [self.home, self.squad, self.transfers, self.club, self.season, self.nation]
        for page, w in zip(self.pages, self.views):
            page.layout_.addWidget(w, stretch=1)

    @property
    def primary_btn(self):
        return self.home.primary_btn

    # ── entry ────────────────────────────────────────────────────────────
    def set_session(self, session, message=""):
        self.session = session
        self._message = message
        self._pending = None
        c = session.career
        hidden = set()
        if c.mode == "world_league":
            hidden = {CLUB, NATION}
        else:
            if not c.user_club:
                hidden |= {TRANSFERS, CLUB}
            if not c.user_nation:
                hidden.add(NATION)
        self.tabs.set_hidden(hidden)
        self.tabs.set_index(HOME, notify=False)
        self.stack.setCurrentIndex(HOME)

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
        if action == Action.AUX and self.tabs.index() == HOME:
            self.more_menu()
            event.accept()
            return
        super().keyPressEvent(event)

    # ── refresh ──────────────────────────────────────────────────────────
    def refresh(self):
        c = self.career
        if c is None:
            return
        from app.tournament.calendar import short_date
        from app.career.views import name
        clear = self.header_holder
        while clear.count():
            w = clear.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        me = name(c, c.user_club or c.user_nation)
        mode = "World League  ·  " if c.mode == "world_league" else ""
        self.header_holder.addWidget(page_header(
            me, right=f"{mode}{self.season_label()}  ·  {short_date(c.today)}", on_back=self._leave))
        self.status.setText(self._message)
        self.status.setVisible(bool(self._message))
        todo = self.session.view("todo")
        counts = {}
        for it in todo:
            i = TAB_KEYS.get(it.get("tab"), HOME)
            n, sev = counts.get(i, (0, None))
            counts[i] = (n + 1, "warn" if it.get("severity") in ("warn", "bad") else sev or "info")
        for i in range(len(TABS)):
            n, sev = counts.get(i, (0, None))
            self.tabs.set_count(i, n if i != HOME else 0, sev)
        i = self.tabs.index()
        if i == SQUAD:
            self._refresh_squad()
        else:
            self.views[i].refresh()

    def say(self, text):
        self._message = text or ""
        self.status.setText(self._message)
        self.status.setVisible(bool(self._message))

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
            self.club.choose_sponsor()
        elif item.get("kind") == "job":
            self.job_offers()
        else:
            tab = TAB_KEYS.get(item.get("tab"), HOME)
            self.tabs.set_index(tab)
            if tab == TRANSFERS:
                self.transfers.toggle.set_index({"offers": 2, "contracts": 1, "unhappy": 1}.get(item["kind"], 0))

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
        if self.primary_btn.isVisible():
            self.primary_btn.setFocus()

    def play(self):
        t, f = self.session.due()
        if f is not None:
            self._message = ""
            self.on_play(self.session, t, f)

    def _run_match(self, t, action):
        before = moments.snapshot(t)
        before_ids = {f.id for f in t.fixtures if f.played}
        action()
        self._message = ""
        self._play_moments(t, before, [f for f in t.fixtures if f.played and f.id not in before_ids])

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
        season_review(self, r.get("summary") or {}, club, lambda: self.primary_btn.setFocus())

    def job_offers(self):
        c = self.career
        wl = c.data.get("wl") or {}
        offers = wl.get("job_offers") or []
        if not offers:
            self.say("No offers")
            return
        from app.career.worldleague import NAMES
        sacked = bool(c.data.get("sacked"))
        buttons = [] if sacked else [("NOT NOW", "neutral", "cancel")]
        buttons += [(f"{o['club_name'].upper()}  ·  {NAMES[o['division']].upper()}", "primary" if i == 0 else "neutral",
                     o["id"]) for i, o in enumerate(offers)]
        text = "  ·  ".join(f"{o['club_name']}: +{o['bonus']} points" for o in offers)
        ConfirmDialog(self, "Job offers", text, buttons,
                      lambda r: r != "cancel" and self.act("job", offer=r, accept=True),
                      cancel_role="cancel" if not sacked else buttons[0][2], width=760)

    def more_menu(self):
        due_t, due_f = self.session.due()
        items = [("week", "Advance one week")]
        if due_f is not None:
            items.append(("enter", "Enter a result"))
        items.append(("season", "Simulate the rest of the season"))
        if self.session.can_undo_match():
            items.append(("undo", "Undo your last match"))

        def pick(key):
            if key == "week":
                r = self.session.advance_week()
                self.say("" if r.get("stop") == "week" else "Your match is due")
                self.refresh()
            elif key == "enter":
                self.enter_result()
            elif key == "season":
                ConfirmDialog(self, "Simulate the rest of the season?", "",
                              [("CANCEL", "neutral", "cancel"), ("SIMULATE", "primary", "ok")],
                              lambda role: role == "ok" and (self.session.simulate_season(), self.refresh()))
            elif key == "undo":
                ConfirmDialog(self, "Undo your last match?", "",
                              [("CANCEL", "neutral", "cancel"), ("UNDO", "danger", "ok")],
                              lambda role: role == "ok" and (self.session.undo_match(), self.refresh()))
        btn = self.home.more_btn
        popup = PopupList(self, width=420, height=240, own_keys=True)
        popup.set_title("more")
        for key, label in items:
            popup.add_row(label, key)
        popup.size_to(len(items))
        popup.picked.connect(lambda key: QTimer.singleShot(0, lambda: pick(key)))
        popup.closed.connect(btn.setFocus)
        popup.open_at(btn, self)
        popup.set_highlight(0)
        self._more_popup = popup

    # ── the player sheet ─────────────────────────────────────────────────
    def open_player(self, pid):
        c = self.career
        p = self.session.view("player", pid=pid)
        acts = p.get("actions") or []
        wl = c.mode == "world_league"
        years_needed = not wl and ("sign" in acts or "renew" in acts)
        buttons = [("CLOSE", "neutral", "close")]
        text = ""
        if wl:
            if "sell" in acts:
                buttons.append((f"SELL  +{p['sell_value']} PTS", "danger", "sell"))
            elif "sign" in acts:
                sign = p["sign"]
                text = f"{p['cost']} points" + (f"  ·  {sign['why']}" if not sign["ok"] else "")
                if sign["ok"]:
                    buttons.append(("SIGN", "primary", "sign"))
        elif p.get("mine"):
            ren = p.get("renew") or {}
            con = f"{money(p.get('wage'))} a season until {p.get('until')}" if p.get("until") else ""
            text = con + (f"  ·  renewal {money(ren.get('wage'))} a season" if ren else "")
            buttons += [("RELEASE", "danger", "release"),
                        ("KEEP" if p.get("listed") else "FOR SALE", "neutral", "list"), ("RENEW", "primary", "renew")]
        elif "sign" in acts:
            sign = p["sign"]
            text = (f"Fee {money(sign['fee']) if sign['fee'] else 'none'}  ·  wage {money(sign['wage'])} a season"
                    + (f"  ·  {sign['why']}" if not sign["ok"] else ""))
            if sign["ok"]:
                buttons.append(("SIGN", "primary", "sign"))

        body, years = player_sheet(p, years=years_needed, terms=text)

        def go(role):
            y = int(years.value()) if years is not None else 2
            if role == "sign":
                self.act("bid", pid=pid, years=y)
            elif role == "renew":
                self.act("renew", pid=pid, years=y)
            elif role == "sell":
                self.act("sell", pid=pid)
            elif role == "list":
                self.act("list", pid=pid, on=not p.get("listed"))
            elif role == "release":
                ConfirmDialog(self, f"Release {p['name']}?", "",
                              [("CANCEL", "neutral", "cancel"), ("RELEASE", "danger", "ok")],
                              lambda r: r == "ok" and self.act("release", pid=pid))
        ConfirmDialog(self, p["name"], "", buttons, go, cancel_role="close", content=body, width=720)

    # ── leaving ──────────────────────────────────────────────────────────
    def _leave(self):
        self.session.save()
        if self.on_back_cb:
            self.on_back_cb()
