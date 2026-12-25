# SPDX-License-Identifier: GPL-3.0-or-later
"""What goes into the merged pack, and writing it.

Packs are in priority order: the first one wins wherever two packs have the same file,
like Minecraft's own resource pack list. For each texture the player can pick another
pack (or Minecraft's default). A texture's animation/scaling file (.png.mcmeta) always
comes with the picked texture. Files that Minecraft itself combines across packs (lang,
sounds.json, fonts, atlases) are combined the same way instead of one pack winning.
"""

import datetime
import json
import os
import sys
import posixpath
import re
import zipfile

from . import formats

DEFAULT = "default"  # pick: Minecraft's own texture (the file is left out of the pack)

TEXTURE_RE = re.compile(r"^assets/[^/]+/textures/.+\.png$")

CATEGORIES = ["Blocks", "Items", "Mobs & entities", "Armor", "Menus & HUD", "Sky & effects", "Mods"]


def category(path):
    parts = path.split("/")
    ns = parts[1] if len(parts) > 1 else ""
    if ns != "minecraft":
        return "Mods"
    sub = parts[3] if len(parts) > 4 else ""
    sub2 = parts[4] if len(parts) > 5 else ""
    if sub in ("block", "blocks"):
        return "Blocks"
    if sub in ("item", "items"):
        return "Items"
    if sub == "trims" or sub == "models" or (sub == "entity" and sub2 == "equipment"):
        return "Armor"
    if sub == "entity":
        return "Mobs & entities"
    if sub in ("gui", "font", "map"):
        return "Menus & HUD"
    return "Sky & effects"


def nice_name(path):
    """"diamond ore" for .../block/diamond_ore.png; "banner base" for .../entity/banner/base.png."""
    parts = path[:-4].split("/")
    stem = parts[-1]
    if len(parts) > 5:  # assets/ns/textures/CATEGORY/FOLDER.../stem
        parent = parts[-2]
        if not stem.startswith(parent) and not parent.startswith(stem):
            stem = f"{parent} {stem}"
    return stem.replace("_", " ")


def _json(data):
    try:
        return json.loads(data.decode("utf-8-sig"))
    except (ValueError, UnicodeDecodeError, AttributeError):
        return None


def _merged_kind(path):
    parts = path.split("/")
    if len(parts) == 4 and parts[2] == "lang" and path.endswith(".json"):
        return "lang"
    if len(parts) == 3 and parts[2] == "sounds.json":
        return "sounds"
    if len(parts) >= 4 and parts[2] == "font" and path.endswith(".json") and "/include/" not in path:
        return "font"
    if len(parts) >= 4 and parts[2] == "atlases" and path.endswith(".json"):
        return "atlas"
    return None


def _group(path):
    """Files that only work together (OptiFine connected-texture tiles of one block)."""
    if "/optifine/ctm/" in path or "/mcpatcher/ctm/" in path:
        return posixpath.dirname(path)
    return path


class Project:
    def __init__(self):
        self.packs = []  # top wins
        self.vanilla = None
        self.fmt = formats.VERSIONS[0][1]
        self.version = formats.VERSIONS[0][0]
        self.choices = {}  # texture path -> pack id or DEFAULT
        self.icon_from = None  # pack id, None = the first pack that has one
        self._tex = None

    # ---- packs ----

    def changed(self):
        self._tex = None

    def set_version(self, version, fmt=None):
        """fmt: the format, when version is newer than this app's list (read from its jar)."""
        self.version = version
        self.fmt = fmt or formats.format_of(version) or formats.VERSIONS[0][1]
        self.changed()

    def pack(self, pid):
        for p in self.packs:
            if p.id == pid:
                return p
        return None

    def eff(self, pack):
        return pack.effective(self.fmt)

    def textures(self):
        """Every texture any of the packs has, sorted by category then name."""
        if self._tex is None:
            s = set()
            for p in self.packs:
                s.update(t for t in self.eff(p) if TEXTURE_RE.match(t))
            self._tex = sorted(s, key=lambda t: (CATEGORIES.index(category(t)), t))
        return self._tex

    def candidates(self, tex):
        return [p for p in self.packs if tex in self.eff(p)]

    def winner(self, tex):
        """The pack whose texture is used, or None for Minecraft's default."""
        c = self.choices.get(tex)
        if c == DEFAULT:
            return None
        if c:
            p = self.pack(c)
            if p is not None and tex in self.eff(p):
                return p
        for p in self.packs:
            if tex in self.eff(p):
                return p
        return None

    def is_picked(self, tex):
        c = self.choices.get(tex)
        return c == DEFAULT or (c is not None and self.pack(c) is not None and tex in self.eff(self.pack(c)))

    def pick(self, tex, pid):
        self.choices[tex] = pid

    def pick_many(self, texs, pid):
        """Use pack pid (or DEFAULT) for every texture in texs it has. Returns how many."""
        n = 0
        p = self.pack(pid) if pid != DEFAULT else None
        for t in texs:
            if pid == DEFAULT or t in self.eff(p):
                self.choices[t] = pid
                n += 1
        return n

    def unpick(self, texs):
        for t in texs:
            self.choices.pop(t, None)

    def differs(self, tex):
        return len(self.candidates(tex)) > 1

    def icon_pack(self):
        if self.icon_from == DEFAULT:
            return None
        p = self.pack(self.icon_from) if self.icon_from else None
        if p is not None and p.icon:
            return p
        return next((p for p in self.packs if p.icon), None)

    # ---- the merged pack ----

    def plan(self):
        """{path: (pack, key)} plus {path: bytes} of combined files, and per-pack counts."""
        files, combined = {}, {}
        counts = {p.id: 0 for p in self.packs}
        texs = set(self.textures())
        for t in texs:
            w = self.winner(t)
            if w is None:
                continue
            e = self.eff(w)
            files[t] = (w, e[t])
            counts[w.id] += 1
            if t + ".mcmeta" in e:
                files[t + ".mcmeta"] = (w, e[t + ".mcmeta"])
        # everything else: by group, the top pack wins; combined kinds are combined
        owner = {}
        to_combine = {}
        for p in reversed(self.packs):  # lowest first, so higher ones overwrite
            for f in self.eff(p):
                if f in texs or (f.endswith(".png.mcmeta") and f[:-7] in texs):
                    continue
                kind = _merged_kind(f)
                if kind:
                    to_combine.setdefault(f, (kind, []))[1].append(p)
                    continue
                owner[_group(f)] = p
        for p in self.packs:
            for f, key in self.eff(p).items():
                if f in texs or (f.endswith(".png.mcmeta") and f[:-7] in texs) or _merged_kind(f):
                    continue
                if owner.get(_group(f)) is p and f not in files:
                    files[f] = (p, key)
                    counts[p.id] += 1
        for f, (kind, plist) in to_combine.items():
            if len(plist) == 1:
                files[f] = (plist[0], self.eff(plist[0])[f])
                counts[plist[0].id] += 1
                continue
            data = _combine(kind, [(p, p.read_key(self.eff(p)[f])) for p in plist])
            if data is None:  # broken json somewhere: top pack's file as is
                top = plist[-1]
                files[f] = (top, self.eff(top)[f])
            else:
                combined[f] = data
            for p in plist:
                counts[p.id] += 1
        return files, combined, counts

    def write(self, out_path, name, progress=None, cancelled=None):
        files, combined, counts = self.plan()
        used = [p for p in self.packs if counts.get(p.id)]
        total = len(files) + len(combined) + 3
        done = 0
        tmp = out_path + ".part"
        names = ", ".join(p.name for p in used) or "nothing"
        desc = f"{name}\n§7{names}"
        if len(desc) > 200:
            desc = f"{name}\n§7{len(used)} packs merged"
        try:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
                z.writestr("pack.mcmeta", formats.mcmeta_for(self.fmt, desc))
                ip = self.icon_pack()
                if ip is not None:
                    z.writestr("pack.png", ip.icon)
                z.writestr("credits.txt", self.credits(name, used, counts))
                for p in used:
                    for fname, key in sorted(p.root_extras().items()):
                        z.writestr(f"credits/{_safe(p.name)}/{fname}", p.read_key(key))
                for f in sorted(combined):
                    z.writestr(f, combined[f])
                    done += 1
                for f in sorted(files):
                    if cancelled and cancelled():
                        raise InterruptedError
                    p, key = files[f]
                    z.writestr(f, p.read_key(key))
                    done += 1
                    if progress and done % 50 == 0:
                        progress(done, total)
            try:
                os.replace(tmp, out_path)
            except PermissionError:
                if sys.platform == "win32" and os.path.exists(out_path):  # Windows locks open files
                    raise PermissionError(f"{os.path.basename(out_path)} is open in another program. Close "
                                          "Minecraft (or turn the pack off there), then try again.") from None
                raise
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        if progress:
            progress(total, total)
        return {"files": len(files) + len(combined), "packs": used, "counts": counts}

    def credits(self, name, used, counts):
        now = datetime.date.today().isoformat()
        lines = [f"{name}", f"Made with Texture Pack Merger on {now} for Minecraft {self.version}.",
                 "", "This pack is made of files from these packs. All credit goes to their makers;",
                 "their own licenses (copied into the credits folder where the pack had one) apply.",
                 "Share it only if those licenses allow it.", ""]
        for p in used:
            lines.append(f"- {p.name}  ({counts[p.id]} files)")
            if p.description:
                for d in p.description.splitlines():
                    if d.strip():
                        lines.append(f"    {d.strip()}")
            lines.append(f"    file: {os.path.basename(p.path)}")
        return "\n".join(lines) + "\n"

    # ---- saving the picks ----

    def to_json(self):
        return {"packs": [p.path for p in self.packs], "version": self.version,
                "choices": self.choices, "icon_from": self.icon_from}


def _safe(name):
    return re.sub(r"[^A-Za-z0-9 ._+-]", "", name).strip() or "pack"


def _combine(kind, items):
    """items: [(pack, bytes)] lowest priority first. Returns bytes or None."""
    docs = []
    for p, data in items:
        d = _json(data)
        if not isinstance(d, dict):
            return None
        docs.append(d)
    if kind == "lang":
        out = {}
        for d in docs:
            out.update(d)
    elif kind == "sounds":
        out = {}
        for d in docs:
            for ev, val in d.items():
                if not isinstance(val, dict):
                    continue
                if ev not in out or val.get("replace"):
                    out[ev] = json.loads(json.dumps(val))
                else:
                    merged = dict(out[ev])
                    merged.update({k: v for k, v in val.items() if k != "sounds"})
                    merged["sounds"] = list(out[ev].get("sounds", [])) + list(val.get("sounds", []))
                    merged["replace"] = bool(out[ev].get("replace"))
                    if not merged["replace"]:
                        merged.pop("replace")
                    out[ev] = merged
    elif kind == "font":
        out = dict(docs[-1])
        provs = []
        for d in reversed(docs):  # top pack's providers come first (they win)
            for pr in d.get("providers", []) or []:
                if pr not in provs:
                    provs.append(pr)
        out["providers"] = provs
    elif kind == "atlas":
        out = dict(docs[-1])
        srcs = []
        for d in docs:
            for s in d.get("sources", []) or []:
                if s not in srcs:
                    srcs.append(s)
        out["sources"] = srcs
    else:
        return None
    return (json.dumps(out, indent=1, ensure_ascii=False) + "\n").encode("utf-8")
