# SPDX-License-Identifier: GPL-3.0-or-later
"""Modrinth: only resource packs are asked for, and the right file is picked (no network)."""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from texture_merger import modrinth  # noqa: E402


class TestModrinth(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self._get = modrinth._get

    def tearDown(self):
        modrinth._get = self._get

    def fake(self, answers):
        def get(path, params=None, timeout=20):
            self.calls.append((path, params or {}))
            return answers.pop(0)
        modrinth._get = get

    def test_search_is_resource_packs_only(self):
        self.fake([{"hits": [{"project_type": "resourcepack", "title": "A"},
                             {"project_type": "mod", "title": "B"}], "total_hits": 2}])
        hits, total = modrinth.search("x", "1.21.11", sizes=["32x"])
        self.assertEqual([h["title"] for h in hits], ["A"])
        facets = json.loads(self.calls[0][1]["facets"])
        self.assertIn(["project_type:resourcepack"], facets)
        self.assertIn(["versions:1.21.11"], facets)
        self.assertIn(["categories:32x"], facets)

    def test_pick_version(self):
        vers = [{"version_type": "beta", "files": [{"filename": "new.zip", "primary": True}]},
                {"version_type": "release", "files": [{"filename": "notes.txt"},
                                                      {"filename": "rel.zip"}]}]
        self.fake([vers])
        v, f, exact = modrinth.pick_version("id", "1.21.11")
        self.assertEqual(f["filename"], "rel.zip")
        self.assertTrue(exact)
        # nothing for that version: newest of any version, and says so
        self.fake([[], [{"version_type": "release", "files": [{"filename": "old.zip"}]}]])
        v, f, exact = modrinth.pick_version("id", "1.21.11")
        self.assertEqual(f["filename"], "old.zip")
        self.assertFalse(exact)

    def test_icon_only_from_modrinth(self):
        self.assertIsNone(modrinth.icon("https://example.com/x.png"))
        self.assertIsNone(modrinth.icon("https://modrinth.com.evil.example/x.png"))


if __name__ == "__main__":
    unittest.main()
