"""
tools/i18n_extract.py — the program's English texts, for the translations.

Reads every .py under src/frontend, src/backend and src/shared and keeps the
string literals that look like something shown to the user (not log lines,
docstrings, file names, style sheets or internal keys). An f-string, a
.format() or a "text" + value becomes a pattern with {0}, {1}... where the
values go.

    python tools/i18n_extract.py            # writes src/assets/i18n/keys.json
    python tools/i18n_extract.py --check    # exit 1 when keys.json is stale

A translation file (src/assets/i18n/fr.json...) maps those English texts to
the language's; tests/unit/test_i18n.py checks every key has one.
"""
import ast
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
OUT = os.path.join(SRC, "assets", "i18n", "keys.json")
PACKAGES = ("frontend", "backend", "shared")
SKIP_FILES = {"log.py", "version.py", "game_specific_variables.py", "original_game_files.py",
              "controller_fix.py", "dinput_order.py"}         # game data and DirectInput names, no UI text
SKIP_DIRS = {"__pycache__", "omodel", "updater"}

# calls whose string arguments are never shown
QUIET_CALLS = {"debug", "info", "warning", "error", "exception", "critical", "print",
               "getLogger", "get_logger", "setStyleSheet", "setObjectName", "setProperty",
               "join_path", "join", "startswith", "endswith", "split", "rsplit", "replace",
               "strip", "lstrip", "rstrip", "get", "pop", "setdefault", "encode", "decode",
               "open", "getattr", "hasattr", "setattr", "isinstance", "re", "compile", "match",
               "search", "sub", "findall", "fullmatch", "environ", "getenv", "putenv",
               "has_option", "getboolean", "getint", "getfloat", "has_section", "fromisoformat",
               "strftime", "strptime", "struct", "pack", "unpack", "unpack_from", "calcsize",
               "connect", "disconnect", "emit", "QColor", "QUrl", "QIcon", "QPixmap", "QImage",
               "load", "save", "dump", "dumps", "loads", "md5", "sha1", "sha256", "fromhex",
               "index", "count", "find", "rfind", "lower", "upper", "casefold", "format_exc",
               "run", "Popen", "check_output", "call", "makedirs", "exists", "isfile", "isdir",
               "listdir", "glob", "remove", "rename", "abspath", "dirname", "basename",
               "splitext", "relpath", "normpath", "expanduser", "Path", "with_suffix",
               "attrgetter", "itemgetter", "namedtuple", "register", "property", "set_hint_keys",
               "setFamily", "QFont", "fromString", "font_family", "_font", "setFontFamily",
               "pyqtSignal", "pyqtSlot", "Signal", "Slot", "translate", "maketrans",
               "struct_unpack", "frombytes", "tobytes", "rgba", "hex_color", "_color", "color",
               "mix", "lighter", "darker", "setNamedColor", "_rgba", "tr_key", "event_kind",
               "deprecated", "TypeError", "ValueError", "KeyError", "RuntimeError", "OSError",
               "AssertionError", "NotImplementedError", "IndexError", "AttributeError",
               "FileNotFoundError", "PermissionError", "struct.error", "warn", "add_argument",
               "ArgumentParser", "setOrganizationName", "setApplicationName", "QSettings",
               "setenv", "load_json", "read_json", "write_json", "json_path", "asset_path",
               "icon_path", "image_path", "font_path", "mod_path", "data_path", "_path",
               "path", "sound", "play", "play_sound", "shortcut", "QKeySequence", "setShortcut"}

WORD = re.compile(r"[A-Za-zÀ-ÿ]")
IDENT = re.compile(r"^[a-z0-9_.\-]+$")             # snake_case keys, file names
UPPER_KEY = re.compile(r"^[A-Z0-9_]+_[A-Z0-9_]+$")   # CONSTANT_NAMES
CODE_LIKE = re.compile(r"(^#[0-9a-fA-F]{3,8}$)|(\.(png|jpg|json|big|fsh|ini|dll|exe|xml|txt|mis|rdf|o|wav|mp3|py|csv|tga|dds|bmp|ttf|otf|asi|ros|tmt|pro|zip|log|ps1|bat|svg)$)|(^[a-z]+://)|(^\W*$)")
JUNK = re.compile(r"(#version|gl_Position|uniform |^[<>=!@][0-9A-Za-z?]+$|^[A-Z0-9]*\d[A-Z0-9]*$|^\S+=\S*$|\"=\"|"
                  r"sans-serif|^<(?!b>|p>|p |span|table|tr|td|br|i>)[A-Za-z\-]+[ >]|^\w+:\w+$)")
CSS = re.compile(r"[a-z\-]+\s*:\s*[^;]+;")


def looks_shown(text):
    """Whether a literal reads like user-facing text."""
    s = text.strip()
    if len(s) < 2 or not WORD.search(s):
        return False
    if CODE_LIKE.search(s) or CSS.search(s) or UPPER_KEY.match(s):
        return False
    if "\\" in s or s.startswith(("/", "./", "%(", "<!--")):
        return False
    if JUNK.search(s):
        return False
    if "/" in s and " " not in s:                   # a path
        return False
    if IDENT.match(s):                              # "team_A", "elite", "auto": keys, unless a plain word
        return "_" not in s and "." not in s and s.isalpha() and len(s) > 2
    if re.match(r"^[A-Za-z]+[A-Z][a-z]+\w*$", s) and " " not in s:   # CamelCase identifiers
        return False
    return True


def _call_name(node):
    f = node.func
    if isinstance(f, ast.Attribute):
        return f.attr
    if isinstance(f, ast.Name):
        return f.id
    return ""


def pattern_of(node):
    """An f-string / str + expr / "...".format(...) / "..." % x as a pattern
    with {0}, {1}...; None when it has no fixed text."""
    parts = []

    def walk(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            parts.append(("t", n.value))
        elif isinstance(n, ast.JoinedStr):
            for v in n.values:
                if isinstance(v, ast.Constant):
                    parts.append(("t", v.value))
                else:
                    parts.append(("v", None))
        elif isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
            walk(n.left)
            walk(n.right)
        else:
            parts.append(("v", None))

    walk(node)
    out, i = [], 0
    for kind, text in parts:
        if kind == "t":
            out.append(text.replace("{", "{{").replace("}", "}}"))
        else:
            if out and out[-1].endswith("}") and re.search(r"\{\d+\}$", out[-1]):
                return None                         # two values side by side: no fixed text between
            out.append("{%d}" % i)
            i += 1
    if i == 0:
        return None
    pat = "".join(out)
    literal = re.sub(r"\{\d+\}", "", pat)
    if len(WORD.findall(literal)) < 3:
        return None
    return pat


def format_pattern(text):
    """"{} of {}" / "{name} ({n})" / "%d players" -> "{0} of {1}"."""
    i = 0

    def repl(_m):
        nonlocal i
        i += 1
        return "{%d}" % (i - 1)
    try:
        pat = re.sub(r"(?<!\{)\{[^{}]*\}(?!\})|%(?:\.\d+)?[sdif]", repl, text)
    except re.error:
        return None
    return pat if i else None


class Collector(ast.NodeVisitor):
    def __init__(self):
        self.keys = {}
        self.quiet = 0
        self.file = ""

    def add(self, text, line):
        if looks_shown(text):
            self.keys.setdefault(text, f"{self.file}:{line}")

    def add_pattern(self, pat, line):
        if pat and looks_shown(re.sub(r"\{\d+\}", "", pat)):
            self.keys.setdefault(pat, f"{self.file}:{line}")

    def visit_Expr(self, node):                     # docstrings / bare strings
        if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            return
        self.generic_visit(node)

    def visit_Call(self, node):
        name = _call_name(node)
        if name in QUIET_CALLS:
            # still visit the arguments of a .join / .get default only for nested calls
            if name in ("join", "get", "setdefault", "replace"):
                for a in node.args[1:] if name in ("get", "setdefault") else []:
                    self.visit(a)
                if isinstance(node.func, ast.Attribute):
                    self.visit(node.func.value) if not isinstance(node.func.value, ast.Constant) else None
                if name == "join":
                    for a in node.args:
                        self.visit(a)
            return
        if name == "format" and isinstance(node.func, ast.Attribute) and \
                isinstance(node.func.value, ast.Constant) and isinstance(node.func.value.value, str):
            self.add_pattern(format_pattern(node.func.value.value), node.lineno)
            for a in node.args + [k.value for k in node.keywords]:
                self.visit(a)
            return
        self.generic_visit(node)

    def visit_Raise(self, node):
        return

    def visit_Assert(self, node):
        return

    def visit_Subscript(self, node):                # d["key"]
        self.visit(node.value)

    def visit_Compare(self, node):                  # x == "key"
        return

    def visit_Dict(self, node):                     # keys are keys; values may be text
        for v in node.values:
            if v is not None:
                self.visit(v)
        for k in node.keys:
            if k is not None and not isinstance(k, ast.Constant):
                self.visit(k)

    def visit_keyword(self, node):
        if node.arg in ("objectName", "key", "kind", "name_key", "role", "icon", "path", "fmt", "sep",
                        "encoding", "errors", "mode", "family", "style", "align", "property"):
            return
        self.visit(node.value)

    def visit_JoinedStr(self, node):
        self.add_pattern(pattern_of(node), node.lineno)
        for v in node.values:
            if isinstance(v, ast.FormattedValue):
                self.visit(v.value)

    def visit_BinOp(self, node):
        if isinstance(node.op, ast.Add) and any(
                isinstance(n, ast.Constant) and isinstance(n.value, str) for n in (node.left, node.right)):
            pat = pattern_of(node)
            if pat:
                self.add_pattern(pat, node.lineno)
                return
        if isinstance(node.op, ast.Mod) and isinstance(node.left, ast.Constant) and \
                isinstance(node.left.value, str):
            self.add_pattern(format_pattern(node.left.value), node.lineno)
            self.visit(node.right)
            return
        self.generic_visit(node)

    def visit_Constant(self, node):
        if isinstance(node.value, str):
            self.add(node.value, node.lineno)


def source_files():
    for pkg in PACKAGES:
        for base, dirs, files in os.walk(os.path.join(SRC, pkg)):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
            for f in sorted(files):
                if f.endswith(".py") and f not in SKIP_FILES:
                    yield os.path.join(base, f)


# texts of the data pack shown as they are: file folder -> fields
DATA_FIELDS = {"competitions": ("description",),
               "challenges": ("description", "win_text", "draw_text", "loss_text", "objective_text")}


def data_texts():
    out = {}
    for folder, fields in DATA_FIELDS.items():
        base_dir = os.path.join(ROOT, "data", folder)
        for base, dirs, files in os.walk(base_dir):
            dirs.sort()
            for f in sorted(files):
                if not f.endswith(".json"):
                    continue
                path = os.path.join(base, f)
                try:
                    data = json.load(open(path, encoding="utf-8"))
                except (OSError, ValueError):
                    continue

                def walk(o):
                    if isinstance(o, dict):
                        for k, v in o.items():
                            if k in fields and isinstance(v, str) and v.strip():
                                out.setdefault(v, os.path.relpath(path, ROOT).replace(os.sep, "/"))
                            else:
                                walk(v)
                    elif isinstance(o, list):
                        for v in o:
                            walk(v)
                walk(data)
    return out


def extract():
    c = Collector()
    for path in source_files():
        c.file = os.path.relpath(path, SRC).replace(os.sep, "/")
        try:
            tree = ast.parse(open(path, encoding="utf-8").read())
        except SyntaxError as e:
            print(f"skip {path}: {e}", file=sys.stderr)
            continue
        c.visit(tree)
    for text, where in data_texts().items():
        c.keys.setdefault(text, where)
    return dict(sorted(c.keys.items(), key=lambda kv: kv[0]))


def main():
    keys = extract()
    if "--check" in sys.argv:
        try:
            old = json.load(open(OUT, encoding="utf-8"))
        except OSError:
            old = {}
        missing = sorted(set(keys) - set(old))
        if missing:
            print(f"{len(missing)} new texts, run tools/i18n_extract.py:")
            for k in missing[:40]:
                print("  ", repr(k))
            return 1
        return 0
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(keys, fh, ensure_ascii=False, indent=0)
        fh.write("\n")
    print(f"{len(keys)} texts -> {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
