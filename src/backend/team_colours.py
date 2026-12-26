"""The two teams' colours in a match: the game's minimap and scoreboard.

The game reads a colour per team in xml/config/teaminfo.xml (HomeColour, and
AwayColour for one side when it finds them too close). Every match of the mod
is played in the same two stock slots, so a loose copy next to the exe gives
those slots this match's colours, already told apart: both attributes hold
the same one. The crowd wears them too (backend/crowd.py).
"""
import re

TEAM_INFO = "xml/config/teaminfo.xml"
CLEAR = 38          # CIELAB distance two teams are told apart from


def _lab(rgb):
    c = [v / 255 for v in rgb]
    c = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
    x = (0.4124 * c[0] + 0.3576 * c[1] + 0.1805 * c[2]) / 0.9505
    y = 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    z = (0.0193 * c[0] + 0.1192 * c[1] + 0.9505 * c[2]) / 1.089
    x, y, z = (v ** (1 / 3) if v > 0.008856 else 7.787 * v + 16 / 116 for v in (x, y, z))
    return 116 * y - 16, 500 * (x - y), 200 * (y - z)


def distance(a, b) -> float:
    return sum((p - q) ** 2 for p, q in zip(_lab(a), _lab(b))) ** 0.5


def plain(rgb) -> bool:
    """White, black or grey."""
    _l, a, b = _lab(rgb)
    return (a * a + b * b) ** 0.5 < 12


def told_apart(home, away):
    """(home, away) colours of the match, from each team's [main, second]:
    the main ones, else the visitors' second, else the home side's; the
    furthest apart when none is clear."""
    pairs = [(h, a) for h in home[:2] for a in away[:2]]
    if len(home) > 1 and len(away) > 1:
        pairs = [(home[0], away[0]), (home[0], away[1]), (home[1], away[0]), (home[1], away[1])]
    for pair in pairs:
        if distance(*pair) >= CLEAR:
            return pair
    return max(pairs, key=lambda p: distance(*p))


def set_team_info(xml, colours):
    """teaminfo.xml bytes with the colours {slot index: (r, g, b)}."""
    def paint(m):
        rgb = colours.get(int(m.group(1)))
        if rgb is None:
            return m.group(0)
        value = ",".join(str(int(c)) for c in rgb).encode() + b",255"
        return re.sub(rb'((?:Home|Away)Colour=")[^"]*(")', lambda k: k.group(1) + value + k.group(2), m.group(0))
    return re.sub(rb'<team Index="(\d+)"[^>]*>', paint, xml)
