# SPDX-License-Identifier: GPL-3.0-or-later
"""Two small made-up packs for test.mjs: test-packs.py FOLDER"""
import json
import os
import struct
import sys
import zipfile
import zlib


def png(w, h, f):
    raw = b"".join(b"\0" + b"".join(bytes(f(x, y)) for x in range(w)) for y in range(h))
    part = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))  # noqa: E731
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)) + part(b"IDAT", zlib.compress(raw)) + part(b"IEND", b"")


def pack(name, tint, blocks):
    with zipfile.ZipFile(os.path.join(sys.argv[1], name + ".zip"), "w") as z:
        z.writestr("pack.mcmeta", json.dumps({"pack": {"pack_format": 75, "description": name + ", for testing"}}))
        z.writestr("pack.png", png(16, 16, lambda x, y: (*tint, 255)))
        for i, b in enumerate(blocks):
            speck = lambda x, y: tuple(max(0, min(255, c + ((x * 7 + y * 13 + i * 5) * 31 % 61) - 30)) for c in tint) + (255,)  # noqa: E731
            z.writestr(f"assets/minecraft/textures/{b}.png", png(16, 48 if "fire" in b else 16, speck))


os.makedirs(sys.argv[1], exist_ok=True)
pack("Warm stones", (190, 110, 70), ["block/stone", "block/dirt", "block/oak_planks", "item/diamond", "block/fire_0"])
pack("Cold stones", (70, 120, 190), ["block/stone", "block/dirt", "block/ice", "item/diamond", "item/snowball", "entity/pig/pig"])
