# SPDX-License-Identifier: GPL-3.0-or-later
"""Resource packs from Modrinth (https://docs.modrinth.com/api/). Only resource packs:
every search is limited to project_type:resourcepack, and only those projects are
downloaded."""

import hashlib
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

from . import finder

API = "https://api.modrinth.com/v2"
PAGE = 20
SIZES = [("Any size", None), ("16x", ["16x"]), ("32x", ["32x"]), ("64x", ["64x"]),
         ("128x and up", ["128x", "256x", "512x+"])]
SORTS = [("Most downloaded", "downloads"), ("Best match", "relevance"),
         ("Most followed", "follows"), ("Newest", "newest"), ("Recently updated", "updated")]


class ModrinthError(Exception):
    pass


def _agent():
    v = "dev"
    for p in ("/usr/share/texture-pack-merger/version",
              os.path.join(os.path.dirname(__file__), "..", "VERSION"),  # the Windows build
              os.path.join(os.path.dirname(__file__), "..", "..", "VERSION")):
        try:
            with open(os.path.normpath(p)) as f:
                v = f.read().strip() or v
                break
        except OSError:
            pass
    return f"MCOperatingSystem/texture-pack-merger/{v}"


def _get(path, params=None, timeout=20):
    url = API + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": _agent()})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 429:
            raise ModrinthError("Modrinth says to slow down. Wait a minute and try again.")
        if e.code == 404:
            raise ModrinthError("Modrinth doesn't have that pack any more.")
        raise ModrinthError(f"Modrinth had a problem (error {e.code}). Try again in a bit.")
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ModrinthError("Couldn't reach Modrinth. Check your internet connection.")
    except ValueError:
        raise ModrinthError("Modrinth sent something unreadable. Try again.")


def search(query="", version=None, sort="downloads", offset=0, sizes=None):
    """(hits, total). Each hit: dict with project_id, slug, title, author, description,
    downloads, icon_url, versions. Translation-only packs (category locale) are left out:
    they have no textures."""
    facets = [["project_type:resourcepack"], ["categories!=locale"]]
    if version:
        facets.append([f"versions:{version}"])
    if sizes:
        facets.append([f"categories:{s}" for s in sizes])
    d = _get("/search", {"query": query.strip(), "facets": json.dumps(facets), "index": sort,
                         "offset": offset, "limit": PAGE})
    hits = [h for h in d.get("hits", []) if h.get("project_type") == "resourcepack"]
    return hits, int(d.get("total_hits", 0))


def pick_version(project_id, version=None):
    """(version dict, file dict, made_for_this_version) of the newest download, preferring
    one made for Minecraft version."""
    loaders = json.dumps(["minecraft"])
    vers = []
    if version:
        vers = _get(f"/project/{urllib.parse.quote(project_id)}/version",
                    {"game_versions": json.dumps([version]), "loaders": loaders})
    exact = bool(vers)
    if not vers:
        vers = _get(f"/project/{urllib.parse.quote(project_id)}/version", {"loaders": loaders})
    if not vers:
        raise ModrinthError("That pack has no files to download.")
    # releases before betas, then newest
    vers.sort(key=lambda v: v.get("version_type") != "release")  # stable: newest stays first
    for v in vers:
        files = [f for f in v.get("files", []) if f.get("filename", "").lower().endswith(".zip")]
        if not files:
            continue
        f = next((f for f in files if f.get("primary")), files[0])
        return v, f, exact
    raise ModrinthError("That pack has no .zip to download.")


def packs_dir():
    return os.path.join(finder.data_home(), "texture-pack-merger", "modrinth")


def _safe(s):
    s = re.sub(r"[^A-Za-z0-9 ._+()\-]", "", s).strip(" .")
    return s[:80] or "pack"


def download(hit, version=None, progress=None, cancelled=None):
    """Downloads hit's pack (newest file for version) into packs_dir(). Returns
    (path, made_for_this_version, version_dict). Already downloaded = no download."""
    project = hit.get("project_id") or hit.get("slug")
    if not project:
        raise ModrinthError("That pack has no id.")
    ver, f, exact = pick_version(project, version)
    # one folder per pack file, so the file keeps the pack's own name
    folder = os.path.join(packs_dir(), _safe(str(project)), _safe(str(ver.get("id") or "file")))
    os.makedirs(folder, exist_ok=True)
    dest = os.path.join(folder, _safe(hit.get("title") or hit.get("slug") or "pack") + ".zip")
    want = (f.get("hashes") or {}).get("sha1")
    if os.path.isfile(dest) and want and _sha1(dest) == want:
        return dest, exact, ver
    url = f.get("url", "")
    if not url.startswith("https://"):
        raise ModrinthError("That pack's download link looks wrong.")
    tmp = dest + ".part"
    req = urllib.request.Request(url, headers={"User-Agent": _agent()})
    try:
        with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as out:
            total = int(r.headers.get("Content-Length") or f.get("size") or 0)
            done = 0
            while True:
                if cancelled and cancelled():
                    raise InterruptedError
                chunk = r.read(1 << 16)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
        if want and _sha1(tmp) != want:
            raise ModrinthError("The download was damaged. Try again.")
        os.replace(tmp, dest)
    except (urllib.error.URLError, TimeoutError):
        _rm(tmp)
        raise ModrinthError("The download stopped. Check your internet connection.")
    except OSError as e:
        _rm(tmp)
        raise ModrinthError(f"Couldn't save the pack: {e.strerror or e}.")
    except BaseException:
        _rm(tmp)
        raise
    return dest, exact, ver


def icon(url, timeout=15):
    """Bytes of a pack's icon (only from Modrinth's own servers)."""
    host = urllib.parse.urlparse(url or "").hostname or ""
    if not (host == "modrinth.com" or host.endswith(".modrinth.com")):
        return None
    req = urllib.request.Request(url, headers={"User-Agent": _agent()})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read(2_000_000)
    except (urllib.error.URLError, TimeoutError, OSError):
        return None


def _sha1(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _rm(p):
    try:
        os.unlink(p)
    except OSError:
        pass
