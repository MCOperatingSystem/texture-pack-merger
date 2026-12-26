# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests with small made-up packs (no Minecraft files needed)."""

import io
import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from texture_merger import finder, formats, install, merge, packs  # noqa: E402

T = "assets/minecraft/textures/"


def make_zip(path, files, prefix=""):
    with zipfile.ZipFile(path, "w") as z:
        for name, data in files.items():
            if isinstance(data, (dict, list)):
                data = json.dumps(data)
            z.writestr(prefix + name, data)
    return path


def mcmeta(fmt=75, **extra):
    d = {"pack": {"description": "test", "pack_format": fmt}}
    d.update(extra)
    return d


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir)

    def zip(self, name, files, prefix=""):
        return make_zip(os.path.join(self.dir, name), files, prefix)

    def project(self, *paths, version="1.21.11"):
        pr = merge.Project()
        pr.set_version(version)
        for p in paths:
            pr.packs += packs.open_packs(p)
        return pr

    def build(self, pr):
        out = os.path.join(self.dir, "out.zip")
        res = pr.write(out, "Test")
        with open(out, "rb") as f:
            return zipfile.ZipFile(io.BytesIO(f.read())), res


class TestFormats(unittest.TestCase):
    def test_versions(self):
        self.assertEqual(formats.format_of("1.21.11"), (75, 0))
        self.assertEqual(formats.format_of("1.20.1"), (15, 0))
        self.assertEqual(formats.format_of("1.13"), (4, 0))
        self.assertIsNotNone(formats.format_of("99.1"))  # newer than the list: newest known

    def test_mcmeta_new_and_old(self):
        new = json.loads(formats.mcmeta_for((75, 0), "x"))["pack"]
        self.assertEqual(new["min_format"], [75, 0])
        self.assertEqual(new["max_format"], [75, 0])
        self.assertNotIn("pack_format", new)
        old = json.loads(formats.mcmeta_for((34, 0), "x"))["pack"]
        self.assertEqual(old, {"description": "x", "pack_format": 34})

    def test_ranges(self):
        r = formats.entry_range({"min_format": 15, "max_format": 75})
        self.assertTrue(formats.in_range((75, 0), r))
        self.assertTrue(formats.in_range((15, 3), r))
        self.assertFalse(formats.in_range((84, 0), r))
        r = formats.entry_range({"formats": {"min_inclusive": 22, "max_inclusive": 34}})
        self.assertTrue(formats.in_range((34, 0), r))
        self.assertFalse(formats.in_range((42, 0), r))
        r = formats.entry_range({"formats": [42, 75]})
        self.assertTrue(formats.in_range((46, 0), r))
        r = formats.entry_range({"min_format": [63, 0], "max_format": [75, 0]})
        self.assertTrue(formats.in_range((75, 0), r))
        self.assertFalse(formats.in_range((75, 1), r))

    def test_text(self):
        self.assertEqual(formats.text_of([{"text": "§aA"}, {"text": "B", "extra": ["C"]}]), "ABC")


class TestPacks(Base):
    def test_zip_in_folder_and_folder_pack(self):
        z = self.zip("a.zip", {"pack.mcmeta": mcmeta(), T + "block/stone.png": b"x"}, prefix="My Pack/")
        p = packs.open_packs(z)[0]
        self.assertIn(T + "block/stone.png", p.effective((75, 0)))
        d = os.path.join(self.dir, "folderpack")
        os.makedirs(os.path.join(d, "assets/minecraft/textures/item"))
        open(os.path.join(d, "assets/minecraft/textures/item/stick.png"), "wb").write(b"s")
        open(os.path.join(d, "pack.mcmeta"), "w").write("{\"pack\":{\"pack_format\":34,\"description\":\"d\",}}")
        p = packs.open_packs(d)[0]
        self.assertEqual(p.read(T + "item/stick.png"), b"s")
        self.assertEqual(p.range[0][0], 34)  # trailing comma forgiven

    def test_zip_of_zips(self):
        inner1 = io.BytesIO()
        make_zip(inner1, {"pack.mcmeta": mcmeta(), T + "block/a.png": b"1"})
        inner2 = io.BytesIO()
        make_zip(inner2, {"pack.mcmeta": mcmeta(), T + "block/b.png": b"2"})
        outer = self.zip("bundle.zip", {"One.zip": inner1.getvalue(), "Two.zip": inner2.getvalue()})
        ps = packs.open_packs(outer)
        self.assertEqual([p.name for p in ps], ["One", "Two"])

    def test_not_a_pack(self):
        z = self.zip("junk.zip", {"readme.txt": "hi"})
        with self.assertRaises(packs.NotAPack):
            packs.open_packs(z)
        bad = os.path.join(self.dir, "bad.zip")
        open(bad, "wb").write(b"PK\x03\x04garbage")
        with self.assertRaises(packs.NotAPack):
            packs.open_packs(bad)

    def test_overlays(self):
        z = self.zip("o.zip", {
            "pack.mcmeta": mcmeta(34, overlays={"entries": [
                {"directory": "new", "formats": [42, 75]},
                {"directory": "newest", "min_format": 75, "max_format": 75}]}),
            T + "block/a.png": b"base",
            "new/" + T + "block/a.png": b"new",
            "newest/" + T + "block/b.png": b"newest"})
        p = packs.open_packs(z)[0]
        e = p.effective((34, 0))
        self.assertEqual(p.read_key(e[T + "block/a.png"]), b"base")
        self.assertNotIn(T + "block/b.png", e)
        e = p.effective((75, 0))
        self.assertEqual(p.read_key(e[T + "block/a.png"]), b"new")
        self.assertIn(T + "block/b.png", e)


class TestMerge(Base):
    def two(self):
        a = self.zip("A.zip", {"pack.mcmeta": mcmeta(), "pack.png": b"iconA",
                               T + "block/stone.png": b"A-stone",
                               T + "block/water.png": b"A-water",
                               T + "block/water.png.mcmeta": b'{"animation":{}}',
                               T + "item/stick.png": b"A-stick",
                               "assets/minecraft/models/block/stone.json": b"A-model",
                               "LICENSE.txt": b"A license"})
        b = self.zip("B.zip", {"pack.mcmeta": mcmeta(), T + "block/stone.png": b"B-stone",
                               T + "block/water.png": b"B-water",
                               T + "block/dirt.png": b"B-dirt",
                               "assets/minecraft/models/block/stone.json": b"B-model"})
        return a, b

    def test_priority_and_picks(self):
        a, b = self.two()
        pr = self.project(a, b)
        z, res = self.build(pr)
        self.assertEqual(z.read(T + "block/stone.png"), b"A-stone")
        self.assertEqual(z.read(T + "block/dirt.png"), b"B-dirt")
        self.assertEqual(z.read("assets/minecraft/models/block/stone.json"), b"A-model")
        self.assertEqual(z.read(T + "block/water.png.mcmeta"), b'{"animation":{}}')
        self.assertEqual(z.read("pack.png"), b"iconA")
        self.assertIn(b"A license", z.read("credits/A/LICENSE.txt"))
        credits = z.read("credits.txt").decode()
        self.assertIn("A", credits)
        self.assertIn("B", credits)
        self.assertTrue(install.is_ours(os.path.join(self.dir, "out.zip")))
        # pick B's water: its animation file must not come along from A
        pr.pick(T + "block/water.png", pr.packs[1].id)
        pr.pick(T + "item/stick.png", merge.DEFAULT)
        z, _ = self.build(pr)
        self.assertEqual(z.read(T + "block/water.png"), b"B-water")
        self.assertNotIn(T + "block/water.png.mcmeta", z.namelist())
        self.assertNotIn(T + "item/stick.png", z.namelist())

    def test_pick_many_and_reorder(self):
        a, b = self.two()
        pr = self.project(a, b)
        blocks = [t for t in pr.textures() if merge.category(t) == "Blocks"]
        n = pr.pick_many(blocks, pr.packs[1].id)
        self.assertEqual(n, 3)  # B has stone, water, dirt
        self.assertEqual(pr.winner(T + "item/stick.png").name, "A")
        pr.packs.reverse()
        pr.changed()
        pr.unpick(blocks)
        self.assertEqual(pr.winner(T + "block/stone.png").name, "B")

    def test_combined_files(self):
        a = self.zip("A.zip", {"pack.mcmeta": mcmeta(),
                               "assets/minecraft/lang/en_us.json": {"a": "A", "both": "A"},
                               "assets/minecraft/atlases/blocks.json": {"sources": [{"type": "directory", "source": "a"}]},
                               "assets/minecraft/sounds.json": {"x": {"sounds": ["a1"]}},
                               "assets/minecraft/font/default.json": {"providers": [{"type": "a"}]}})
        b = self.zip("B.zip", {"pack.mcmeta": mcmeta(),
                               "assets/minecraft/lang/en_us.json": {"b": "B", "both": "B"},
                               "assets/minecraft/atlases/blocks.json": {"sources": [{"type": "directory", "source": "b"}]},
                               "assets/minecraft/sounds.json": {"x": {"sounds": ["b1"]}, "y": {"replace": True, "sounds": ["b2"]}},
                               "assets/minecraft/font/default.json": {"providers": [{"type": "b"}]}})
        z, _ = self.build(self.project(a, b))
        lang = json.loads(z.read("assets/minecraft/lang/en_us.json"))
        self.assertEqual(lang, {"a": "A", "b": "B", "both": "A"})
        atlas = json.loads(z.read("assets/minecraft/atlases/blocks.json"))
        self.assertEqual([s["source"] for s in atlas["sources"]], ["b", "a"])
        sounds = json.loads(z.read("assets/minecraft/sounds.json"))
        self.assertEqual(sounds["x"]["sounds"], ["b1", "a1"])
        self.assertTrue(sounds["y"]["replace"])
        font = json.loads(z.read("assets/minecraft/font/default.json"))
        self.assertEqual(font["providers"], [{"type": "a"}, {"type": "b"}])

    def test_broken_json_falls_back(self):
        a = self.zip("A.zip", {"pack.mcmeta": mcmeta(), "assets/minecraft/lang/en_us.json": b"{broken"})
        b = self.zip("B.zip", {"pack.mcmeta": mcmeta(), "assets/minecraft/lang/en_us.json": {"b": "B"}})
        z, _ = self.build(self.project(a, b))
        self.assertEqual(z.read("assets/minecraft/lang/en_us.json"), b"{broken")

    def test_ctm_folders_stay_whole(self):
        ctm = "assets/minecraft/optifine/ctm/glass/"
        a = self.zip("A.zip", {"pack.mcmeta": mcmeta(), ctm + "0.png": b"A0", ctm + "glass.properties": b"A"})
        b = self.zip("B.zip", {"pack.mcmeta": mcmeta(), ctm + "0.png": b"B0", ctm + "1.png": b"B1",
                               ctm + "glass.properties": b"B"})
        z, _ = self.build(self.project(a, b))
        self.assertEqual(z.read(ctm + "0.png"), b"A0")
        self.assertNotIn(ctm + "1.png", z.namelist())

    def test_format_written(self):
        a, b = self.two()
        z, _ = self.build(self.project(a, b, version="1.20.1"))
        self.assertEqual(json.loads(z.read("pack.mcmeta"))["pack"]["pack_format"], 15)

    @unittest.skipUnless(sys.platform == "win32", "only Windows locks open files")
    def test_pack_in_use(self):
        pr = self.project(self.zip("p.zip", {"pack.mcmeta": mcmeta(), T + "block/a.png": b"1"}))
        self.build(pr)
        with open(os.path.join(self.dir, "out.zip"), "rb"):
            with self.assertRaisesRegex(PermissionError, "Close Minecraft"):
                self.build(pr)

    def test_overlay_flattened(self):
        p = self.zip("O.zip", {"pack.mcmeta": mcmeta(34, overlays={"entries": [
            {"directory": "ov", "formats": [42, 99]}]}),
            T + "block/a.png": b"old", "ov/" + T + "block/a.png": b"new"})
        z, _ = self.build(self.project(p, version="1.21.4"))
        self.assertEqual(z.read(T + "block/a.png"), b"new")
        self.assertFalse(any(n.startswith("ov/") for n in z.namelist()))
        z, _ = self.build(self.project(p, version="1.21.1"))
        self.assertEqual(z.read(T + "block/a.png"), b"old")


class TestInstall(Base):
    def test_enable(self):
        mc = os.path.join(self.dir, "mc")
        os.makedirs(mc)
        with open(os.path.join(mc, "options.txt"), "w") as f:
            f.write('version:4440\nresourcePacks:["vanilla","file/other.zip"]\n'
                    'incompatibleResourcePacks:["file/Mine.zip"]\nlang:en_us\n')
        install.enable(mc, "Mine.zip")
        install.enable(mc, "Mine.zip")  # twice: still once
        text = open(os.path.join(mc, "options.txt")).read()
        self.assertIn('resourcePacks:["vanilla","file/other.zip","file/Mine.zip"]', text)
        self.assertIn("incompatibleResourcePacks:[]", text)
        self.assertIn("lang:en_us", text)
        mc2 = os.path.join(self.dir, "fresh")
        os.makedirs(mc2)
        install.enable(mc2, "Mine.zip")
        self.assertEqual(open(os.path.join(mc2, "options.txt")).read(),
                         'resourcePacks:["vanilla","file/Mine.zip"]\n')


class TestFinder(Base):
    @unittest.skipUnless(sys.platform == "win32", "Windows' folders")
    def test_windows(self):
        old, os.environ["APPDATA"] = os.environ["APPDATA"], self.dir
        try:
            os.makedirs(os.path.join(self.dir, ".minecraft", "versions", "1.21.11"))
            prism = os.path.join(self.dir, "PrismLauncher", "instances", "Mine")
            os.makedirs(os.path.join(prism, "minecraft"))
            open(os.path.join(prism, "instance.cfg"), "w").write("name=My world\n")
            self.assertEqual([(i.name, i.launcher) for i in finder.instances()],
                             [("My world", "Prism"), ("Minecraft", "Minecraft")])
        finally:
            os.environ["APPDATA"] = old

    @unittest.skipUnless(sys.platform == "darwin", "a Mac's folders")
    def test_mac(self):
        old, os.environ["HOME"] = os.environ["HOME"], self.dir
        try:
            support = os.path.join(self.dir, "Library", "Application Support")
            os.makedirs(os.path.join(support, "minecraft", "versions", "1.21.11"))
            prism = os.path.join(support, "PrismLauncher", "instances", "Mine")
            os.makedirs(os.path.join(prism, "minecraft"))
            with open(os.path.join(prism, "instance.cfg"), "w") as f:
                f.write("name=My world\n")
            self.assertEqual([(i.name, i.launcher) for i in finder.instances()],
                             [("My world", "Prism"), ("Minecraft", "Minecraft")])
        finally:
            os.environ["HOME"] = old

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux' folders")
    def test_instances(self):
        home = self.dir
        os.environ["HOME"] = home
        os.environ.pop("XDG_DATA_HOME", None)
        os.environ.pop("XDG_CACHE_HOME", None)
        share = os.path.join(home, ".local/share")
        inst = os.path.join(share, "mcos-launcher/instances/Survival")
        os.makedirs(os.path.join(inst, "resourcepacks"))
        json.dump({"id": "1.21.11", "launcher": {"name": "Survival"}}, open(os.path.join(inst, "instance.json"), "w"))
        self.zip(os.path.join(inst, "resourcepacks", "P.zip"), {"pack.mcmeta": mcmeta()})
        prism = os.path.join(share, "PrismLauncher/instances/mcos-Survival")
        os.makedirs(prism)
        open(os.path.join(prism, "instance.cfg"), "w").write("name=mcos-Survival\n")
        os.symlink(inst, os.path.join(prism, "minecraft"))
        jar = os.path.join(share, "mcos-launcher/libraries/net/minecraft/client/1.21.11/client-1.21.11.jar")
        os.makedirs(os.path.dirname(jar))
        with open(jar, "wb") as f:
            f.write(b"0" * 1_100_000)
        found = finder.instances()
        self.assertEqual([i.name for i in found], ["Survival"])  # Prism's mirror not twice
        self.assertEqual(found[0].version, "1.21.11")
        self.assertEqual(len(finder.installed_packs(found)), 1)
        self.assertEqual(finder.best_jar("1.21.11")[0], "1.21.11")
        self.assertEqual(finder.best_jar("1.21.10")[0], "1.21.11")


if __name__ == "__main__":
    unittest.main()
