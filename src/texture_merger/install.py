# SPDX-License-Identifier: GPL-3.0-or-later
"""Putting a made pack into a Minecraft instance and turning it on there."""

import json
import os
import shutil
import zipfile

MARK = "Made with Texture Pack Merger"


def is_ours(zip_path):
    try:
        with zipfile.ZipFile(zip_path) as z:
            return MARK.encode() in z.read("credits.txt")
    except (OSError, KeyError, zipfile.BadZipFile):
        return False


def install(made_zip, inst):
    """Copies made_zip into inst's resourcepacks folder and turns it on (on top) in its
    options.txt. Returns the copied file's path."""
    os.makedirs(inst.resourcepacks, exist_ok=True)
    dest = os.path.join(inst.resourcepacks, os.path.basename(made_zip))
    if os.path.realpath(dest) != os.path.realpath(made_zip):
        tmp = dest + ".part"
        shutil.copyfile(made_zip, tmp)
        os.replace(tmp, dest)
    enable(inst.mcdir, os.path.basename(dest))
    return dest


def enable(mcdir, filename):
    opts = os.path.join(mcdir, "options.txt")
    entry = "file/" + filename
    lines = []
    try:
        with open(opts, encoding="utf-8", errors="surrogateescape") as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        pass
    found = False
    for i, line in enumerate(lines):
        if line.startswith("resourcePacks:"):
            found = True
            try:
                packs = json.loads(line[len("resourcePacks:"):])
                if not isinstance(packs, list):
                    raise ValueError
            except ValueError:
                packs = ["vanilla"]
            packs = [p for p in packs if p != entry] + [entry]  # last = on top
            lines[i] = "resourcePacks:" + json.dumps(packs, separators=(",", ":"))
        elif line.startswith("incompatibleResourcePacks:"):
            try:
                inc = json.loads(line[len("incompatibleResourcePacks:"):])
                if isinstance(inc, list) and entry in inc:
                    inc.remove(entry)
                    lines[i] = "incompatibleResourcePacks:" + json.dumps(inc, separators=(",", ":"))
            except ValueError:
                pass
    if not found:
        lines.append("resourcePacks:" + json.dumps(["vanilla", entry], separators=(",", ":")))
    if os.path.exists(opts):
        shutil.copyfile(opts, opts + ".before-texture-pack-merger")
    tmp = opts + ".part"
    with open(tmp, "w", encoding="utf-8", errors="surrogateescape") as f:
        f.write("\n".join(lines) + "\n")
    os.replace(tmp, opts)
