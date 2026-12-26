# SPDX-License-Identifier: GPL-3.0-or-later
"""Finds Minecraft on this computer: instances (MCOS launcher, Prism, ATLauncher, the
official launcher), the resource packs in them, and Minecraft's own client jars."""

import glob
import json
import os
import re
import sys

from . import formats


def home():
    return os.path.expanduser("~")


def data_home():
    return os.environ.get("XDG_DATA_HOME") or os.path.join(home(), ".local", "share")


def cache_home():
    return os.environ.get("XDG_CACHE_HOME") or os.path.join(home(), ".cache")


def launcher_dirs():
    """(launcher name, kind, folder) of every launcher that might be installed."""
    d, h = data_home(), home()
    if sys.platform == "win32":
        a = os.environ.get("APPDATA") or os.path.join(h, "AppData", "Roaming")
        return [
            ("ATLauncher", "atl", os.path.join(a, "ATLauncher")),
            ("Prism", "prism", os.path.join(a, "PrismLauncher")),
            ("Minecraft", "vanilla", os.path.join(a, ".minecraft")),
        ]
    if sys.platform == "darwin":
        a = os.path.join(h, "Library", "Application Support")
        return [
            ("ATLauncher", "atl", os.path.join(a, "com.atlauncher.ATLauncher")),
            ("ATLauncher", "atl", os.path.join(a, "ATLauncher")),
            ("Prism", "prism", os.path.join(a, "PrismLauncher")),
            ("Minecraft", "vanilla", os.path.join(a, "minecraft")),
        ]
    return [
        ("MCOS launcher", "atl", os.path.join(d, "mcos-launcher")),
        ("ATLauncher", "atl", os.path.join(d, "atlauncher")),
        ("Prism", "prism", os.path.join(d, "PrismLauncher")),
        ("Prism", "prism", os.path.join(h, ".var/app/org.prismlauncher.PrismLauncher/data/PrismLauncher")),
        ("MultiMC", "prism", os.path.join(h, ".local/share/multimc")),
        ("Minecraft", "vanilla", os.path.join(h, ".minecraft")),
        ("Minecraft", "vanilla", os.path.join(h, ".var/app/com.mojang.Minecraft/.minecraft")),
    ]


class Instance:
    def __init__(self, name, launcher, mcdir, version):
        self.name, self.launcher, self.mcdir, self.version = name, launcher, mcdir, version

    @property
    def short(self):
        """"Survival (1.21.11)"; the version only when the name doesn't already say it."""
        name = "Minecraft launcher" if self.launcher == "Minecraft" else self.name
        if self.version and self.version not in name:
            return f"{name} ({self.version})"
        return name

    @property
    def label(self):
        """short, plus which launcher it's in: "Survival (1.21.11) · Prism"."""
        if self.launcher == "Minecraft":
            return self.short
        return f"{self.short} · {self.launcher}"

    @property
    def resourcepacks(self):
        return os.path.join(self.mcdir, "resourcepacks")


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _prism_version(inst_dir):
    pack = _read_json(os.path.join(inst_dir, "mmc-pack.json")) or {}
    for c in pack.get("components", []) or []:
        if isinstance(c, dict) and c.get("uid") == "net.minecraft":
            return c.get("version") or c.get("cachedVersion")
    return None


def _prism_name(inst_dir):
    try:
        with open(os.path.join(inst_dir, "instance.cfg"), encoding="utf-8", errors="replace") as f:
            for line in f:
                if line.startswith("name="):
                    return line[5:].strip()
    except OSError:
        pass
    return os.path.basename(inst_dir)


def _vanilla_version(mcdir):
    """The version the official launcher played last (its newest release in versions/)."""
    vers = [os.path.basename(p) for p in glob.glob(os.path.join(mcdir, "versions", "*"))
            if re.fullmatch(r"\d+(\.\d+)+", os.path.basename(p))]
    return max(vers, key=formats.version_key) if vers else None


def instances():
    out, seen = [], set()

    def add(inst):
        real = os.path.realpath(inst.mcdir)
        if real in seen or not os.path.isdir(real):
            return
        seen.add(real)
        out.append(inst)

    for launcher, kind, root in launcher_dirs():
        if not os.path.isdir(root):
            continue
        if kind == "atl":
            for d in sorted(glob.glob(os.path.join(root, "instances", "*"))):
                meta = _read_json(os.path.join(d, "instance.json")) or {}
                name = (meta.get("launcher") or {}).get("name") or os.path.basename(d)
                add(Instance(name, launcher, d, meta.get("id")))
        elif kind == "prism":
            for d in sorted(glob.glob(os.path.join(root, "instances", "*"))):
                if not os.path.isfile(os.path.join(d, "instance.cfg")):
                    continue
                mc = os.path.join(d, "minecraft")
                if not os.path.exists(mc):
                    mc = os.path.join(d, ".minecraft")
                # MC OS mirrors launcher instances into hidden Prism as "mcos-NAME", with the
                # same minecraft folder; those are skipped above by their real path
                add(Instance(_prism_name(d), launcher, mc, _prism_version(d)))
        else:
            add(Instance("Minecraft", launcher, root, _vanilla_version(root)))
    return out


def installed_packs(insts=None):
    """[(path, [instance labels])] of resource packs in every instance, each pack once."""
    found = {}
    for inst in insts if insts is not None else instances():
        try:
            names = sorted(os.listdir(inst.resourcepacks))
        except OSError:
            continue
        for n in names:
            p = os.path.join(inst.resourcepacks, n)
            if n.startswith("."):
                continue
            if os.path.isdir(p):
                if not (os.path.isfile(os.path.join(p, "pack.mcmeta")) or
                        os.path.isdir(os.path.join(p, "assets"))):
                    continue
                key = ("dir", n)
            elif n.lower().endswith(".zip"):
                try:
                    key = ("zip", n, os.path.getsize(p))
                except OSError:
                    continue
            else:
                continue
            if key not in found:
                found[key] = (p, [])
            if inst.short not in found[key][1]:
                found[key][1].append(inst.short)
    return sorted(found.values(), key=lambda x: os.path.basename(x[0]).lower())


def own_jar_dir():
    return os.path.join(cache_home(), "texture-pack-merger", "minecraft")


def client_jars():
    """{version: path} of Minecraft client jars on this computer."""
    out = {}
    for launcher, kind, root in launcher_dirs():
        if kind == "atl":
            pats = [os.path.join(root, "libraries/net/minecraft/client/*/client-*.jar")]
        elif kind == "prism":
            pats = [os.path.join(root, "libraries/com/mojang/minecraft/*/minecraft-*-client.jar")]
        else:
            pats = [os.path.join(root, "versions/*/*.jar")]
        for pat in pats:
            for p in glob.glob(pat):
                v = os.path.basename(os.path.dirname(p))
                if kind == "vanilla" and os.path.basename(p) != v + ".jar":
                    continue
                if re.fullmatch(r"\d+(\.\d+)+", v) and os.path.getsize(p) > 1_000_000:
                    out.setdefault(v, p)
    for p in glob.glob(os.path.join(own_jar_dir(), "*.jar")):
        v = os.path.basename(p)[:-4]
        out.setdefault(v, p)
    return out


def jar_format(path):
    """Resource pack format (major, minor) written in a client jar's version.json."""
    import zipfile
    try:
        with zipfile.ZipFile(path) as z:
            info = json.loads(z.read("version.json"))
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        return None
    p = info.get("pack_version")
    if isinstance(p, int):
        return (p, 0)
    if isinstance(p, dict):
        if "resource" in p:
            return (int(p["resource"]), 0)
        if "resource_major" in p:
            return (int(p["resource_major"]), int(p.get("resource_minor", 0)))
    return None


def best_jar(version, jars=None):
    """(version, path) of the client jar closest to version, or (None, None)."""
    jars = client_jars() if jars is None else jars
    if not jars:
        return None, None
    if version in jars:
        return version, jars[version]
    fmt = formats.format_of(version)
    same = [v for v in jars if formats.format_of(v) and fmt and formats.format_of(v)[0] == fmt[0]]
    if same:
        v = max(same, key=formats.version_key)
        return v, jars[v]
    key = formats.version_key(version or "0")
    v = min(jars, key=lambda x: abs(_num(formats.version_key(x)) - _num(key)))
    return v, jars[v]


def _num(k):
    k = (k + [0, 0, 0])[:3]
    return k[0] * 1_000_000 + k[1] * 1000 + k[2]


def download_client_jar(version, progress=None):
    """Gets Minecraft's client jar for version from Mojang (like any launcher does), into
    this app's cache. Only used to show the default textures next to the packs' ones."""
    import urllib.request
    man = json.load(urllib.request.urlopen(
        "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json", timeout=30))
    url = next((v["url"] for v in man["versions"] if v["id"] == version), None)
    if not url:
        raise ValueError(f"Mojang has no Minecraft {version}.")
    meta = json.load(urllib.request.urlopen(url, timeout=30))
    dl = meta["downloads"]["client"]
    os.makedirs(own_jar_dir(), exist_ok=True)
    dest = os.path.join(own_jar_dir(), f"{version}.jar")
    tmp = dest + ".part"
    with urllib.request.urlopen(dl["url"], timeout=60) as r, open(tmp, "wb") as f:
        total = int(r.headers.get("Content-Length") or dl.get("size") or 0)
        done = 0
        while True:
            chunk = r.read(1 << 16)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    import hashlib
    h = hashlib.sha1()
    with open(tmp, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    if dl.get("sha1") and h.hexdigest() != dl["sha1"]:
        os.unlink(tmp)
        raise ValueError("The download was damaged. Try again.")
    os.replace(tmp, dest)
    return dest
