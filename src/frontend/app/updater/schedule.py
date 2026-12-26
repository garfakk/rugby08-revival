"""
app/updater/schedule.py — looking for an update, and the once-a-day check.

`check_all()` asks GitHub for a newer version of the mod and for newer data,
the two halves of one update (one failing doesn't hide the other), and
remembers when, in user_data/updates/last_check.json; `due()` says whether
the startup check should run again (once per CHECK_EVERY_H, and only with
Settings > Check for updates on).
"""
import json
import os
import time
from dataclasses import dataclass

from . import data, program, releases, sources

CHECK_EVERY_H = 24
STATE_FILE = "last_check.json"


@dataclass
class Result:
    program: object = None          # program.ProgramCheck
    data: object = None             # data.DataCheck
    program_error: str = ""
    data_error: str = ""
    checked_at: float = 0.0

    @property
    def new_program(self):
        return bool(self.program and self.program.available)

    @property
    def new_data(self):
        return bool(self.data and self.data.available)

    @property
    def anything(self):
        return self.new_program or self.new_data

    @property
    def error(self):
        return self.program_error or self.data_error

    @property
    def version(self):
        """What the update is called: the new version, else the new data's."""
        if self.new_program:
            return self.program.release.version
        return self.data.version if self.new_data else ""


def _state_path(updates_dir):
    return os.path.join(updates_dir, STATE_FILE)


def last_checked(updates_dir):
    try:
        with open(_state_path(updates_dir), encoding="utf-8") as fh:
            return float(json.load(fh).get("checked_at") or 0)
    except (OSError, ValueError, AttributeError):
        return 0.0


def due(updates_dir, now=None):
    now = time.time() if now is None else now
    return now - last_checked(updates_dir) >= CHECK_EVERY_H * 3600


def check_all(updates_dir, mod_data, program_version, schema, srcs=None, now=None, self_update=None):
    """`self_update`: this install can install a new program (default:
    program.supported()); the data is then the one for the new version."""
    srcs = srcs or sources.load()
    self_update = program.supported() if self_update is None else self_update
    res = Result(checked_at=time.time() if now is None else now)
    answers = {}

    def fetch(repo):                          # both halves usually share a repository: asked once
        if repo not in answers:
            answers[repo] = releases.fetch(repo)
        return answers[repo]
    try:
        res.program = program.check(srcs["program"], program_version, fetch)
    except Exception as e:                    # network, GitHub, a bad release: say it, go on
        res.program_error = str(e)
    installs = self_update and res.program is not None and res.program.installable
    try:
        res.data = data.check(srcs["data"], mod_data, schema, program_version,
                              target=res.program.release.version if installs else None,
                              versions=srcs["program"] if res.program else None, fetch=fetch)
    except Exception as e:
        res.data_error = str(e)
    try:
        os.makedirs(updates_dir, exist_ok=True)
        with open(_state_path(updates_dir), "w", encoding="utf-8") as fh:
            json.dump({"checked_at": res.checked_at}, fh)
    except OSError:
        pass
    return res
