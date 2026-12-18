"""
shared/i18n.py — the program in another language.

The program's texts are written in English; a language file
(assets/i18n/<code>.json) maps them to the language's own:

    {"QUICK MATCH": "MATCH RAPIDE", "Reset {0} to defaults?": "Réinitialiser {0} ?"}

A text with values in it (an f-string in the code) is a pattern: {0}, {1}...
stand where the values go, in any order in the translation. tr() is the
lookup; the Qt layer (frontend/ui/i18n_qt.py) puts it under every text the
screens show, so the code itself keeps its English texts.

tr() never fails: a text the language has no entry for stays English. The
same text in capitals ("QUICK MATCH" for "Quick match") gets the translation
in capitals.

The game's own texts (the menus and match texts of Rugby 08) are another
table, written next to the game at each match: see game_entries() and
backend/game_strings.py.
"""
import json
import os
import re

from shared.app_paths import assets_directory

LANGUAGES = {"en": "English", "fr": "Français", "it": "Italiano", "es": "Español"}
I18N_DIR = os.path.join(assets_directory(), "i18n")

_PLACEHOLDER = re.compile(r"\{(\d+)\}")
# where a text made of several pieces is cut to translate the pieces on their own
_SEPARATORS = re.compile(r"(\s+[·•|—–/]\s+|\s*\n+\s*|\s{3,}|:\s+|;\s+|\.\s+(?=[A-Z])|,\s+|\s+-\s+|\s+\(|\)\s+)")
_CACHE_MAX = 50000


class Catalog:
    """One language's texts."""

    def __init__(self, code="en", entries=None):
        self.code = code
        self.exact = {}
        self.folded = {}
        self.patterns = []          # (literal hint, compiled regex, translation), most specific first
        self.cache = {}
        self.reverse = {}           # translation shown -> the English text
        for key, value in (entries or {}).items():
            self._add(key, value)
        self.patterns.sort(key=lambda p: -len(p[0]))

    def _add(self, key, value):
        if not isinstance(value, str) or not value or value == key:
            return
        if _PLACEHOLDER.search(key):
            parts = _PLACEHOLDER.split(key)
            literal = "".join(parts[0::2])
            if len(re.findall(r"[^\W\d_]", literal)) < 3:
                return
            rx = ""
            for i, part in enumerate(parts):
                if i % 2 == 0:
                    rx += re.escape(part.replace("{{", "{").replace("}}", "}"))
                else:
                    rx += f"(?P<v{part}>.+?)" if f"(?P<v{part}>" not in rx else f"(?P=v{part})"
            try:
                compiled = re.compile(rf"^{rx}$", re.S | re.I)
            except re.error:
                return
            longest = max(parts[0::2], key=len).strip().lower()
            self.patterns.append((longest, compiled, value))
            return
        self.exact[key] = value
        self.folded.setdefault(key.casefold(), value)

    # ── lookup ──
    def _word(self, text):
        """An exact text (any case), None when unknown."""
        hit = self.exact.get(text)
        if hit is not None:
            return hit
        hit = self.folded.get(text.casefold())
        if hit is None:
            return None
        return _same_case(text, hit)

    def _pattern(self, text):
        low = text.lower()
        for hint, rx, value in self.patterns:
            if hint and hint not in low:
                continue
            m = rx.match(text)
            if m is None:
                continue
            values = {k[1:]: self._value(v) for k, v in m.groupdict().items()}
            try:
                out = _PLACEHOLDER.sub(lambda mm: values.get(mm.group(1), mm.group(0)), value)
            except (IndexError, KeyError):
                continue
            return _same_case(text, out)
        return None

    def _value(self, text):
        """A value inside a pattern: translated when it is a known text."""
        if not text or text.isdigit():
            return text
        return self._piece(text) or text

    def _piece(self, text):
        """`text` alone, without cutting it up; None when unknown."""
        core = text.strip()
        if not core:
            return None
        lead = text[:len(text) - len(text.lstrip())]
        trail = text[len(text.rstrip()):]
        hit = self._word(core)
        if hit is None:
            # "Name:" / "Name…" / "(Name)" with the key written without the marks
            m = re.match(r"^([\s(\[«\"“]*)(.*?)([\s:.…!?)\]»\"”*]*)$", core, re.S)
            if m and m.group(2) and (m.group(1) or m.group(3)):
                inner = self._word(m.group(2)) or self._pattern(m.group(2))
                if inner is not None:
                    hit = m.group(1) + inner + m.group(3)
        if hit is None:
            hit = self._pattern(core)
        if hit is None:
            return None
        return lead + hit + trail

    def tr(self, text):
        if not isinstance(text, str) or not text or not (self.exact or self.patterns):
            return text
        hit = self.cache.get(text)
        if hit is not None:
            return hit
        out = self._piece(text)
        if out is None:
            out = self._pieces(text)
        if len(self.cache) > _CACHE_MAX:
            self.cache.clear()
        self.cache[text] = out
        if out != text:
            self.reverse[out] = text
            self.cache[out] = out           # a translated text is never translated again
        return out

    def _pieces(self, text):
        """A text made of several known pieces ("Saved · 3 players"), each
        translated; the text itself when none is known."""
        parts = _SEPARATORS.split(text)
        if len(parts) < 2:
            return text
        changed = False
        out = []
        for i, part in enumerate(parts):
            if i % 2 or not part.strip():
                out.append(part)
                continue
            hit = self._piece(part)
            if hit is None and i + 1 < len(parts):
                hit = self._piece(part + parts[i + 1].rstrip())     # the key may end with the mark ("Name:")
                if hit is not None:
                    hit = hit[:len(hit) - len(parts[i + 1].rstrip())] if hit.endswith(parts[i + 1].rstrip()) else None
            if hit is not None:
                changed = True
                out.append(hit)
            else:
                out.append(part)
        return "".join(out) if changed else text

    def original(self, text):
        """The English text a shown text was translated from (the text itself
        when it was not)."""
        if not isinstance(text, str):
            return text
        return self.reverse.get(text, text)


def _same_case(source, translation):
    """The translation in capitals when the source text is."""
    letters = [c for c in source if c.isalpha()]
    if letters and all(c.isupper() for c in letters) and len(letters) > 1:
        return translation.upper()
    if letters and source[:1].isupper() and translation[:1].islower():
        return translation[:1].upper() + translation[1:]
    if letters and source[:1].islower() and translation[:1].isupper() and \
            len(translation) > 1 and not translation[1:2].isupper():
        return translation[:1].lower() + translation[1:]
    return translation


def load_entries(code):
    """The language file's texts ({} for English or a missing file)."""
    if code == "en":
        return {}
    path = os.path.join(I18N_DIR, f"{code}.json")
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, str)}


_catalog = Catalog()


def set_language(code):
    """Use language `code` (a LANGUAGES key; anything else is English)."""
    global _catalog
    code = code if code in LANGUAGES else "en"
    _catalog = Catalog(code, load_entries(code))
    return _catalog


def language():
    return _catalog.code


def tr(text):
    """`text` in the current language."""
    return _catalog.tr(text)


def original(text):
    """The English text behind a translated one."""
    return _catalog.original(text)


def catalog():
    return _catalog


# ── the game's own texts ──────────────────────────────────────────────────

def game_entries(code):
    """The game's texts translated into language `code` (string id -> text),
    from assets/i18n/game/<code>.json; {} when there is no such file (English,
    and French: the game has its own French, see backend/game_strings.py)."""
    path = os.path.join(I18N_DIR, "game", f"{code}.json")
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return {int(k): v for k, v in data.items() if isinstance(v, str) and k.isdigit()}
