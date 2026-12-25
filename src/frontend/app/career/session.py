"""
career/session.py — What the career screens drive: one open career, saved
at every step, with the last match undoable and the game in between.

  s = CareerSession.new(ds, setup)      (or CareerSession.load(cid, ds))
  s.advance()                           weeks go by, AI matches are played,
                                        until one of yours is due
  t, f = s.due()
  cfg, repairs = s.begin_game(t, f)     -> app.state.MatchConfig for the game
  s.finish_game(t, f, game_result)      (or s.simulate(t, f), s.enter_score(...))
  s.view("home") / s.act("hire", ...)   the screens' data and actions (api.py)

Playing in the game: begin_game() saves first and leaves a "prematch"
snapshot, so a crash in the game resumes with the match still to play.
"""
import json
import os
import shutil
from datetime import timedelta

from app.tournament import bridge, engine, trophy
from app.tournament.session import TournamentSession

from shared.log import get_logger

from . import (api, calendar, dressing, features, ground, looks, players, scoreline, sponsors, staff,  # noqa: F401 (looks registers)
               tuning, world)

log = get_logger(__name__)
from .model import CAREERS, Career


class CareerSession:
    def __init__(self, career: Career):
        self.career = career
        self._ready()

    def _ready(self):
        """What a career needs around it; a save made before the staff and
        the stands gets them here."""
        features.rebuild_duty(self.career)
        staff.ensure(self.career)
        ground.true_seats(self.career)
        ground.ensure(self.career)
        sponsors.ensure(self.career)

    # ── lifecycle ──
    @classmethod
    def new(cls, ds, setup, seed=None):
        if setup.get("mode") == "world_league":
            from . import worldleague
            c = worldleague.create(ds, setup, tuning.DEFAULTS, seed=seed)
        else:
            c = world.create(ds, setup, tuning.DEFAULTS, seed=seed)
        s = cls(c)
        s.save()
        return s

    @classmethod
    def load(cls, cid, ds):
        CAREERS.pop(cid, None)            # always the file's state
        return cls(Career.load(cid, ds))

    @staticmethod
    def list_saves():
        return Career.list_saves()

    @staticmethod
    def delete(cid):
        Career.delete(cid)

    def close(self):
        CAREERS.pop(self.career.id, None)

    def save(self):
        self.career.save()

    @property
    def id(self):
        return self.career.id

    # ── snapshots (undo the last match; the pre-match crash marker) ──
    def _snap(self, kind):
        return os.path.join(Career.directory(self.id), f"{kind}.json")

    def snapshot(self, kind):
        self.save()
        shutil.copyfile(os.path.join(Career.directory(self.id), "career.json"), self._snap(kind))

    def has_snapshot(self, kind) -> bool:
        return os.path.isfile(self._snap(kind))

    def drop_snapshot(self, kind):
        try:
            os.remove(self._snap(kind))
        except OSError:
            pass

    def can_undo_match(self) -> bool:
        return self.has_snapshot("last_match")

    def undo_match(self) -> bool:
        """Back to just before your last match was decided."""
        if not self.can_undo_match():
            return False
        ds = self.career.ds.store
        shutil.copyfile(self._snap("last_match"), os.path.join(Career.directory(self.id), "career.json"))
        for kind in ("last_match", "prematch"):
            self.drop_snapshot(kind)
        self.close()
        self.career = Career.load(self.id, ds)
        self._ready()
        return True

    # ── queries ──
    def due(self):
        """(tournament, fixture) of your match due now, else (None, None):
        only once the calendar has reached its date (advance() plays the
        weeks before it: recovery, wages, the market...)."""
        t, f = calendar.due_human(self.career)
        if f is None:
            return None, None
        d = calendar._fdate(f)
        if d is not None and d > self.career.today + timedelta(days=1):
            return None, None
        return t, f

    def next_match(self):
        t, f = self.due()
        return (t, f) if f is not None else calendar.human_fixture(self.career)

    def season_over(self) -> bool:
        return calendar.season_over(self.career)

    def view(self, name, **kw):
        with self.career.lock:
            with players.remembering():          # a view only reads
                return api.VIEWS[name](self.career, **kw)

    def act(self, name, **kw) -> dict:
        return api.act(self.career, name, kw)

    # ── moving on ──
    def advance(self) -> dict:
        """Weeks pass and AI matches are played until one of yours is due."""
        r = calendar.advance(self.career)
        self.save()
        return r

    def advance_week(self) -> dict:
        r = calendar.advance_week(self.career)
        self.save()
        return r

    def simulate_season(self) -> dict:
        self.snapshot("last_match")
        sponsors.sign_all(self.career)
        r = calendar.advance(self.career, include_human=True)
        self.save()
        return r

    def next_season(self) -> dict:
        return self.act("next_season")

    # ── your match ──
    def simulate(self, t, f):
        self.snapshot("last_match")
        calendar.simulate_fixture(self.career, t, f)
        calendar.finish_day(self.career, t)
        self.save()
        return f.result

    def draft(self, t, f, home_points, away_points) -> dict:
        """A plausible match sheet for a typed score (editable)."""
        return api.a_draft(self.career, f.id, home_points, away_points)

    def enter_score(self, t, f, home_events, away_events, winner=None):
        self.snapshot("last_match")
        calendar.record_manual(self.career, t, f, home_events, away_events, winner)
        calendar.finish_day(self.career, t)
        self.save()
        return f.result

    def begin_game(self, t, f):
        """Ready to play `f` in the game: (MatchConfig, repairs). The match
        day's attendance, pitch and crowd are set now (calendar.pre_match)."""
        career = self.career
        trophy.decider_prelude(t, f, lambda tt, ff: calendar.simulate_fixture(career, tt, ff))
        info = calendar.pre_match(career, t, f)
        repairs = engine.prepare_fixture(t, f)
        self.snapshot("last_match")
        self.snapshot("prematch")
        cfg = bridge.to_match_config(career.ds.store, t, f)
        for slot in (cfg.home, cfg.away):
            slot.age_season = str(career.season)      # kits may be an older season's
        apply_match_day(cfg, info)
        # the home club's sponsors on the boards, pitch and pads (players'
        # looks come through the tournament look modifier, looks.py)
        try:
            self._dressed = dressing.prepare(career, f, cfg)
        except Exception:                      # never stop a match for a decoration
            log.exception("career: sponsor dressing failed")
            self._dressed = None
        if career.mode == "world_league":
            # the stock game's World League pads and trophies
            from . import worldleague
            worldleague.dress(cfg, t, info)
        from shared.user_prefs import user_prefs
        if user_prefs.wind_mode == "advanced" and cfg.wind_power is None:
            from app.game_data import random_wind
            cfg.wind_power, cfg.wind_dir_deg = random_wind(engine.fixture_rng(t, f, "wind"))
        return cfg, repairs

    def wear_kits(self, t, f, cfg):
        """The kits are picked: what is worn under them follows."""
        try:
            looks.wear_kits(self.career, t, f, cfg)
        except Exception:                      # never stop a match for a decoration
            log.exception("career: baselayer colours failed")

    def finish_match_data(self, match_data):
        """What the career changes in the built match (after build_match_data)."""
        if match_data and getattr(self, "_dressed", None):
            try:
                dressing.paint_pitch(self._dressed, match_data)
            except Exception:                  # never stop a match for a decoration
                log.exception("career: pitch logos failed")
        return match_data

    def finish_game(self, t, f, game_result: dict):
        """The game's result recorded (the rest of the match day simulated)."""
        result = bridge.from_game_result(t, f, game_result, engine.fixture_rng(t, f, "game"))
        return self._record(t, f, result)

    def prepare(self, t, f):
        """Selections and match day ready without playing (the result form)."""
        engine.simulate_earlier(t)
        calendar.pre_match(self.career, t, f)
        engine.prepare_fixture(t, f)
        self.save()

    def enter_result(self, t, f, result):
        """A MatchResult typed in (screens.tournament.manual_result)."""
        self.snapshot("last_match")
        return self._record(t, f, result)

    def team_session(self, t):
        """A TournamentSession on one of the career's tournaments, saving the
        career: what the tournament squad screen edits lineups through."""
        return TeamSession(self, t)

    def forfeit(self, t, f, losing_team):
        return self._record(t, f, bridge.forfeit_result(t, f, losing_team))

    def abandon_game(self):
        """Back from the pre-match screen: nothing was decided."""
        features.CURRENT.clear()
        self.drop_snapshot("prematch")

    def _record(self, t, f, result):
        career = self.career
        features.CURRENT[t.id] = f
        engine.record_result(t, f, result)
        calendar.post_match(career, t, f)
        calendar.finish_day(career, t)
        self.drop_snapshot("prematch")
        self.save()
        return result


class TeamSession(TournamentSession):
    """The tournament screens' session API on a career tournament; saving
    saves the career (never a tournament save of its own)."""

    def __init__(self, career_session, t):
        super().__init__(t, career_session.career.ds.store)
        self._career_session = career_session

    def save(self):
        self._career_session.save()


def apply_match_day(cfg, info):
    """The career's match day on the game's match: crowd size from the
    attendance, the pitch texture of the pitch's condition."""
    if not info:
        return
    if info.get("fill"):
        cfg.crowd_fill, cfg.crowd_fans = info["fill"], info.get("fans")
    if info.get("texture"):
        cfg.pitch_texture = info["texture"]


def summary_of(path):
    """The save list entry of a career.json (for screens)."""
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)["data"]
