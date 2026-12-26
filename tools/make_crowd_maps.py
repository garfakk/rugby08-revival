"""Draws src/assets/crowd/<md5>.png: who sits where in the game's two sets of
crowd pictures (backend/crowd_fans.py draw_map), so a match only paints.

    python tools/make_crowd_maps.py scene.big [scene.big ...]
"""
import hashlib
import os
import sys

import numpy as np
from PIL import Image

sys.path[:0] = [os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")]
from backend import crowd_fans                                                  # noqa: E402
from shared.app_paths import assets_directory                                   # noqa: E402
from shared.omodel.bigfile import BigArchive                                    # noqa: E402
from shared.omodel.fshlib import Fsh                                            # noqa: E402

folder = os.path.join(assets_directory(), "crowd")
os.makedirs(folder, exist_ok=True)
for path in sys.argv[1:]:
    archive = BigArchive.open(path)
    blob = archive.read(archive.find("Crowd.fsh"))
    pictures = {e.name: np.array(e.decode()) for e in Fsh(blob).entries}
    out = os.path.join(folder, hashlib.md5(blob).hexdigest()[:8] + ".png")
    Image.fromarray(crowd_fans.draw_map(pictures), "RGB").save(out, optimize=True)
    print(out, os.path.getsize(out) // 1024, "KB")
