"""Seasons are written "2023-2024" everywhere, all as wide as each other."""
import re
from pathlib import Path

import pytest

from app.season import full_seasons, season_label
from app.tournament.model import Tournament

SRC = Path(__file__).resolve().parents[2] / "src/frontend"


def test_label_and_older_names():
    assert season_label("2024") == "2023-2024"
    assert season_label("2000") == "1999-2000"
    assert full_seasons("Champions Cup 2023-24") == "Champions Cup 2023-2024"
    assert full_seasons("Heineken Cup 1999-00") == "Heineken Cup 1999-2000"
    for same in ("World Cup 2023", "Top 14 2023-2024", "2024-05-12", "won 2010-12", "", None):
        assert full_seasons(same) == same


def test_older_tournament_save_is_shown_in_full():
    assert Tournament.from_dict({"id": "x", "template_id": "x", "season": "2024", "seed": 1,
                                  "name": "Champions Cup 2023-24"}).name == "Champions Cup 2023-2024"


def test_no_screen_shortens_a_season():
    short = re.compile(r"- 1\}-\{[^}]*-2:")
    assert not [p.name for p in SRC.rglob("*.py") if short.search(p.read_text(encoding="utf-8"))]


@pytest.mark.parametrize("path", sorted((SRC / "ui/fonts").glob("*.ttf")), ids=lambda p: p.stem)
def test_digits_have_one_width(path):
    from PIL import ImageFont
    font = ImageFont.truetype(str(path), 200)
    assert len({font.getlength(d) for d in "0123456789"}) == 1
