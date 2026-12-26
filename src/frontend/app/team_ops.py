"""
app/team_ops.py — operations on a team's data, with no Qt
===========================================================
Pure functions over the team JSON shape so they can be tested directly and
applied through an EditSession (`session.apply(label, lambda w: op(w, ...))`).

The squad model: `players` is a list. Index i wears shirt i+1; 0-14 start,
15-22 are the bench (22: the 23rd player), 23+ are extras the game does not load. A slot nobody
holds yet is "" (the editor lets a squad be filled in any order), never
trailing: such a squad is incomplete and the game does not use it.
"""
import copy
import os
import re
import shutil

from app.game_data import (
    SHIRT_POSITIONS, ASSET_SPECS, STARTING_XV, SQUAD_SIZE,
    blank_kit, new_team_season, create_team_file, user_record_id, SaveError, season_errors,
)
from app.ratings import position_overall
from app import variants as V
from team_data_loader import TeamDataLoader

# Shirt → positions that fit it, using the roster vocabulary plus the generic
# names found in real data (a generic "flanker" still fits 6 or 7). The game
# treats loosehead and tighthead as one position: either wears 1 or 3.
_PROPS = {"loosehead_prop", "tighthead_prop", "prop"}
SHIRT_FITS = {
    1: _PROPS, 2: {"hooker"}, 3: _PROPS,
    4: {"second_row", "lock"}, 5: {"second_row", "lock"},
    6: {"blindside_flanker", "openside_flanker", "flanker"},
    7: {"openside_flanker", "blindside_flanker", "flanker"},
    8: {"number_eight"}, 9: {"scrum_half"}, 10: {"fly_half"},
    11: {"winger", "wing"}, 12: {"centre", "inside_centre"},
    13: {"centre", "outside_centre"}, 14: {"winger", "wing"},
    15: {"fullback", "full_back"},
}


# ── helpers ──────────────────────────────────────────────────────────────
def season_stats(player, season):
    stats = (player or {}).get("stats") or {}
    if season in stats:
        return stats[season]
    if not stats:
        return {}
    try:
        target = int(season)
        best = min(stats, key=lambda y: abs(int(y) - target))
    except (TypeError, ValueError):
        best = sorted(stats)[-1]
    return stats[best]


def player_positions(player, season):
    s = season_stats(player, season)
    return [p for p in (s.get("position1", ""), s.get("position2", ""), s.get("position3", "")) if p]


def fit_rank(player, season, shirt):
    """0 = position1 fits, 1 = position2, 2 = position3, None = doesn't fit."""
    fits = SHIRT_FITS.get(shirt)
    if not fits:
        return 0
    s = season_stats(player, season)
    for rank, key in enumerate(("position1", "position2", "position3")):
        if s.get(key, "") in fits:
            return rank
    return None


def fits(player, season, shirt):
    return fit_rank(player, season, shirt) is not None


def overall_for_shirt(player, season, shirt):
    s = season_stats(player, season)
    pos = SHIRT_POSITIONS.get(shirt) or s.get("position1") or ""
    return position_overall(s, pos) or 0


# ── squad operations (mutate the season block in place) ─────────────────
def _roster(info):
    info["players"] = [str(p) for p in info.get("players", [])]
    return info["players"]


def _trim(roster):
    """No empty slot at the end of the list."""
    while roster and not roster[-1]:
        roster.pop()


def _pad(roster, size):
    """Empty slots up to `size` entries."""
    roster.extend([""] * (size - len(roster)))


def swap(info, i, j):
    """Swap shirts i and j (0-based). j past the end moves i to the end."""
    roster = _roster(info)
    if not (0 <= i < len(roster)):
        return
    if j >= len(roster):
        roster.append(roster.pop(i))
        _trim(roster)
        return
    roster[i], roster[j] = roster[j], roster[i]
    _trim(roster)


def send_to(info, i, j):
    """Like swap, but a shirt j past the end is that very shirt (the shirts
    between stay empty) and i is left empty."""
    roster = _roster(info)
    if not (0 <= i < len(roster)):
        return
    if j >= len(roster):
        _pad(roster, j + 1)
    roster[i], roster[j] = roster[j], roster[i]
    _trim(roster)


def move(info, i, j):
    """Take the player at i out and insert him at j (later shirts shift)."""
    roster = _roster(info)
    if not (0 <= i < len(roster)):
        return
    pid = roster.pop(i)
    roster.insert(max(0, min(j, len(roster))), pid)
    _trim(roster)


def place(info, i, pid):
    """Put `pid` in shirt i. Already in the squad → the two swap. From
    outside → he takes the shirt; the man displaced goes to the end, so
    nobody is ever silently dropped from the squad. A shirt past the end
    leaves the shirts before it empty."""
    roster = _roster(info)
    pid = str(pid)
    if pid in roster:
        send_to(info, roster.index(pid), i)
        return
    if i >= len(roster):
        _pad(roster, i + 1)
    displaced = roster[i]
    roster[i] = pid
    if displaced:
        roster.append(displaced)
        if i < STARTING_XV:     # out of the starting XV: his roles go to the new man in his shirt
            roles = info.get("roles") or {}
            for key, value in list(roles.items()):
                if str(value) == displaced:
                    roles[key] = pid


def clear_slot(info, i):
    """Empty shirt i (the others keep their number). Returns who was there."""
    roster = _roster(info)
    if not (0 <= i < len(roster)):
        return None
    pid = roster[i]
    roster[i] = ""
    _trim(roster)
    if pid and pid not in roster:
        _drop_roles(info, pid)
    return pid or None


def _drop_roles(info, pid):
    # get, not setdefault: a variant that inherits its roles must not
    # suddenly carry an empty set of its own
    roles = info.get("roles") or {}
    for key, value in list(roles.items()):
        if str(value) == pid:
            roles[key] = ""


def remove(info, i):
    """Remove shirt i (later shirts shift up). Roles held by him are cleared
    — a role pointing at a player who isn't in the squad resolves to nothing."""
    roster = _roster(info)
    if not (0 <= i < len(roster)):
        return None
    pid = roster.pop(i)
    _trim(roster)
    if pid and pid not in roster:
        _drop_roles(info, pid)
    return pid


def reverse(info):
    roster = _roster(info)
    roster[:] = [p for p in roster if p]
    roster.reverse()


# ── competition variants (see app/variants.py) ───────────────────────────
def squad_blocks(info):
    """[(variant id, block)] for every block of a season that holds its own
    squad: the season itself ("") and each variant with its own "players".
    The blocks are the stored dicts, so squad ops (remove, reverse...) can be
    applied to them directly."""
    out = [(V.DEFAULT, info)]
    for vid, entry in ((info or {}).get(V.VARIANT_KEY) or {}).items():
        if isinstance(entry, dict) and "players" in entry:
            out.append((vid, entry))
    return out


def _check_variant_id(vid):
    vid = (vid or "").strip()
    if not re.fullmatch(r"[a-z0-9_]+", vid):
        raise ValueError("a variant id is lower-case letters, digits and _ (a competition id)")
    return vid


def add_variant(info, vid, label=""):
    """A new squad variant that inherits everything (only its label is stored)."""
    vid = _check_variant_id(vid)
    variants = info.setdefault(V.VARIANT_KEY, {})
    if vid in variants:
        raise ValueError(f"variant {vid} already exists")
    variants[vid] = {"label": label} if label else {}


def delete_variant(info, vid):
    variants = info.get(V.VARIANT_KEY) or {}
    variants.pop(vid, None)
    if not variants:
        info.pop(V.VARIANT_KEY, None)


def set_variant_label(info, vid, label):
    entry = info.setdefault(V.VARIANT_KEY, {}).setdefault(vid, {})
    if label:
        entry["label"] = label
    else:
        entry.pop("label", None)


def clear_variant(info, vid):
    """Back to the default for everything (the label stays)."""
    entry = (info.get(V.VARIANT_KEY) or {}).get(vid)
    if entry is not None:
        label = entry.get("label")
        entry.clear()
        if label:
            entry["label"] = label


def edit_variant(info, vid, fn):
    """Apply `fn` to the squad variant as it resolves, then store back only
    the squad keys that differ from the season's default — so a variant
    always holds exactly its differences, and editing a value back to the
    default's drops the override. Anything else `fn` changes is lost: a
    squad variant is players, roles and set plays only. Returns fn's result."""
    view = V.resolve(info, vid)
    result = fn(view)
    entry = info.setdefault(V.VARIANT_KEY, {}).setdefault(vid, {})
    label = entry.get("label")
    entry.clear()
    if label:
        entry["label"] = label
    for key in V.SQUAD_KEYS:
        if key in view and info.get(key) != view[key]:
            entry[key] = copy.deepcopy(view[key])
    return result


# ── kit variants: the same kit with a small difference (a patch…) ───────
def add_kit_variant(kit, vid, label=""):
    """A new variant of `kit` that is the plain kit until edited."""
    vid = _check_variant_id(vid)
    variants = kit.setdefault(V.KIT_VARIANTS_KEY, {})
    if vid in variants:
        raise ValueError(f"this kit already has variant {vid}")
    variants[vid] = {"label": label} if label else {}


def delete_kit_variant(kit, vid):
    variants = kit.get(V.KIT_VARIANTS_KEY) or {}
    variants.pop(vid, None)
    if not variants:
        kit.pop(V.KIT_VARIANTS_KEY, None)


def set_kit_variant_label(kit, vid, label):
    entry = kit.setdefault(V.KIT_VARIANTS_KEY, {}).setdefault(vid, {})
    if label:
        entry["label"] = label
    else:
        entry.pop("label", None)


def clear_kit_variant(kit, vid):
    """Back to the plain kit for every file (the label stays)."""
    entry = (kit.get(V.KIT_VARIANTS_KEY) or {}).get(vid)
    if entry is not None:
        label = entry.get("label")
        entry.clear()
        if label:
            entry["label"] = label


def edit_kit_variant(kit, vid, fn):
    """Apply `fn` to the kit variant as it resolves, then store back only
    the keys that differ from the plain kit (see edit_variant)."""
    view = V.resolve_kit(kit, vid)
    result = fn(view)
    entry = kit.setdefault(V.KIT_VARIANTS_KEY, {}).setdefault(vid, {})
    label = entry.get("label")
    entry.clear()
    if label:
        entry["label"] = label
    for key, value in view.items():
        if key not in V.META_KEYS and kit.get(key) != value:
            entry[key] = copy.deepcopy(value)
    return result


BENCH_ORDER = [
    {"loosehead_prop", "tighthead_prop", "prop"},
    {"hooker"},
    {"tighthead_prop", "loosehead_prop", "prop", "second_row", "lock"},
    {"second_row", "lock", "blindside_flanker", "openside_flanker", "flanker", "number_eight"},
    {"scrum_half"},
    {"fly_half", "centre"},
    {"winger", "fullback", "centre"},
    {"winger", "fullback", "centre", "fly_half"},
]


def auto_sort(info, players, season):
    """Order the squad by position: starters who already fit their shirt
    stay; the other shirts are filled scarcest first, preferring a player's
    primary position and then the higher position-weighted overall; the bench
    follows the usual 1-2-3-4-9-10-15 cover and a second back. Extras keep their order."""
    roster = _roster(info)
    roster[:] = [p for p in roster if p]
    if not roster:
        return 0
    before = list(roster)
    pool = list(dict.fromkeys(roster))          # dedupe, keep first order
    assigned = {}
    used = set()

    for shirt in range(1, STARTING_XV + 1):
        if shirt - 1 < len(before):
            pid = before[shirt - 1]
            if pid not in used and fits(players.get(pid), season, shirt):
                assigned[shirt] = pid
                used.add(pid)

    def candidates(shirt):
        return [pid for pid in pool if pid not in used and fits(players.get(pid), season, shirt)]

    open_shirts = [s for s in range(1, STARTING_XV + 1) if s not in assigned]
    while open_shirts:
        open_shirts.sort(key=lambda s: len(candidates(s)))
        shirt = open_shirts.pop(0)
        cands = candidates(shirt)
        if not cands:
            continue
        best = min(cands, key=lambda pid: (fit_rank(players.get(pid), season, shirt),
                                           -overall_for_shirt(players.get(pid), season, shirt)))
        assigned[shirt] = best
        used.add(best)

    rest = [pid for pid in pool if pid not in used]
    for shirt in range(1, STARTING_XV + 1):
        if shirt not in assigned and rest:
            best = max(rest, key=lambda pid: overall_for_shirt(players.get(pid), season, shirt))
            assigned[shirt] = best
            used.add(best)
            rest.remove(best)

    bench = []
    for wanted in BENCH_ORDER:
        if len(bench) >= SQUAD_SIZE - STARTING_XV:
            break
        options = [pid for pid in rest if set(player_positions(players.get(pid), season)) & wanted]
        if options:
            best = max(options, key=lambda pid: position_overall(
                season_stats(players.get(pid), season)) or 0)
            bench.append(best)
            rest.remove(best)
    while len(bench) < SQUAD_SIZE - STARTING_XV and rest:
        bench.append(rest.pop(0))

    starters = [assigned[s] for s in range(1, STARTING_XV + 1) if s in assigned]
    new = starters + bench + rest
    # Duplicates in the original (same id twice) are kept at the end rather
    # than silently deleted.
    extras = list(before)
    for pid in new:
        if pid in extras:
            extras.remove(pid)
    new += extras
    info["players"] = new
    return sum(1 for a, b in zip(before, new) if a != b)


# ── roles ────────────────────────────────────────────────────────────────
ROLE_RATING = {
    "longGK": "goal_kicking", "shortGK": "goal_kicking",
    "longPunt": "kicking_power", "shortPunt": "kicking", "kickoff": "kicking_power",
}


def best_for_role(info, players, season, role):
    starters = _roster(info)[:STARTING_XV]
    key = ROLE_RATING.get(role)
    if not starters:
        return ""
    if not key:
        return starters[9] if len(starters) > 9 else starters[0]

    def score(pid):
        try:
            return int(season_stats(players.get(pid), season).get(key, 0) or 0)
        except ValueError:
            return 0
    return max(starters, key=score)


# ── kits (order matters: the game picks a kit by position) ─────────────
KIT_NAME_RE = re.compile(r"^[a-z0-9_]+$")


def reorder_kits(info, from_i, to_i):
    kits = info.get("kits") or {}
    keys = list(kits)
    if not (0 <= from_i < len(keys)):
        return
    keys.insert(max(0, min(to_i, len(keys) - 1)), keys.pop(from_i))
    info["kits"] = {k: kits[k] for k in keys}


def rename_kit(info, old, new):
    kits = info.get("kits") or {}
    if old not in kits:
        raise ValueError(f"no kit named {old}")
    if not KIT_NAME_RE.match(new or ""):
        raise ValueError("use lowercase letters, digits and _ only")
    if new != old and new in kits:
        raise ValueError(f"a kit named {new} already exists")
    info["kits"] = {(new if k == old else k): v for k, v in kits.items()}


def free_kit_name(info):
    kits = info.get("kits") or {}
    for name in ("home", "away", "third"):
        if name not in kits:
            return name
    n = 1
    while f"alt{n}" in kits:
        n += 1
    return f"alt{n}"


def add_kit(info, name=None, source=None):
    kits = info.setdefault("kits", {})
    name = name or free_kit_name(info)
    if name in kits:
        raise ValueError(f"a kit named {name} already exists")
    kits[name] = copy.deepcopy(source) if source is not None else blank_kit()
    return name


def delete_kit(info, name):
    kits = info.get("kits") or {}
    kits.pop(name, None)


def set_model3d(kit, key, value):
    """"" removes the key (use the preview default); an empty block goes too,
    so the file only gains model3d when the user actually sets something."""
    block = dict(kit.get("model3d") or {})
    if value:
        block[key] = value
    else:
        block.pop(key, None)
    if block:
        kit["model3d"] = block
    else:
        kit.pop("model3d", None)


# ── shirt names (shared/shirt_names.py) ──────────────────────────────────
def _set_in_block(owner, block_key, key, value):
    """None or "" removes `key`; an empty block goes too."""
    block = dict(owner.get(block_key) or {})
    if value is None or value == "":
        block.pop(key, None)
    else:
        block[key] = value
    if block:
        owner[block_key] = block
    else:
        owner.pop(block_key, None)


def set_kit_shirt_name(kit, key, value):
    """One setting of a kit's shirt names ("shirtName": lettering, position
    and colours, each kit its own)."""
    _set_in_block(kit, "shirtName", key, value)


# ── seasons ──────────────────────────────────────────────────────────────
def sort_seasons(seasons):
    ordered = dict(sorted(seasons.items(), key=lambda kv: kv[0]))
    seasons.clear()
    seasons.update(ordered)


def add_season(seasons, year, source=None, name="", team_type="club", group=""):
    year = str(year)
    if year in seasons:
        raise ValueError(f"season {year} already exists")
    if source is not None and source in seasons:
        seasons[year] = copy.deepcopy(seasons[source])
    else:
        seasons[year] = new_team_season(name, team_type, group)
    sort_seasons(seasons)


def _without_draft(info):
    return {k: v for k, v in info.items() if k != "draft"}


def mark_drafts(seasons, saved, players):
    """Before a save: every season with errors gets "draft": true (the mod
    leaves it out until it is fixed and saved again), the others lose the
    flag. `saved`: the seasons as they are on disk — a season left as it is
    keeps what it had, so an old season with a problem is not suddenly taken
    out of the mod by a save of something else, unless it already was a
    draft. Returns {season: [problems]} for the seasons now drafts."""
    drafts = {}
    for season, info in seasons.items():
        if not isinstance(info, dict):
            continue
        before = saved.get(season)
        if (isinstance(before, dict) and not before.get("draft")
                and _without_draft(before) == _without_draft(info)):
            info.pop("draft", None)
            continue
        problems = [m for _, m in season_errors(info, players, season)]
        if problems:
            info["draft"] = True
            drafts[season] = problems
        else:
            info.pop("draft", None)
    return drafts


def mark_no_kit(seasons, saved):
    """Before a save: a season changed (or new) with no kit file of its own
    gets "noKit": true (the mod shows it only with Settings › Seasons
    Without Kits, in another season's kit); one given a kit loses the tag.
    A season left as it is keeps what it had. Returns the kitless seasons."""
    out = []
    for season, info in seasons.items():
        if not isinstance(info, dict) or info.get("enabled") is False:
            continue
        before = saved.get(season)
        if not (isinstance(before, dict) and before == info):
            if TeamDataLoader.has_own_kit(info):
                info.pop("noKit", None)
            else:
                info["noKit"] = True
        if info.get("noKit") is True:
            out.append(season)
    return out


def delete_season(seasons, year):
    if len(seasons) <= 1:
        raise ValueError("a team needs at least one season")
    seasons.pop(year, None)


# ── whole teams ──────────────────────────────────────────────────────────
def safe_folder_name(name, teams_dir):
    """A folder name for a new team that can't collide with any existing
    folder — including ones the loader ignores — nor with another folder's
    <folder>.json name."""
    base = re.sub(r"[^A-Za-z0-9 _-]", "", name or "").strip()
    base = re.sub(r"\s+", " ", base)
    if not base:
        raise ValueError("the team needs a name made of letters or digits")
    existing = set()
    stems = set()
    if os.path.isdir(teams_dir):
        for d in os.listdir(teams_dir):
            existing.add(d.lower())
            stems.add(d.lower().replace(" ", "_"))
    candidate, n = base, 1
    while candidate.lower() in existing or candidate.lower().replace(" ", "_") in stems:
        n += 1
        candidate = f"{base} {n}"
    return candidate


def allocate_team_id(team_type, team_json_ids, loaded_ids):
    ids = set()
    for values in team_json_ids.values():
        ids.update(v for v in values if str(v).isdigit())
    ids.update(str(t) for t in loaded_ids if str(t).isdigit())
    own = user_record_id(ids)       # a team the user creates: their own id block
    if own:
        return own
    nums = {int(v) for v in ids}
    block = 1000 if team_type == "international" else 2000
    in_block = [n for n in nums if block <= n <= block + 999]
    candidate = (max(in_block) + 1) if in_block else block + 1
    if candidate > block + 999 or candidate in nums:
        candidate = max(nums | {block}) + 1
    return str(candidate)


def referenced_assets(seasons):
    """Relative paths every season references, %-patterns expanded."""
    paths = set()
    blocks = [V.resolve(info, vid) for season_info in seasons.values()
              for vid in [V.DEFAULT] + V.variant_ids(season_info) for info in [season_info]]
    for info in blocks:
        for key in ("ball", "banners"):
            paths.update(_expand(info.get(key, ""), ASSET_SPECS.get(key)))
        for slot, rel in (info.get("logos") or {}).items():
            paths.update(_expand(rel, ASSET_SPECS.get(f"logos.{slot}")))
        for stored in (info.get("kits") or {}).values():
            for kit in [V.resolve_kit(stored, kv) for kv in [V.DEFAULT] + V.kit_variant_ids(stored)]:
                for key in ("frontKitFile", "backKitFile", "previewFile"):
                    paths.update(_expand(kit.get(key, ""), ASSET_SPECS.get(key)))
    return sorted(p for p in paths if p)


def pitch_flags(seasons):
    """Relative paths of the optional fifth banner picture (the upright pitch
    flag, mod_utils.pitch_flag_path) of every season's banner set."""
    return sorted({V.resolve(info, vid).get("banners", "").replace("%", "5") for info in seasons.values()
                   for vid in [V.DEFAULT] + V.variant_ids(info)
                   if "%" in (V.resolve(info, vid).get("banners") or "")})


def _expand(rel, spec):
    rel = (rel or "").strip()
    if not rel:
        return []
    if "%" in rel:
        frames = (spec or {}).get("frames") or 0
        return [rel.replace("%", str(i), 1) for i in range(1, frames + 1)]
    return [rel]


def create_team(teams_dir, folder_name, team_id, seasons, copy_from_folder=None, copy_file=None):
    """Create <teams_dir>/<folder>/<folder>.json. With `copy_from_folder`,
    every asset the seasons reference is copied across to the same relative
    path — by `copy_file(src, dst)` when given (the user's files go to their
    mod_data overlay, see shared/mod_overlay.place_file). Rolls back the
    folder if anything fails. Returns (json_path, missing)."""
    folder = os.path.join(teams_dir, folder_name)
    os.makedirs(folder, exist_ok=False)
    missing = []
    try:
        if copy_from_folder:
            optional = pitch_flags(seasons)
            for rel in referenced_assets(seasons) + optional:
                src = os.path.join(copy_from_folder, rel)
                if os.path.isfile(src):
                    dst = os.path.join(folder, rel)
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    (copy_file or shutil.copy2)(src, dst)
                elif rel not in optional and not rel.endswith(f"_{SQUAD_SIZE}.png"):  # a 23 may be made
                    missing.append(rel)
        json_path = os.path.join(folder, folder_name.lower().replace(" ", "_") + ".json")
        if os.path.exists(json_path):
            raise SaveError(f"{os.path.basename(json_path)} already exists")
        create_team_file(json_path, str(team_id), seasons)
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return json_path, missing
