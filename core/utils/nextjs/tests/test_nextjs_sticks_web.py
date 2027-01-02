#!/usr/bin/env python3
# Copyright (c) 2026 ROKCT INTELLIGENCE (PTY) LTD
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published
# by the Free Software Foundation, version 3.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.
"""usesticks.com's list takes every SDK (Ray 2026-12-23): the name ending in _web is found, an SDK joins with its own block
only, and tools/check_sticks_web.py says when something is missing."""

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

UTILS = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ROOT = os.path.dirname(os.path.dirname(UTILS))


def load(name, *path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, *path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CHECK = load("check_sticks_web_test", "tools", "check_sticks_web.py")


class Folder(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.at = tmp.name

    def write(self, path, text=""):
        path = os.path.join(self.at, path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text if isinstance(text, str) else json.dumps(text))

    def sdk(self, where, name, pages=(), block=None):
        self.write(
            f"{where}/nextjs/manifest.json",
            {
                "name": name,
                "version": "1.0.0",
                **({"app_type": {"sticks": block}} if block else {}),
            },
        )
        self.write(f"{where}/nextjs/install.py")
        for page in pages:
            self.write(f"{where}/nextjs/templates/{page}/page.tsx")


class TheCheck(Folder):
    BLOCK = {
        "common": False,
        "installs": [
            {"from": "templates/sticks/app/handson/quotes", "to": "app/handson/quotes"}
        ],
    }

    def said(self, **template):
        base = {
            "sdks": [{"name": "erp_sdk", "own_block_only": True}],
            "waiting": {"erp_sdk": {"pages": 1, "queue": 346}},
            "not_on_the_site": {"bets_sdk": "Ray"},
        }
        return CHECK.problems(self.at, {**base, **template})

    def setUp(self):
        super().setUp()
        self.sdk(
            "pay/erp",
            "erp_sdk",
            ["app/handson/old", "sticks/app/handson/quotes"],
            self.BLOCK,
        )
        self.sdk("commerce/bets", "bets_sdk", ["app/bets"])

    def test_a_list_that_says_everything(self):
        self.assertEqual(self.said(), [])

    def test_a_new_sdk_that_nobody_listed(self):
        self.sdk("zones/map", "map_sdk", ["app/map"])
        (line,) = self.said()
        self.assertIn("map_sdk has web pages and is not on usesticks.com's list", line)

    def test_a_repo_that_is_one_sdk(self):
        self.sdk("designer", "studio_sdk", ["app/studio"])
        self.assertEqual(len(self.said()), 1)

    def test_a_new_page_that_nobody_counted(self):
        self.write("pay/erp/nextjs/templates/app/handson/older/page.tsx")
        self.assertIn(
            "1 page(s) are not on usesticks.com and nobody said so", self.said()[0]
        )

    def test_a_page_that_joined_is_taken_off_the_count(self):
        self.assertIn(
            "only 1 page(s) still wait",
            self.said(waiting={"erp_sdk": {"pages": 2, "queue": 346}})[0],
        )

    def test_a_page_on_its_way_is_right_before_and_after_its_merge(self):
        coming = {"pages": 1, "pr": "agent #1"}
        self.assertEqual(
            self.said(
                waiting={"erp_sdk": {"pages": 1, "queue": 346, "coming": coming}}
            ),
            [],
        )  # not merged yet
        self.assertEqual(
            self.said(
                waiting={"erp_sdk": {"pages": 0, "queue": 346, "coming": coming}}
            ),
            [],
        )  # merged
        self.assertIn(
            "1 page(s) are not on usesticks.com",
            self.said(waiting={"erp_sdk": {"pages": 0, "queue": 346}})[0],
        )
        self.assertIn(
            "only 1 page(s) still wait",
            self.said(
                waiting={"erp_sdk": {"pages": 2, "queue": 346, "coming": coming}}
            )[0],
        )
        self.assertIn(
            "name its pull request",
            self.said(
                waiting={"erp_sdk": {"pages": 1, "queue": 346, "coming": {"pages": 1}}}
            )[0],
        )

    def test_what_waits_has_its_queue_item(self):
        self.assertIn("no queue item", self.said(waiting={"erp_sdk": {"pages": 1}})[0])

    def test_an_sdk_that_went(self):
        self.assertIn(
            "gone_sdk",
            self.said(
                sdks=[{"name": "erp_sdk", "own_block_only": True}, {"name": "gone_sdk"}]
            )[0],
        )

    def test_the_real_list_leaves_out_only_what_ray_named(self):
        with open(CHECK.TEMPLATE, encoding="utf-8") as f:
            real = json.load(f)
        self.assertEqual(list(real["not_on_the_site"]), ["betassist_sdk"])
        self.assertNotIn("betassist_sdk", [s["name"] for s in real["sdks"]])
        self.assertTrue(
            all(
                isinstance(w["pages"], int) and w["queue"]
                for w in real["waiting"].values()
            )
        )


class TheComposer(Folder):
    def setUp(self):
        super().setUp()
        sys.path.insert(0, os.path.join(UTILS, "nextjs"))
        self.addCleanup(sys.path.pop, 0)
        self.composer = load(
            "sdk_composer_sticks_web_test", "core", "utils", "nextjs", "sdk_composer.py"
        )
        patch = mock.patch.object(self.composer, "PROJECT_ROOT", self.at)
        patch.start()
        self.addCleanup(patch.stop)
        self.write(".rokct/config/app_type", "sticks\n")

    def cached(self, name, pages, block=None):
        self.sdk(f".rokct/cache/{name}", f"{name}_sdk", pages, block)
        folder = os.path.join(self.at, ".rokct", "cache", name)
        for entry in os.listdir(os.path.join(folder, "nextjs")):
            os.rename(
                os.path.join(folder, "nextjs", entry), os.path.join(folder, entry)
            )
        os.rmdir(os.path.join(folder, "nextjs"))
        return {
            "name": f"{name}_sdk",
            "own_block_only": name != "base",
            "home_sdk": False,
        }

    def lists(self, **names):
        """composer.json's list after the composer looked, with these lists in the registry."""
        core = mock.Mock(
            spec=[
                "NEXTJS_COMPOSER_TEMPLATES_REL",
                "fetch_composer_template",
                "resolve_composer_config",
            ]
        )
        core.fetch_composer_template = lambda name, root, rel: (
            (json.dumps({"sdks": [{"name": names[name]}]}), "here")
            if name in names
            else (None, None)
        )
        core.resolve_composer_config.return_value = "the plain way"
        with mock.patch.object(self.composer, "load_composer_core", lambda: core):
            return self.composer.resolve_composer_config()

    def test_a_website_finds_its_web_list_first(self):
        self.assertIs(self.lists(sticks_web="web_sdk", sticks="old_sdk"), True)
        with open(os.path.join(self.at, "composer.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["sdks"], [{"name": "web_sdk"}])

    def test_without_a_web_list_nothing_changes(self):
        self.assertEqual(self.lists(sticks="old_sdk"), "the plain way")

    def test_an_sdk_joins_with_what_its_block_names_and_nothing_else(self):
        sdks = [
            self.cached("base", ["app/admin"]),
            self.cached(
                "erp", ["app/handson/old", "sticks/app/handson/quotes"], TheCheck.BLOCK
            ),
            self.cached("crm", ["app/handson/leads"]),
        ]
        self.write("composer.json", {"sdks": [dict(s, enabled=True) for s in sdks]})
        kept = self.composer.made_for_this_site(sdks)
        self.assertEqual([s["name"] for s in kept], ["base_sdk", "erp_sdk"])
        there = {
            os.path.relpath(
                os.path.join(at, f), os.path.join(self.at, ".rokct", "cache")
            ).replace(os.sep, "/")
            for at, _, files in os.walk(os.path.join(self.at, ".rokct", "cache"))
            for f in files
        }
        self.assertEqual(
            there,
            {
                "base/install.py",
                "base/manifest.json",
                "base/templates/app/admin/page.tsx",
                "erp/install.py",
                "erp/manifest.json",
                "erp/templates/sticks/app/handson/quotes/page.tsx",
            },
        )
        with open(os.path.join(self.at, "composer.json"), encoding="utf-8") as f:
            self.assertEqual(
                [s["enabled"] for s in json.load(f)["sdks"]], [True, True, False]
            )


if __name__ == "__main__":
    unittest.main()
