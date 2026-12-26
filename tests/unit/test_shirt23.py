"""shared/shirt23.py: the 23 made from a kit's other 22 backs, and the places
that use it (kit_files for a kit of 22, tools/make_shirt23.py for the data)."""
import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from shared import kit_files as KF
from shared import shirt23


def _font(size):
    from pathlib import Path
    files = sorted(Path(__file__).resolve().parents[2].joinpath("src/assets").rglob("*Bold*.ttf"))
    if not files:
        pytest.skip("no bundled font")
    return ImageFont.truetype(str(files[0]), size)


def _back(n, shirt, ink, size=256):
    im = Image.new("RGB", (size, size), shirt)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 20, size, 40), fill=(200, 30, 30))          # a stripe and a "sponsor"
    d.rectangle((90, 210, 160, 225), fill=(240, 200, 0))
    font = _font(100)
    text = str(n)
    # as the kits do: digits side by side, centred
    wide = [d.textbbox((0, 0), c, font=font)[2] for c in text]
    x = (size - sum(wide) - 6 * (len(text) - 1)) // 2
    for c, w in zip(text, wide):
        d.text((x, 70), c, font=font, fill=ink)
        x += w + 6
    return im


@pytest.fixture(params=[((20, 40, 90), (255, 255, 255)), ((235, 235, 235), (10, 10, 10))])
def backs(request):
    return [_back(n, *request.param) for n in range(1, 24)]


def test_the_23_is_the_kits_own(backs):
    made = np.asarray(shirt23.compose(backs[:22])).astype(int)
    want = np.asarray(backs[22]).astype(int)
    ink = (np.abs(want - np.asarray(backs[21])).max(axis=2) > 60).sum()
    assert (np.abs(made - want).max(axis=2) > 60).sum() < 0.05 * ink


def test_nothing_but_the_number_changes(backs):
    made, last = np.asarray(shirt23.compose(backs[:22])), np.asarray(backs[21])
    assert np.array_equal(made[:60], last[:60]) and np.array_equal(made[200:], last[200:])


def test_a_kit_without_numbers_is_refused():
    with pytest.raises(ValueError):
        shirt23.compose([Image.new("RGB", (128, 128), (9, 9, 9))] * 22)


def test_a_sheet_of_22_gets_its_23(tmp_path, backs):
    path = str(tmp_path / "home_back.webp")
    KF.write_strip(backs[:22], path)
    assert len(KF.strip_frames(path)) == 22
    made = np.asarray(Image.open(KF.back_file(path, 23)).convert("RGB"))
    assert np.array_equal(made, np.asarray(shirt23.compose(backs[:22])))


def test_a_sheet_of_23_keeps_its_own(tmp_path, backs):
    path = str(tmp_path / "home_back.webp")
    KF.write_strip(backs, path)
    assert np.array_equal(np.asarray(Image.open(KF.back_file(path, 23)).convert("RGB")), np.asarray(backs[22]))
