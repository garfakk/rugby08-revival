"""
app/updater/pending.py — the data half of an update that also brings a new
program.

The data of a new version may only suit that version, so it is not applied by
the program being replaced: it waits, downloaded and verified, in the staging
folder, and user_data/updates/pending.json says what it is for. The new
program applies it at its first start (finish()), before reading any data. If
the installer was cancelled the old program starts again, finds itself too
old for it and leaves it alone; the next update reuses the files.
"""
import json
import os

from shared.log import get_logger

from . import data, net, releases

log = get_logger(__name__)
FILE = "pending.json"


def _path(updates_dir):
    return os.path.join(updates_dir, FILE)


def write(updates_dir, the_plan, staging, program_version):
    """`the_plan`'s files wait in `staging` for the program `program_version`."""
    os.makedirs(updates_dir, exist_ok=True)
    tmp = _path(updates_dir) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"program": program_version, "staging": os.path.basename(staging),
                   "manifest": the_plan.manifest}, fh)
    os.replace(tmp, _path(updates_dir))


def clear(updates_dir):
    try:
        os.remove(_path(updates_dir))
    except OSError:
        pass


def finish(updates, program_version):
    """Apply the data waiting for this program, if any. Returns its journal
    entry, None when there was nothing to do. Never raises: on a failure the
    data stays as it was and the next check offers it again."""
    try:
        with open(_path(updates.journal_dir), encoding="utf-8") as fh:
            waiting = json.load(fh)
        manifest, target = waiting["manifest"], str(waiting["program"])
        staging = os.path.join(updates.journal_dir, "staging", os.path.basename(waiting["staging"]))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError) as e:
        log.warning("unreadable pending update: %s", e)
        clear(updates.journal_dir)
        return None
    key = releases.version_key
    if key(program_version) < key(target):
        log.info("data for program %s is waiting, this is %s", target, program_version)
        return None
    clear(updates.journal_dir)                  # one attempt: never a start that fails every time
    root = updates.roots["mod_data"]
    current = data.local_version(root)
    try:
        if current and key(manifest.get("data_version")) <= key(current):
            return None                          # newer data came another way (data installer)
        the_plan = data.plan(manifest, root)
        for path, sha, _size in the_plan.fetch:
            staged = os.path.join(staging, "mod_data", *path.split("/"))
            if not os.path.isfile(staged) or net.sha256_of(staged) != sha:
                raise data.DataUpdateError(f"{path} was not downloaded")
        entry = data.apply(the_plan, staging, updates)
        log.info("data %s installed with program %s", manifest.get("data_version"), program_version)
        return entry
    except Exception as e:
        log.warning("could not finish the update: %s", e)
        return None
