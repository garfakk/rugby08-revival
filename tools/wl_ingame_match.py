"""Build one World League home match into a COPY of the game folder, to
look at it in the real game: Toulouse (2024) at home in Division 3, the
stock World League pads. Never touches the real install.

  R08H_GAME_DIR=<game copy> .venv/bin/python tools/wl_ingame_match.py
  cd <reR08>/.wt-modrules && R08H_GAME_DIR=<game copy> R08H_SANDBOX=<scratch> \
      harness/r08h.py launch --wait-frames 200 ; harness/r08h.py shot x.png ; harness/r08h.py kill
"""
import os, sys, tempfile, json
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GAME = os.environ["R08H_GAME_DIR"]
SCRATCH = tempfile.mkdtemp(prefix="career-ig-")
sys.path[:0] = [os.path.join(ROOT, "src", "frontend"), os.path.join(ROOT, "src")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from shared.config import config
for k, v in (("R08_directory", GAME), ("game_launcher_directory", GAME),
             ("game_launcher_executable_filepath", os.path.join(GAME, "Rugby08.exe")),
             ("R08_data_gob_filepath", os.path.join(GAME, "Data", "data.gob")),
             ("temp_directory", os.path.join(SCRATCH, "tmp")),
             ("directory_career_saves", os.path.join(SCRATCH, "career"))):
    setattr(config, k, v)
os.makedirs(config.temp_directory, exist_ok=True)
assert os.path.realpath(config.game_launcher_directory) == os.path.realpath(GAME)
assert "EA SPORT" not in os.path.realpath(GAME), "use a copy of the game, not the install"
config.embed_game = False
from PyQt5.QtWidgets import QApplication
app = QApplication([])
from app.state import DataStore
from app.career import tuning
from app.career.session import CareerSession
from app.match_data_builder import build_match_data
from backend.start_match import start_match
ds = DataStore()
s = CareerSession.new(ds, {"mode": "world_league", "club": "10101", "start_season": "2024", "preset": "standard"}, seed=3)
c = s.career
while True:
    t, f = s.due()
    if f is None:
        s.advance(); continue
    if f.home == c.user_club:
        break
    s.simulate(t, f)
cfg, _ = s.begin_game(t, f)
cfg.controllers = {}
cfg.halftime_length = "2m"
md = s.finish_match_data(build_match_data(ds, cfg))
print(json.dumps({"fixture": f"{t.team_name(f.home)} v {t.team_name(f.away)} {f.date}", "competition": t.name,
                  "stadium": md.get("stadium"), "pads": md["pads"], "trophy_lift": md.get("trophy_lift"),
                  "environment": cfg.environment}, indent=1, default=str))
print("START", start_match(md, start_R08=False))
