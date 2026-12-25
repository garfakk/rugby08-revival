"""
screens/career/tabs/club.py — Club, one view at a time: OVERVIEW (money, the
board, the academy), STAFF (four people, pick one of three for a job), STADIUM
(its seats and crowds, what to build around them, a bigger ground), SPONSORS
(every spot of the ground, offers for the free ones, the logos on the pitch).
"""
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QGridLayout, QHBoxLayout, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget

from app.career import dressing
from ui.broadcast import eyebrow_label
from ui.editor_kit import ConfirmDialog, Note, compact_button
from ui.theme import DANGER_LITE, FG_PRIMARY, FG_SECONDARY, GREEN, T_LABEL

from screens.tournament.common import DataTable, clear_layout, transparent

from ..cards import Block, Meter, TileRow, TrackTile, ViewRow, money
from ..pieces import CrowdView, PersonCard, SpotCard, WorkCard
from ..sponsor_view import GroundView, PlaceDialog, brand_label
from .transfers import wage_tile

OVERVIEW, STAFF, STADIUM, SPONSORS = range(4)


class ClubTab(QWidget):
    def __init__(self, screen, parent=None):
        super().__init__(parent)
        self.screen = screen
        transparent(self, "careerClub")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(12)
        self.view_row = ViewRow(["Overview", "Staff", "Stadium", "Sponsors"], screen.focus)
        self.view_row.picked.connect(self.set_view)
        outer.addWidget(self.view_row)
        self.stack = QStackedWidget()
        outer.addWidget(self.stack, stretch=1)
        for build in (self._build_overview, self._build_staff, self._build_stadium, self._build_sponsors):
            page = transparent(QWidget(), "careerClubPage")
            build(page)
            self.stack.addWidget(page)

    def _build_staff(self, page):
        grid = QGridLayout(page)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(12)
        self.people = []
        for i in range(4):
            card = PersonCard()
            card.activated.connect(lambda card=card: self._choose_staff(card.data["role"]))
            self.screen.focus.register(card)
            grid.addWidget(card, i // 2, i % 2)
            self.people.append(card)
        grid.setRowStretch(2, 1)

    def _build_stadium(self, page):
        h = QHBoxLayout(page)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(24)
        left = QVBoxLayout()
        left.setSpacing(8)
        self.ground_block = Block("ground")
        self.ground_tiles = TileRow(3, height=66)
        self.ground_block.body.addWidget(self.ground_tiles)
        self.look_btn = compact_button("3D VIEW", "primary")
        self.look_btn.clicked.connect(self.open_look)
        self.screen.focus.register(self.look_btn)
        self.ground_block.body.addWidget(self.look_btn, alignment=Qt.AlignLeft)
        left.addWidget(self.ground_block)
        crowds = Block("crowds")
        self.crowds = CrowdView()
        crowds.body.addWidget(self.crowds, stretch=1)
        left.addWidget(crowds, stretch=1)
        h.addLayout(left, stretch=5)
        right = QVBoxLayout()
        right.setSpacing(7)
        self.works = {}
        for key in ("hospitality", "shop", "fans", "hybrid", "led", "move"):
            card = self.works[key] = WorkCard()
            card.activated.connect(lambda key=key: self._build_work(key))
            self.screen.focus.register(card)
            right.addWidget(card)
        right.addStretch(1)
        h.addLayout(right, stretch=4)

    def _build_sponsors(self, page):
        from app.career.sponsors import SPOTS
        h = QHBoxLayout(page)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(24)
        self.spots_block = Block("sponsors")
        self.spots_block.body.setSpacing(3)
        self.spots = {}
        for spot in SPOTS:
            card = self.spots[spot] = SpotCard()
            card.activated.connect(lambda spot=spot: self._open_spot(spot))
            self.screen.focus.register(card)
            self.spots_block.body.addWidget(card)
        self.spots_block.body.addStretch(1)
        h.addWidget(self.spots_block, stretch=4)
        self.ground_view = GroundView()
        h.addWidget(self.ground_view, stretch=5)

    def _build_overview(self, page):
        screen = self.screen
        h = QHBoxLayout(page)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(28)

        left = QVBoxLayout()
        left.setSpacing(16)
        self.money_block = Block("money")
        self.tiles = TileRow(2, height=70)
        self.money_block.body.addWidget(self.tiles)
        self.lines = DataTable(["", ""], stretch_col=0, widths={1: 110})
        self.lines.horizontalHeader().hide()
        self.lines.set_static()
        self.lines.ROW_H = 28
        self.lines.verticalHeader().setMinimumSectionSize(20)
        self.money_block.body.addWidget(self.lines)
        left.addWidget(self.money_block)
        self.board = Block("board")
        self.security = Meter("job security")
        self.board.body.addWidget(self.security)
        self.objectives = QVBoxLayout()
        self.objectives.setSpacing(2)
        self.board.body.addLayout(self.objectives)
        left.addWidget(self.board)
        left.addStretch(1)
        h.addLayout(left, stretch=1)

        right = QVBoxLayout()
        right.setSpacing(16)
        self.sponsor = Block("sponsors")
        self.sponsor_tiles = TileRow(2, height=70)
        self.sponsor.body.addWidget(self.sponsor_tiles)
        self.sponsor_btn = compact_button("SPONSORS", "primary")
        self.sponsor_btn.clicked.connect(self.show_sponsors)
        screen.focus.register(self.sponsor_btn)
        self.sponsor.body.addWidget(self.sponsor_btn, alignment=Qt.AlignLeft)
        right.addWidget(self.sponsor)
        self.tracks_block = Block("youth")
        self.track = TrackTile("academy")
        self.track.upgrade.connect(self._upgrade)
        screen.focus.register(self.track.button)
        self.tracks_block.body.addWidget(self.track)
        right.addWidget(self.tracks_block)
        right.addStretch(1)
        h.addLayout(right, stretch=1)

    # ── what is shown ────────────────────────────────────────────────────
    def set_session(self):
        self.view_row.set_index(OVERVIEW)

    @property
    def view(self):
        return self.view_row.index()

    def set_view(self, i):
        self.view_row.set_index(i)
        self.screen.refresh()

    def next_view(self):
        self.set_view(self.view_row.after())

    def show_staff(self):
        self.view_row.set_index(STAFF)

    def refresh(self):
        i = self.view
        for k in range(self.stack.count()):         # as tall as the view shown
            policy = QSizePolicy.Preferred if k == i else QSizePolicy.Ignored
            self.stack.widget(k).setSizePolicy(policy, policy)
        self.stack.setCurrentIndex(i)
        (self._overview, self._staff, self._stadium, self._sponsors)[i]()

    # ── staff ────────────────────────────────────────────────────────────
    def _staff(self):
        for card, row in zip(self.people, self.screen.session.view("staff")):
            card.set_data(row)

    def _choose_staff(self, role):
        row = next(x for x in self.screen.session.view("staff") if x["role"] == role)
        content = transparent(QWidget(), "staffOffers")
        cv = QVBoxLayout(content)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(10)
        for x in row["candidates"]:
            cv.addWidget(eyebrow_label(f"{x['name']}   {'★' * x['stars']}", color=FG_PRIMARY, size=14))
            cv.addWidget(Note(f"{x['perk_text']}  ·  {money(x['cost'])}",
                              color=FG_SECONDARY if x["affordable"] else DANGER_LITE))
        if not row["candidates"]:
            cv.addWidget(Note("Nobody until next season.", color=FG_SECONDARY))
        can = [(i, x) for i, x in enumerate(row["candidates"]) if x["affordable"]]
        buttons = [("CANCEL", "neutral", "cancel")] + [(x["name"].split(" ", 1)[-1].upper(), "neutral", i) for i, x in can]
        ConfirmDialog(self.screen, row["label"], "", buttons,
                      lambda r: r != "cancel" and self.screen.act("hire", role=role, i=r), content=content, width=680)

    # ── stadium ──────────────────────────────────────────────────────────
    def _stadium(self):
        v = self._g = self.screen.session.view("ground")
        self.crowds.set_fills(v["fills"])
        self.ground_block.title.set_title(v["name"] or "Ground")
        fill = v["fill"]
        self.ground_tiles.set_tiles([
            {"label": "Seats", "value": f"{v['capacity'] or 0:,}"},
            {"label": "Filled", "value": f"{round(fill * 100)}%" if fill is not None else "–",
             "tone": "good" if fill and fill >= 0.9 else ""},
            {"label": "Pitch", "value": "Good" if v["pitch"] >= 80 else "Fair" if v["pitch"] >= 60 else "Poor",
             "tone": "bad" if v["pitch"] < 60 else ""}])
        notes = {"shop": "+35% shop sales", "fans": "bigger crowds", "hybrid": "stays good all season",
                 "led": "ad boards sell for more"}
        for w in v["works"]:
            note = f"+{money(w['gain'])} a match" if w["gain"] else notes.get(w["key"], "")
            self.works[w["key"]].set_data(self._work(w, note, not v["move"]))
        if self.works["led"].data.get("done"):
            self.works["led"].set_data({"label": "Ad boards", "value": f"{v['ads'].capitalize()}  ›", "on": True,
                                        "ads": v["ads"]})
        self.works["move"].set_data({"label": "New ground", "note": v["move"]["name"] if v["move"] else "",
                                     "value": "Next season" if v["move"] else "Choose  ›",
                                     "ready": bool(v["move"]), "on": not v["move"]})

    @staticmethod
    def _work(w, note, stays):
        from datetime import date

        from app.tournament.calendar import short_date
        d = {"label": w["label"], "level": w["level"], "max": w["max"], "note": note}
        if w["ready"]:
            return dict(d, value=f"Ready {short_date(date.fromisoformat(w['ready']))}", ready=True)
        if w["cost"] is None:
            return dict(d, value="Done", done=True)
        return dict(d, value=money(w["cost"]), on=w["affordable"] and stays)

    def open_look(self):
        from ..ground_view import GroundDialog
        GroundDialog(self.screen)

    def _build_work(self, key):
        if key == "move":
            self._choose_ground()
            return
        card = self.works[key].data
        if card.get("ads"):
            self.screen.act("ads", mode="static" if card["ads"] == "scrolling" else "scrolling")
            return
        if card.get("ready") or card.get("done"):
            return
        if not card.get("on"):
            self.screen.say("Not enough funds" if not self._g["move"] else "You move next season")
            return
        ConfirmDialog(self.screen, f"Build {card['label']}?", f"{card['value']}  ·  {card['note']}",
                      [("CANCEL", "neutral", "cancel"), ("BUILD", "primary", "ok")],
                      lambda r: r == "ok" and self.screen.act("build", what=key))

    def _choose_ground(self):
        if self._g["move"]:
            return
        rows = self.screen.session.view("grounds")
        funds = self.screen.session.view("club")["funds"]
        if not rows:
            self.screen.say("No bigger ground")
            return
        content = transparent(QWidget(), "grounds")
        cv = QVBoxLayout(content)
        cv.setContentsMargins(0, 0, 0, 0)
        table = DataTable(["Ground", "Country", "Seats", "Price"], stretch_col=0, widths={1: 150, 2: 100, 3: 100})
        table.set_rows([[r["name"], r["country"], f"{r['seats']:,}",
                         {"text": money(r["cost"]), "color": FG_PRIMARY if r["cost"] <= funds else DANGER_LITE}]
                        for r in rows], [r["id"] for r in rows])
        table.fit_height()
        table.selectRow(0)
        cv.addWidget(table)

        def go(role):
            if role == "ok" and table.current_key():
                self.screen.act("move", stadium=table.current_key())
        dialog = ConfirmDialog(self.screen, "New ground", "",
                               [("CANCEL", "neutral", "cancel"), ("MOVE", "primary", "ok")], go, content=content,
                               width=760)
        table.activated_row.connect(lambda _r: dialog.choose("ok"))
        table.setFocus()

    # ── overview ─────────────────────────────────────────────────────────
    def _overview(self):
        v = self.screen.session.view("club")
        self._v = v
        self.tiles.set_tiles([{"label": "Funds", "value": money(v["funds"]), "tone": "bad" if v["funds"] < 0 else ""},
                              wage_tile(v)])
        rows = [[m["what"], {"text": money(m["amount"]), "color": GREEN if m["amount"] >= 0 else DANGER_LITE,
                              "align": Qt.AlignRight}] for m in v["money"]]
        self.lines.set_rows(rows)
        self.lines.setFixedHeight(self.lines.ROW_H * max(1, len(rows)) + 4)
        self.money_block.set_right("this season")
        sec = v["security"]
        self.security.set_value(sec / 100, v["security_word"],
                                "bad" if sec < 25 else "warn" if sec < 45 else "good")
        clear_layout(self.objectives)
        for o in v["objectives"]:
            self.objectives.addWidget(Note(o["text"], color=FG_SECONDARY, size=T_LABEL))
        self.track.set_track(v["tracks"][0])
        sp = v["sponsors"]
        self.sponsor_tiles.set_tiles([{"label": "Signed", "value": f"{sp['signed']} / {len(sp['spots'])}"},
                                      {"label": "A season", "value": money(sp["income"])}])

    @staticmethod
    def _terms(o):
        bonus = o.get("bonus") or {}
        bits = [f"{money(o.get('fixed'))} a season"]
        if o.get("now") and not o.get("until"):
            bits.append(f"+{money(o['now'])} now")
        if bonus.get("amount"):
            bits.append(f"+{money(bonus['amount'])} {bonus.get('label', '')}")
        if o.get("until"):
            bits.append(f"until {o['until']}")
        elif o.get("years"):
            bits.append(f"{o['years']} years" if o["years"] > 1 else "1 year")
        return "  ·  ".join(bits)

    def _upgrade(self, key):
        t = next(x for x in self._v["tracks"] if x["key"] == key)
        ConfirmDialog(self.screen, f"Upgrade {t['label']}?", f"{money(t['cost'])}  ·  {t['effect']}",
                      [("CANCEL", "neutral", "cancel"), ("UPGRADE", "primary", "ok")],
                      lambda r: r == "ok" and self.screen.act("upgrade", track=key))

    # ── sponsors ─────────────────────────────────────────────────────────
    def show_sponsors(self):
        self.set_view(SPONSORS)
        free = next((c for c in self.spots.values() if c.data.get("ready")), None)
        (free or next(iter(self.spots.values()))).setFocus()

    def _sponsors(self):
        v = self.screen.session.view("club")["sponsors"]
        self.spots_block.set_right(f"{money(v['income'])} a season")
        for r in v["spots"]:
            d = r["deal"]
            self.spots[r["spot"]].set_data(
                {"label": d["name"], "note": r["label"], "value": money(d["fixed"]), "on": True} if d else
                {"label": r["label"], "note": f"Popularity {r['needs']}", "value": "Locked"} if r["needs"] else
                {"label": r["label"], "note": f"About {money(r['worth'])}", "value": "Free  ›", "ready": True})
        career = self.screen.career
        self.ground_view.set_club(career.clubs[career.user_club], dressing.centre_logo(career))

    def _open_spot(self, spot):
        row = next(r for r in self.screen.session.view("club")["sponsors"]["spots"] if r["spot"] == spot)
        if row["deal"] and row["pitch"]:
            self._place_logo(spot)
        elif row["deal"]:
            self.screen.say(self._terms(row["deal"]))
        elif row["needs"]:
            self.screen.say(f"Popularity {row['needs']} needed")
        else:
            self._choose_sponsor(row)

    def _choose_sponsor(self, row):
        offers = self.screen.session.view("offers", spot=row["spot"])
        content = transparent(QWidget(), "sponsorOffers")
        cv = QVBoxLayout(content)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(10)
        for o in offers:
            line = QHBoxLayout()
            line.setSpacing(16)
            line.addWidget(brand_label(o["name"]))
            words = QVBoxLayout()
            words.setSpacing(2)
            words.addWidget(eyebrow_label(o["name"].upper(), color=FG_PRIMARY, size=14))
            words.addWidget(Note(self._terms(o), color=FG_SECONDARY))
            line.addLayout(words, stretch=1)
            cv.addLayout(line)

        def signed(kind):
            if kind != "cancel" and self.screen.act("sponsor", spot=row["spot"], kind=kind).get("ok") and row["pitch"]:
                self._place_logo(row["spot"])
        ConfirmDialog(self.screen, row["label"], "",
                      [("LATER", "neutral", "cancel")] + [(o["name"].split()[0].upper(), "neutral", o["kind"])
                                                          for o in offers], signed, content=content, width=680)

    def _place_logo(self, spot):
        career = self.screen.career
        PlaceDialog(self.screen, career.clubs[career.user_club], spot,
                    lambda p: self.screen.act("place_logo", spot=spot, **p), dressing.centre_logo(career))
