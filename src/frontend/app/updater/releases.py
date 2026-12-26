"""
app/updater/releases.py — a repository's GitHub releases.

The tag prefix tells them apart: v0.4 = a version of the mod (its program and
the data it came with), data-2026.10.24 = data published between two versions. Drafts and pre-releases are never
offered.
"""
import os
import re
from dataclasses import dataclass, field

from . import net

API = "https://api.github.com"
API_ENV = "R08_UPDATE_API"      # a test server standing in for GitHub (packaging/update_lab.py)


def test_server():
    """The server standing in for GitHub: R08_UPDATE_API, else config.ini
    [Updates] github_url (debugging only); "" = the real GitHub."""
    from . import sources
    return (os.environ.get(API_ENV) or sources.github_url()).strip().rstrip("/")


def api_base():
    return test_server() or API


def version_key(text):
    """"0.10" > "0.9", "2026.10.24" > "2026.9.30": numbers compared as numbers."""
    return tuple(int(n) for n in re.findall(r"\d+", str(text))) or (0,)


@dataclass
class Release:
    tag: str
    version: str
    name: str = ""
    notes: str = ""
    url: str = ""                                     # the release page
    assets: dict = field(default_factory=dict)        # name -> (download url, size)

    def asset(self, name):
        return self.assets.get(name)


def _parse(item, prefix):
    tag = str(item.get("tag_name") or "")
    if item.get("draft") or item.get("prerelease") or not tag.startswith(prefix):
        return None
    version = tag[len(prefix):]
    if not re.match(r"^\d", version):            # "v" must not also match "video-..."
        return None
    assets = {a.get("name", ""): (a.get("browser_download_url", ""), int(a.get("size") or 0))
              for a in item.get("assets") or [] if a.get("name")}
    return Release(tag=tag, version=version, name=str(item.get("name") or tag),
                   notes=str(item.get("body") or ""), url=str(item.get("html_url") or ""), assets=assets)


def fetch(repo):
    """GitHub's answer for `repo`'s releases."""
    data = net.get_json(f"{api_base()}/repos/{repo}/releases?per_page=50")
    if not isinstance(data, list):
        raise net.NetError(f"unexpected answer for {repo}'s releases")
    return data


def releases(repo, prefix, fetch=fetch):
    """The published releases tagged `prefix`<version>, newest first."""
    data = fetch(repo)
    found = [r for r in (_parse(item, prefix) for item in data if isinstance(item, dict)) if r]
    return sorted(found, key=lambda r: version_key(r.version), reverse=True)


def latest(repo, prefix, current=None, accept=None, fetch=fetch):
    """The newest release (newer than `current` when given) that `accept`
    (a predicate, default all) takes; None when there is none."""
    for r in releases(repo, prefix, fetch):
        if current is not None and version_key(r.version) <= version_key(current):
            return None
        if accept is None or accept(r):
            return r
    return None
