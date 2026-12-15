#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Writes data/formats.json: the resource pack format of every Minecraft release since 1.13.

It reads only version.json out of each of Mojang's client jars (HTTP range requests, a few
KB per version), so nothing of Minecraft's is downloaded whole or kept.

    tools/gen-formats.py [data/formats.json]
"""

import io
import json
import os
import sys
import urllib.request
import zipfile

MANIFEST = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"


class RangeFile(io.RawIOBase):
    """A file on a web server, read in pieces."""

    def __init__(self, url):
        self.url, self.pos = url, 0
        head = urllib.request.urlopen(urllib.request.Request(url, method="HEAD"))
        self.size = int(head.headers["Content-Length"])

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, off, whence=0):
        self.pos = off if whence == 0 else self.pos + off if whence == 1 else self.size + off
        return self.pos

    def readinto(self, buf):
        if self.pos >= self.size or not len(buf):
            return 0
        end = min(self.size, self.pos + len(buf)) - 1
        req = urllib.request.Request(self.url, headers={"Range": f"bytes={self.pos}-{end}"})
        data = urllib.request.urlopen(req).read()
        buf[:len(data)] = data
        self.pos += len(data)
        return len(data)


def pack_format(info):
    p = info.get("pack_version")
    if isinstance(p, int):
        return [p, 0]
    if "resource" in p:
        return [p["resource"], 0]
    return [p["resource_major"], p.get("resource_minor", 0)]


def main():
    out_path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        os.path.dirname(__file__), "..", "data", "formats.json")
    manifest = json.load(urllib.request.urlopen(MANIFEST))
    rows = []
    for v in manifest["versions"]:
        if v["type"] != "release":
            continue
        if v["id"].startswith("1.12"):
            break
        meta = json.load(urllib.request.urlopen(v["url"]))
        jar = zipfile.ZipFile(io.BufferedReader(RangeFile(meta["downloads"]["client"]["url"]), 1 << 16))
        try:
            fmt = pack_format(json.loads(jar.read("version.json")))
        except KeyError:
            fmt = [4, 0]  # 1.13.x has no version.json; it is format 4
        print(v["id"], fmt, flush=True)
        rows.append((v["id"], fmt))
    write(out_path, rows)


def write(path, rows):
    lines = ",\n".join(f'  [{json.dumps(v)}, [{f[0]}, {f[1]}]]' for v, f in rows)
    with open(path, "w") as f:
        f.write('{\n"_note": "Resource pack format of each Minecraft release (newest first), '
                'read from Mojang\'s client jars by tools/gen-formats.py.",\n'
                f'"versions": [\n{lines}\n]\n}}\n')


if __name__ == "__main__":
    main()
