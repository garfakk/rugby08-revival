"""Build one career home match into a COPY of the game folder, to look at the
career's dressing in the real game: Bath (Premiership 2024) at home, with
sponsors on the boards, pitch logo and pads, everyone in baselayers and
gloves, straps on three starters. Never touches the real install.

  R08H_GAME_DIR=<game copy> .venv/bin/python tools/career_ingame_match.py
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
from app.career import looks, tuning, world
from app.career.session import CareerSession
from app.match_data_builder import build_match_data
from backend.start_match import start_match
ds = DataStore()
setup = {"name": "ig", "role": "club", "league": "premiership@2024", "club": "10105", "nation": None,
         "internationals": [], "squads": "real", "preset": "standard"}
s = CareerSession(world.create(ds, setup, tuning.DEFAULTS, seed=3))
c = s.career
c.clubs[c.user_club]["sponsors"] = [{"name": "Volta Energy", "slot": "boards", "fixed": 300},
                                     {"name": "Ember Coffee", "slot": "pitch_logo", "fixed": 200},
                                     {"name": "Tidal Beer", "slot": "pads", "fixed": 100},
                                     {"name": "Crestline Bank", "slot": "shirt", "fixed": 900}]
while True:
    t, f = s.due()
    if f is None:
        s.advance(); continue
    if f.home == c.user_club:
        break
    s.simulate(t, f)
# force a cold look so it is visible: everyone in baselayers + gloves; straps on three starters
real = looks._forecast
def cold(career, t, fx):
    fc = dict(real(career, t, fx)); fc.update(baselayers=5.0, gloves=5.0, temp=1, roof_closed=False); return fc
looks._forecast = cold
sel = t.teams[c.user_club].selection["players"]
for i, (part, side) in zip((10, 11, 14), (("knee", "left"), ("above_knee", "right"), ("arm", "left"))):
    c.cc(sel[i])["look"] = {"straps": [{"part": part, "side": side, "matches_left": 2, "why": "test"}]}
cfg, _ = s.begin_game(t, f)
cfg.controllers = {}
cfg.halftime_length = "2m"
md = s.finish_match_data(build_match_data(ds, cfg))
info = {"fixture": f"{t.team_name(f.home)} v {t.team_name(f.away)} {f.date}", "stadium": md.get("stadium"),
        "adboards": md["adboards"], "pads": md["pads"], "pitch_logos": md["pitch_logos"],
        "bath_layers": {p["name"]: p.get("skin_overlay") for p in md["team_A"]["players"][:16]},
        "gloves": [p["name"] for p in md["team_A"]["players"] if p.get("gloves")]}
print(json.dumps(info, indent=1))
print("START", start_match(md, start_R08=False))
