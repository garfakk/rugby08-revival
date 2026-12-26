"""app/season.py — season display formatting

The mod's data stores a season as a single year ("2024"), the year the
season ENDS in. Everywhere that year is shown to the user it's written as
the "x-y" range it actually covers (y=stored year, x=y-1) — "2024" reads as
"2023-2024". The stored key itself never changes; only display text runs
through this.
"""
import re


def season_label(season) -> str:
    """"2024" -> "2023-2024". Anything that isn't a plain year passes
    through unchanged (blank seasons, "—" placeholders, etc.)."""
    if not season:
        return season
    try:
        year = int(str(season))
    except ValueError:
        return str(season)
    return f"{year - 1}-{year}"


def is_season_label(text) -> bool:
    return bool(re.fullmatch(r"\d{4}-\d{4}", str(text or "")))


def full_seasons(text):
    """"Champions Cup 2023-24" -> "Champions Cup 2023-2024": names kept in
    older saves were written the short way."""
    def full(m):
        year = int(m[1])
        return f"{year}-{year + 1}" if int(m[2]) == (year + 1) % 100 else m[0]
    return re.sub(r"\b((?:19|20)\d\d)-(\d\d)\b(?!-)", full, text) if isinstance(text, str) else text


def nearest_season(seasons, wanted):
    """The season of `seasons` (stored years, as text) closest to `wanted`;
    on a tie the newer one. `wanted` itself when it is there, "" when
    `seasons` is empty."""
    have = sorted(str(s) for s in seasons)
    if not have:
        return ""
    wanted = str(wanted or "")
    if wanted in have:
        return wanted
    try:
        target = int(wanted)
    except ValueError:
        return have[-1]
    return min(have, key=lambda s: (abs(int(s) - target), -int(s)))
