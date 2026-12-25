"""
screens/career/tabs/season.py — Season: one view at a time, as the
tournament's Competition tab: TABLE, FIXTURES (with each match's report) and
BRACKET of the competition picked, TROPHIES (the shelf and every season), NEWS,
and your CAREER (reputation, record, a row a season, who played most for you).
"""
from datetime import date

from PyQt5.QtWidgets import QHBoxLayout, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget

from app.tournament import report
from ui import motion
from ui.broadcast import Card
from ui.editor_kit import ChoiceField, Note
from ui.theme import FG_MUTED, FG_SECONDARY, GREEN

from screens.tournament.bracket import BracketView
from screens.tournament.common import (DataTable, NewsItem, clear_layout, fill_fixtures, fixtures_table, section,
                                       standings_table, transparent)
from screens.tournament.dashboard import show_report

from ..cards import TileRow, ViewRow
from ..widgets import RESULT_LABEL, shelf_grid
from .home import NEWS_KIND

VIEWS = ["Table", "Fixtures", "Bracket", "Trophies", "News", "Career"]
TABLE, FIXTURES, BRACKET, TROPHIES, NEWS, CAREER = range(len(VIEWS))
OF_COMPETITION = (TABLE, FIXTURES, BRACKET)
NEWS_SHOWN = 120


class SeasonTab(QWidget):
    def __init__(self, screen, parent=None):
        super().__init__(parent)
        self.screen = screen
        self.view = TABLE
        self._dynamic = []              # focusable widgets rebuilt on refresh
        transparent(self, "careerSeason")
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        row = QHBoxLayout()
        row.setSpacing(24)
        self.view_row = ViewRow(VIEWS, screen.focus)
        self.view_row.picked.connect(self.set_view)
        self.view_btns = self.view_row.buttons
        row.addWidget(self.view_row)
        self.pick = ChoiceField("Competition", allow_blank=False)
        self.pick.edited.connect(lambda _v: self._competition_changed())
        screen.focus.register(self.pick)
        row.addWidget(self.pick, stretch=1)
        row.addStretch(0)
        v.addLayout(row)
        self.stack = QStackedWidget()
        v.addWidget(self.stack, stretch=1)

        self.holders = {}
        for view in range(len(VIEWS)):
            page = transparent(QWidget(), f"careerView{view}")
            holder = self.holders[view] = QVBoxLayout(page)
            holder.setContentsMargins(0, 0, 0, 0)
            holder.setSpacing(12)
            self.stack.addWidget(page)
        self.fixtures = fixtures_table()
        self.holders[FIXTURES].addWidget(self.fixtures)

    # ── what is shown ────────────────────────────────────────────────────
    def set_session(self):
        """Another career: back on its own league."""
        self.view = TABLE
        self.pick.set_options([])
        self.pick.set_value("")

    def set_competition(self, tid):
        self._fill_pick()
        self.pick.set_value(tid)

    def set_view(self, view, refresh=True):
        self.view = view
        if refresh:
            self.screen.refresh()
            motion.fade_in(self.stack.currentWidget(), ms=160)

    def next_view(self):
        shown = self.views_shown()
        self.set_view(shown[(shown.index(self.view) + 1) % len(shown)] if self.view in shown else shown[0])

    def _competition_changed(self):
        self.screen.refresh()

    def _fill_pick(self):
        c = self.screen.career
        names = {t.id: t.name for t in c.tournaments}
        self.pick.display = lambda tid: names.get(tid, tid)
        self.pick.set_options(list(names))
        if self.pick.value() not in names:
            first = c.league if c.league is not None and c.league.id in names else None
            self.pick.set_value(first.id if first else next(iter(names), ""))

    def _tournament(self):
        self._fill_pick()
        tid = self.pick.value()
        return self.screen.career.tournament(tid) if tid else None

    def views_shown(self):
        t = self._tournament()
        kinds = {s.kind for s in t.stages} if t is not None else set()
        return ([TABLE] if "round_robin" in kinds else []) + [FIXTURES] + (
            [BRACKET] if "knockout" in kinds else []) + [TROPHIES, NEWS, CAREER]

    # ── refresh ──────────────────────────────────────────────────────────
    def refresh(self):
        for w in self._dynamic:
            self.screen.focus.unregister(w)
        self._dynamic = []
        shown = self.views_shown()
        if self.view not in shown:
            self.view = shown[0]
        self.view_row.set_shown(shown)
        self.view_row.set_index(self.view)
        self.pick.setVisible(self.view in OF_COMPETITION and len(self.pick.options) > 1)
        # as tall as the view shown, not as the longest of them
        for i in range(self.stack.count()):
            policy = QSizePolicy.Preferred if i == self.view else QSizePolicy.Ignored
            self.stack.widget(i).setSizePolicy(policy, policy)
        self.stack.setCurrentIndex(self.view)
        t = self._tournament()
        {TABLE: self._table, FIXTURES: self._fixtures, BRACKET: self._bracket,
         TROPHIES: self._trophies, NEWS: self._news, CAREER: self._career}[self.view](t)

    def _register(self, w):
        self.screen.focus.register(w)
        self._dynamic.append(w)
        return w

    def _table(self, t):
        holder = self.holders[TABLE]
        clear_layout(holder)
        c = self.screen.career
        zones = self.screen.session.view("zones", tid=t.id)
        groups = [(st, g) for st in t.stages if st.kind == "round_robin" for g in st.groups]
        for st, g in groups:
            w, v = section(report.group_title(st, g) if len(st.groups) > 1 or len(t.stages) == 1
                           else f"{st.name} · table")
            v.addWidget(self._register(standings_table(self.screen.ds, t, st, g, c.human_ids(),
                                                       up=zones["up"] or None, down=zones["down"])))
            holder.addWidget(w)
        holder.addStretch(1)

    def _fixtures(self, t):
        fill_fixtures(self.fixtures, self.screen.ds, t, self.screen.career.human_ids())
        col = self.fixtures.columnCount() - 1
        for r, fid in enumerate(self.fixtures.keys):
            f = t.fixture(fid) if fid else None
            if f is not None and f.played:
                self._register(self.fixtures.add_row_button(r, col, "Open match report",
                                                            lambda _=False, f=f: self._report(t, f)))

    def _report(self, t, f):
        if f is not None and f.played:
            show_report(self.screen, self.screen.ds, t, f)

    def _bracket(self, t):
        holder = self.holders[BRACKET]
        clear_layout(holder)
        if not any(f.knockout for f in t.fixtures):
            holder.addWidget(Note("The knockout matches aren't drawn yet.", color=FG_MUTED))
        else:
            view = BracketView(self.screen.ds, t, list(self.screen.career.human_ids()))
            view.report.connect(lambda fid: self._report(t, t.fixture(fid)))
            row = QHBoxLayout()
            row.addWidget(self._register(view))
            row.addStretch(1)
            holder.addLayout(row)
        holder.addStretch(1)

    def _trophies(self, _t):
        holder = self.holders[TROPHIES]
        clear_layout(holder)
        shelves = self.screen.session.view("cabinet")["shelves"]
        if not shelves:
            holder.addWidget(Note("No competition finished yet.", color=FG_MUTED))
            holder.addStretch(1)
            return
        holder.addWidget(shelf_grid(self.screen.ds, shelves, columns=4))
        eds = sorted((e for g in shelves for e in g["editions"]), key=lambda e: str(e["season"]), reverse=True)
        w, v = section("every season")
        table = DataTable(["Season", "Competition", "Team", "Result"], stretch_col=1, widths={0: 100, 2: 200, 3: 200})
        table.set_static()
        table.set_rows([[f"{int(e['season']) - 1}-{str(e['season'])[-2:]}" if str(e["season"]).isdigit() else e["season"],
                         e["competition"], e["team_name"],
                         {"text": result_text(e), "color": GREEN if e["result"] == "winner" else FG_SECONDARY}]
                        for e in eds])
        table.fit_height()
        v.addWidget(table)
        holder.addWidget(w)
        holder.addStretch(1)

    def _career(self, _t):
        holder = self.holders[CAREER]
        clear_layout(holder)
        h = self.screen.session.view("hall")
        tiles = TileRow(4, height=66)
        rival = h.get("rival")
        tiles.set_tiles([
            {"label": "Reputation", "value": h["word"], "meter": h["reputation"] / 100, "tone": "good"},
            {"label": "Won  ·  drawn  ·  lost", "value": f"{h['w']}-{h['d']}-{h['l']}"},
            {"label": "Titles", "value": h["titles"]},
            {"label": f"Rival  ·  {rival['name']}", "value": f"{rival['w']}-{rival['d']}-{rival['l']}"} if rival
            else {"label": "Goals met", "value": h["goals"]}])
        holder.addWidget(tiles)
        if h["seasons"]:
            w, v = section("seasons")
            table = DataTable(["Season", "Club", "League", "Place", "W-D-L", "Won"], stretch_col=5,
                              widths={0: 90, 1: 170, 2: 190, 3: 70, 4: 90})
            table.set_static()
            from app.career.views import ordinal
            table.set_rows([[f"{int(r['season']) - 1}-{str(r['season'])[-2:]}", r["club"], r["competition"],
                             ordinal(r["place"]) if r.get("place") else "–", "-".join(str(x) for x in r["wdl"]),
                             {"text": ", ".join(r["won"]), "color": GREEN}] for r in h["seasons"]])
            table.fit_height()
            v.addWidget(table)
            holder.addWidget(w)
        if h["legends"]:
            w, v = section("most games for you")
            table = DataTable(["Name", "Club", "Games", "Tries", "Points", "Best player"], stretch_col=0,
                              widths={1: 200, 2: 80, 3: 80, 4: 80, 5: 150})
            table.set_static()
            table.set_rows([[r["name"], r["club"], str(r["apps"]), str(r["tries"]), str(r["points"]), str(r["motm"])]
                            for r in h["legends"]])
            table.fit_height()
            v.addWidget(table)
            holder.addWidget(w)
        holder.addStretch(1)

    def _news(self, _t):
        holder = self.holders[NEWS]
        clear_layout(holder)
        items = self.screen.session.view("news")[:NEWS_SHOWN]
        if not items:
            holder.addWidget(Note("No news yet.", color=FG_MUTED))
        month, lay = None, None
        for n in items:
            d = date.fromisoformat(n["date"][:10])
            if (d.year, d.month) != month:
                month = (d.year, d.month)
                w, v = section(d.strftime("%B %Y"))
                card = Card(translucent=True)
                lay = QVBoxLayout(card)
                lay.setContentsMargins(6, 4, 6, 4)
                lay.setSpacing(0)
                v.addWidget(card)
                holder.addWidget(w)
            lay.addWidget(NewsItem({"kind": NEWS_KIND.get(n["kind"], ""), "text": n["text"]},
                                   day_label=f"{d.day} {d.strftime('%b')}"))
        holder.addStretch(1)


def result_text(e):
    """"Champions", "Semi-final", "6th"."""
    if e["result"] == "pool":
        from app.career.views import ordinal
        return ordinal(e["place"]) if e.get("place") else "Out early"
    return RESULT_LABEL.get(e["result"], e["result"]).capitalize()
