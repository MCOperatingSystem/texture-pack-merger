# SPDX-License-Identifier: GPL-3.0-or-later
"""Opening resource packs: zips, folders, zips of zips, and Minecraft's own client jar."""

import io
import json
import os
import re
import threading
import zipfile

from . import formats


class NotAPack(Exception):
    pass


def _loose_json(data):
    """pack.mcmeta as Minecraft reads it: forgives a BOM, comments and trailing commas."""
    if isinstance(data, bytes):
        data = data.decode("utf-8-sig", "replace")
    try:
        return json.loads(data)
    except ValueError:
        pass
    text = re.sub(r"//[^\n]*", "", data)
    text = re.sub(r",(\s*[}\]])", r"\1", text)
    try:
        return json.loads(text)
    except ValueError:
        return {}


def pretty_name(filename):
    name = os.path.basename(filename.rstrip("/"))
    if name.lower().endswith((".zip", ".jar")):
        name = name[:-4]
    name = formats.strip_codes(name).replace("_", " ").strip()
    return re.sub(r"\s+", " ", name) or "Pack"


class Pack:
    is_vanilla = False

    def __init__(self, path, name=None, data=None):
        """path: a .zip or a folder. data: the zip's bytes, for a zip found inside a zip."""
        self.path = path
        self.id = os.path.realpath(path) if data is None else path
        self.name = name or pretty_name(path)
        self._lock = threading.Lock()
        self._zip = None
        self._dir = None
        self._cache = {}
        if data is not None or (os.path.isfile(path) and zipfile.is_zipfile(path)):
            try:
                self._zip = zipfile.ZipFile(io.BytesIO(data) if data is not None else path)
                names = [n for n in self._zip.namelist() if not n.endswith("/")]
            except (zipfile.BadZipFile, OSError) as e:
                raise NotAPack(f"{self.name} is a broken zip file ({e}).")
            self._members = {n.replace("\\", "/"): n for n in names}
        elif os.path.isdir(path):
            self._dir = path
            self._members = {}
            for base, dirs, files in os.walk(path):
                dirs[:] = [d for d in dirs if not d.startswith(".")]
                for f in files:
                    full = os.path.join(base, f)
                    self._members[os.path.relpath(full, path).replace(os.sep, "/")] = full
        else:
            raise NotAPack(f"{self.name} isn't a resource pack (not a zip or a folder).")
        self.root = self._find_root()
        if self.root is None:
            raise NotAPack(f"{self.name} isn't a resource pack: it has no pack.mcmeta or assets folder.")
        # files of the pack itself, relative to its root
        rl = len(self.root)
        self.files = {k[rl:]: v for k, v in self._members.items() if k.startswith(self.root)}
        self.meta = _loose_json(self.read("pack.mcmeta")) if "pack.mcmeta" in self.files else {}
        if not isinstance(self.meta, dict):
            self.meta = {}
        pack = self.meta.get("pack") if isinstance(self.meta.get("pack"), dict) else {}
        self.description = formats.text_of(pack.get("description"))
        self.range = formats.entry_range(pack)
        self.icon = self.read("pack.png") if "pack.png" in self.files else None
        self.overlays = []
        ov = self.meta.get("overlays")
        if isinstance(ov, dict) and isinstance(ov.get("entries"), list):
            for e in ov["entries"]:
                if isinstance(e, dict) and isinstance(e.get("directory"), str):
                    self.overlays.append((e["directory"].strip("/"), formats.entry_range(e)))

    def _find_root(self):
        metas = [k for k in self._members if k == "pack.mcmeta" or k.endswith("/pack.mcmeta")]
        cands = []
        for m in metas:
            root = m[: -len("pack.mcmeta")]
            if any(k.startswith(root + "assets/") for k in self._members):
                cands.append(root)
        if not cands:
            roots = set()
            for k in self._members:
                i = k.find("assets/")
                if i == 0 or (i > 0 and k[i - 1] == "/"):
                    if k[:i].count("/") <= 2:
                        roots.add(k[:i])
            cands = sorted(roots)
        if not cands:
            cands = [m[: -len("pack.mcmeta")] for m in metas]
        if not cands:
            return None
        return min(cands, key=lambda r: (r.count("/"), len(r)))

    @property
    def made_for(self):
        return formats.describe_range(*self.range) if self.range else ""

    def fits(self, fmt):
        return self.range is None or formats.in_range(fmt, self.range)

    def effective(self, fmt):
        """{path: key} of what Minecraft uses from this pack for format fmt (overlays applied)."""
        k = tuple(fmt) if fmt else None
        if k in self._cache:
            return self._cache[k]
        out = {p: v for p, v in self.files.items() if p.startswith("assets/")}
        for d, rng in self.overlays:
            if fmt is not None and formats.in_range(fmt, rng):
                pre = d + "/"
                for p, v in self.files.items():
                    if p.startswith(pre + "assets/"):
                        out[p[len(pre):]] = v
        self._cache[k] = out
        return out

    def read(self, rel_or_key):
        key = self.files.get(rel_or_key, rel_or_key)
        if self._zip is not None:
            with self._lock:
                return self._zip.read(key)
        with open(key, "rb") as f:
            return f.read()

    def read_key(self, key):
        if self._zip is not None:
            with self._lock:
                return self._zip.read(key)
        with open(key, "rb") as f:
            return f.read()

    def root_extras(self):
        """License/credits/readme files at the pack's root: {name: key}."""
        out = {}
        for p, v in self.files.items():
            if "/" not in p and re.search(r"licen[cs]e|credit|readme|copying|terms", p, re.I) \
                    and p.lower().endswith((".txt", ".md", "")):
                out[p] = v
        return out

    def close(self):
        if self._zip is not None:
            self._zip.close()


class VanillaPack(Pack):
    """Minecraft's own textures, read from the player's own client jar (only for looking at:
    never copied into a pack that we make)."""
    is_vanilla = True

    def __init__(self, jar, version):
        super().__init__(jar, name="Default")
        self.version = version
        self.description = f"Minecraft {version}'s own textures"
        self.range = None

    def effective(self, fmt):
        return {p: v for p, v in self.files.items() if p.startswith("assets/minecraft/textures/")}


def open_packs(path):
    """Every pack in path: normally one; a zip that holds pack zips gives each of them."""
    try:
        return [Pack(path)]
    except NotAPack as first:
        if not (os.path.isfile(path) and zipfile.is_zipfile(path)):
            raise
        found = []
        with zipfile.ZipFile(path) as z:
            for n in z.namelist():
                if n.lower().endswith(".zip") and not n.startswith("__MACOSX"):
                    try:
                        found.append(Pack(f"{path}!/{n}", name=pretty_name(n), data=z.read(n)))
                    except NotAPack:
                        pass
        if not found:
            raise first
        return found


def looks_like_pack(path):
    if os.path.isdir(path):
        return os.path.isfile(os.path.join(path, "pack.mcmeta")) or \
            os.path.isdir(os.path.join(path, "assets"))
    return path.lower().endswith(".zip") and os.path.isfile(path)
