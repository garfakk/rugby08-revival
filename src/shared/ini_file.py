"""shared/ini_file.py — reading and writing the user's .ini files safely.

config.ini is written by the Windows installer in the PC's own code page (an
accent in the install folder: C:\\Users\\Rémy), or by hand in UTF-8; older
versions wrote user_prefs.ini in the code page too. A file that can't be read
must never stop the program.
"""
import configparser
import locale
import os

from shared.log import get_logger

log = get_logger(__name__)


def decode(data):
    """The text of an .ini: UTF-8, else the PC's code page, else cp1252."""
    for encoding in ("utf-8-sig", locale.getpreferredencoding(False), "cp1252"):
        try:
            return data.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("cp1252", "replace")


def read(path, **options):
    """A ConfigParser with the file at `path`; empty when it is missing or damaged."""
    options.setdefault("strict", False)          # duplicate keys: last wins
    cp = configparser.ConfigParser(**options)
    try:
        with open(path, "rb") as fh:
            cp.read_string(decode(fh.read()), path)
    except FileNotFoundError:
        pass
    except (OSError, configparser.Error) as e:
        log.warning(f"cannot read {path}: {e}")
        cp = configparser.ConfigParser(**options)
    return cp


def write(path, cp):
    """Write `cp` at once: a crash meanwhile leaves the file as it was."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        cp.write(fh)
    os.replace(tmp, path)
