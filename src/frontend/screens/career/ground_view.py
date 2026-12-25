"""
screens/career/ground_view.py — your ground in 3D as the match shows it
(boards, pads, logos, posts, grass), with what you can change beside it.
"""
import os

import numpy as np
from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from app import competition_branding
from app.career import balls, dressing, ground, sponsors
from shared.log import get_logger
from ui.ball_view import BallView
from ui.editor_kit import ChoiceField, ConfirmDialog, Note
from ui.stadium_view import VIEW_LABELS, VIEWS, StadiumView
from ui.theme import FG_SECONDARY

from screens.tournament.common import transparent

log = get_logger(__name__)
GRASS = {"": "Normal", "plain": "No stripes", "bold": "Bold stripes"}
ADS = {"static": "Static", "scrolling": "Scrolling"}


class GroundDialog(ConfirmDialog):
    """The ground in 3D; a change shows at once and is kept."""

    def __init__(self, screen):
        self.career, self.session = screen.career, screen.session
        self.club = self.career.clubs[self.career.user_club]
        self.info = self.career.ds.stadiums.get(str(self.club.get("stadium_id"))) or {}
        self.scene = None
        width = min(1160, screen.width() - 60)
        content = transparent(QWidget(), "groundLook")
        h = QHBoxLayout(content)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(18)
        self.stadium = StadiumView()
        self.stadium.setFixedSize(width - 52 - 18 - 300, min(480, screen.height() - 230))
        h.addWidget(self.stadium)
        side = QVBoxLayout()
        side.setSpacing(6)
        look = self.session.view("ground_look")
        self.fields = {}
        self._field("view", "camera", list(VIEW_LABELS), VIEW_LABELS, "broadcast", self._camera)
        self._field("posts", "posts", ["", *look["open"]],
                    {"": "Normal", **{k: x["label"] for k, x in ground.POSTS.items()}}, look["posts"], self._posts)
        self._field("grass", "grass", list(GRASS), GRASS, look["grass"], self._grass)
        if look["led"]:
            self._field("ads", "ads", list(ADS), ADS, look["ads"],
                        lambda v: self.session.act("ads", mode=v))
        self._field("ball", "ball", ["", *look["open_balls"]],
                    {"": "Normal", **{k: x["label"] for k, x in balls.BALLS.items()}}, look["ball"], self._ball)
        for f in self.fields.values():
            side.addWidget(f)
        for name, nxt in (("posts", look["next"]), ("ball", look["next_ball"])):
            if nxt:
                label, what, n = nxt
                need = f"popularity {n}" if what == "popularity" else f"{n} title{'s' if n > 1 else ''}"
                side.addWidget(Note(f"Next {name}: {label}, {need}", color=FG_SECONDARY))
        self.ball = BallView()
        self.ball.setMinimumHeight(90)
        side.addWidget(self.ball, stretch=1)
        h.addLayout(side, stretch=1)
        super().__init__(screen, self.info.get("name") or "Ground", "", [("DONE", "primary", "cancel")],
                         lambda _r: screen.refresh(), content=content, width=width)
        self._show_ball()
        QTimer.singleShot(20, self._load)

    def _field(self, key, label, options, names, value, on_change):
        f = ChoiceField(label, options, display=lambda v: names.get(v, v), allow_blank="" in options,
                        blank_label=names.get("", ""))
        f.options = [o for o in options if o]
        f.label_width = 100
        f.set_value(value)
        f.edited.connect(on_change)
        self.fields[key] = f

    def _camera(self, name):
        self.stadium.set_view(name)
        if name in ("broadcast", "aerial"):      # from the side the logos and numbers read
            r = self.stadium.renderer
            _yaw, r.pitch, r.dist, (x, y, z) = VIEWS[name]
            r.yaw, r.target = 90.0, np.array((-x, y, z), dtype=np.float32)
            r.fit_camera()
            self.stadium.render_now()

    def _posts(self, value):
        self.session.act("ground_look", posts=value or "")
        self._dress()

    def _grass(self, value):
        self.session.act("ground_look", grass=value or "")
        self._mow()

    def _ball(self, value):
        self.session.act("ground_look", ball=value or "")
        self._show_ball()

    def _show_ball(self):
        league = self.career.league.template if self.career.league else {}
        tid, info = competition_branding.resolve(self.career.ds, league.get("branding") or "")
        choice = {"team_id": tid, "path": (info or {}).get("ball", "")}
        folder = os.path.join(os.path.dirname(dressing.match_folder(self.career)), "ball_view")
        try:
            made = balls.make(self.career, self.club, folder, choice)
            files = [made.replace("%", str(i)) for i in (1, 2)] if made else \
                balls.competition_files(self.career.ds, choice)
            self.ball.show_paths(files)
        except Exception:                       # a broken picture must not break the view
            log.exception("career ball view")

    # ── the scene ────────────────────────────────────────────────────────
    def _load(self):
        from backend import stadium_scene
        self.stadium.set_message("Loading…")
        self.stadium.repaint()
        try:
            envs = stadium_scene.environments(self.info)
            self.env = "day" if "day" in envs else envs[0] if envs else ""
            self.path = stadium_scene.pack_path(self.info, self.env) if self.env else None
            self.scene = stadium_scene.load(self.path) if self.path else None
        except Exception:
            log.exception("career ground scene")
        if self.scene is None:
            self.stadium.set_message("No 3D view: check the game folder in Settings.")
            return
        self.stadium.set_message("")
        self.stadium.set_scene(self.scene)
        self.stadium.set_environment(self.env)
        self._turf()
        self._dress()
        self._mow()
        self._camera(self.fields["view"].value())

    def _turf(self):
        """The grass the ground is played on."""
        from app.career import club as C
        from backend import pitches
        name = "Mod_08_hybrid_d" if C.surface(self.club) == "hybrid" else pitches.own_name(self.path)
        try:
            self.stadium.renderer.set_pitch(pitches.scene(name) if name else None)
        except Exception:                       # the scene's plain grass
            log.exception("career ground turf")

    def _dress(self):
        if self.scene is None:
            return
        from PIL import Image

        from app import dressing as D
        from backend import pitch_logos, stadium_scene
        folder = os.path.join(os.path.dirname(dressing.match_folder(self.career)), "ground_view")
        try:
            made = dressing.dress(self.club, folder, D.stadium_default(self.info, "pads"))
            centre = dressing.centre_logo(self.career)
            pictures = {"logb": Image.open(made["sheet"]).convert("RGBA")}
            if centre:
                pictures["loga"] = Image.open(centre).convert("RGBA")
            self.stadium.renderer.set_logos(pitch_logos.quads(sponsors.layout(self.club, bool(centre))), pictures)
            textures = stadium_scene.pads_textures(made["pads"] or D.stadium_default(self.info, "pads") or "",
                                                   made["posts"] or D.stadium_default(self.info, "posts") or "")
            textures.update(stadium_scene.ads_textures(self.scene, made["ads"]))
            self.stadium.set_textures(textures)
        except Exception:                       # a broken picture must not break the view
            log.exception("career ground view")

    def _mow(self):
        if self.scene is None:
            return
        from backend import pitch_stripes
        values = ground.GRASS.get((self.club.get("ground") or {}).get("grass")) or pitch_stripes.read(self.path)
        self.stadium.set_stripes(pitch_stripes.contrast(values) if values else None)
