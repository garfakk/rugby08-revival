"""
app/career — Career mode: a club (and/or a national team) managed over
many seasons, above the tournament engine.

A season is a list of tournament.Tournament objects (the league, then the
internationals) that share ONE player store (t.players is career.players),
played in date order by calendar.py. Everything career-only lives in the
"career" component of players and in Career.data; reactions to matches go
through the tournament event bus (features.py). No Qt here: screens are in
screens/career/.

Saves: <user_data>/career/<id>/ (config.directory_career_saves). The data
pack is only read: after day one the career owns its world.
"""
import os


def saves_directory() -> str:
    from shared.config import config
    d = getattr(config, "directory_career_saves", "") or ""
    if not d:
        from shared.app_paths import user_data_directory
        d = os.path.join(user_data_directory(), "career")
    return d
