"""
make_shirt23.py — add shirt 23 to the back sheets of the data pack
==================================================================
Usage: python tools/make_shirt23.py [--force] [--check FOLDER] [sheet or folder ...]

A sheet holds shirts 1 to 22 in 4 columns; the 23 goes in the free cell after
them (the sheet keeps its size). Sheets that already have it are left alone
unless --force. --check writes nothing in the data: it saves the 23s in FOLDER
to be looked at.
"""
import argparse
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src")]

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from shared import shirt23  # noqa: E402

COLUMNS = 4
TEAMS = ROOT / "data" / "teams"

# Kits whose numbers can't be told from the shirt without help.
# twin: a kit with the same digits on a plainer shirt; rows, solid: see shirt23
HINTS = {
    "Brumbies/kits_2024/away": {"twin": "Brumbies/kits_2024/home"},
    "Paris/kits_2022/home": {"twin": "Paris/kits_2022/away"},
    "Stormers/kits_2024/away": {"twin": "Stormers/kits_2024/home"},
    "Penarol/kits_2026/home": {"twin": "Penarol/kits_2026/away"},
    "Lions/kits_2023/home": {"rows": True},
    "Waratahs/kits_2010/away": {"twin": "Waratahs/kits_2010/home", "rows": True},
    "Chiefs/kits_2024/home": {"rows": True},
    "Brumbies/kits_2022/home": {"rows": True},
    "Scotland/kits_2010/home": {"rows": True},
    "Scotland/kits_2010/away": {"rows": True},
    "Harlequins/kits_2027/home": {"twin": "Harlequins/kits_2027/away"},
}
# (shirt the 3 comes from, box around it, move to its place on 22)
SPLICES = {
    "Rebels/kits_2018/home": (13, (123, 84, 178, 184), (6, 0)),
    "Cardiff/kits_2018/away": (13, (122, 64, 178, 168), (7, 0)),
    "Montpellier/kits_2017/home": (13, (118, 82, 172, 180), (13, 0)),
    "Racing_92/kits_2018_2/away": (13, (122, 84, 177, 176), (4, 0)),
    "Rebels/kits_2019/home": (13, (120, 77, 173, 148), (8, 0)),
    "Pau/kits_2018_2/away": (13, (131, 66, 184, 144), (0, 0)),
    "Toulon/kits_2018_2/away": (13, (128, 76, 186, 144), (0, 0)),
    "Argentina/kits_2013/home": (13, (237, 76, 330, 245), (22, 0)),
    "Lions/kits_2019/home": (13, (241, 165, 358, 331), (18, 0)),
    "Lions/kits_2019/away": (13, (121, 80, 182, 166), (7, 0)),
    "Tarucas/kits_2026/home": (13, (229, 178, 318, 345), (27, 0)),
    "Samoa/kits_2020/home": (13, (124, 60, 188, 158), (10, 0)),
    "Racing_92/kits_2022/home": (13, (127, 110, 166, 177), (6, 0)),
    "Reds/kits_2024/away": (13, (239, 170, 352, 352), (16, 0)),
    "CASI/kits_2026/away": (3, (199, 177, 315, 331), (58, -5)),
    "Fiji/kits_2022/home": (13, (121, 92, 172, 169), (9, 0)),
    "Fiji/kits_2022/away": (13, (121, 92, 172, 169), (9, 0)),
}


def cells(sheet):
    w = sheet.width // COLUMNS
    h = round(sheet.height * COLUMNS / 24)
    return [(i % COLUMNS * w, i // COLUMNS * h, i % COLUMNS * w + w, i // COLUMNS * h + h) for i in range(24)]


def load(path):
    with Image.open(path) as im:
        im.load()
        return im.copy()


def frames(path):
    sheet = load(path)
    return [sheet.crop(c) for c in cells(sheet)[:22]]


def kit_name(path):
    path = Path(path)
    return "/".join(path.parts[-3:-1]) + "/" + path.name.replace("_back.webp", "")


def make(path):
    name = kit_name(path)
    backs = frames(path)
    if name in SPLICES:
        return shirt23.splice(backs, *SPLICES[name])
    hints = dict(HINTS.get(name, {}))
    if "twin" in hints:
        hints["twin"] = frames(TEAMS / (hints["twin"] + "_back.webp"))
    return shirt23.compose(backs, **hints)


def has_23(sheet):
    cell = np.asarray(sheet.crop(cells(sheet)[22]).convert("RGBA"))
    return bool(cell[..., 3].any() and np.ptp(cell[..., :3].reshape(-1, 3), axis=0).max() > 8)


def run(job):
    path, force, check = job
    try:
        sheet = load(path)
        if has_23(sheet) and not force:
            return path, "has it"
        back = make(path)
        if check:
            back.convert("RGB").save(Path(check) / (kit_name(path).replace("/", "__") + ".png"))
            return path, "checked"
        before = [np.asarray(sheet.crop(c)) for c in cells(sheet)[:22]]
        sheet.paste(back, cells(sheet)[22][:2])
        temp = Path(str(path) + ".tmp")
        for method in (4, 6) if sheet.width < 2000 else (6,):      # 6 is slow but the smallest
            sheet.save(temp, "WEBP", lossless=True, quality=100, method=method, exact=True)
            if temp.stat().st_size < path.stat().st_size * 1.04 + 2000:
                break
        after = load(temp)
        same = after.mode == sheet.mode and all(
            np.array_equal(a, np.asarray(after.crop(c))) for a, c in zip(before, cells(after)))
        if not same:
            temp.unlink()
            return path, "FAILED: the other shirts would change"
        os.replace(temp, path)
        return path, "added"
    except Exception as e:
        return path, f"FAILED: {e}"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="*", type=Path, help="default: every kit in data/teams")
    ap.add_argument("--force", action="store_true", help="redo the sheets that have a 23")
    ap.add_argument("--check", metavar="FOLDER", help="save the 23s there, change nothing")
    ap.add_argument("--jobs", type=int, default=4)
    args = ap.parse_args()
    if args.check:
        Path(args.check).mkdir(parents=True, exist_ok=True)
    sheets = []
    for path in args.paths or [TEAMS]:
        sheets += [path] if path.is_file() else sorted(path.rglob("*_back.webp"))
    with ProcessPoolExecutor(args.jobs) as pool:
        results = list(pool.map(run, [(p, args.force, args.check) for p in sheets], chunksize=4))
    for path, what in results:
        if what.startswith("FAILED"):
            print(path, what)
    counts = {}
    for _path, what in results:
        key = what.split(":")[0]
        counts[key] = counts.get(key, 0) + 1
    print(counts)
    return any(what.startswith("FAILED") for _p, what in results)


if __name__ == "__main__":
    sys.exit(main())
