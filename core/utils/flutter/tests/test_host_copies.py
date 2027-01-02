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

"""An app's own copy of an SDK's native file must not fall behind unseen.

Background: the installers never overwrite a file that is already in the app
shell, and nobody saw their warning. An old copy of Android's apk_paths.xml
went out in Sticks four times, and its in-app update could not install
(2026-12-22). These tests pin what a compose does about it now:

  * the installer records each native file that differs from its template
  * an app that keeps .rokct/config/own_files.json fails to compose on a
    difference it has not listed, and on a listed one whose template moved on
  * an app without that list composes as before and gets one line about it

Run:  python -m pytest core/utils/flutter/tests -q
  or: python core/utils/flutter/tests/test_host_copies.py
"""

import hashlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock
from contextlib import redirect_stderr, redirect_stdout

_SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_counter = 0

PATHS = "android/app/src/main/res/xml/apk_paths.xml"
COLOURS = "android/app/src/main/res/values/colors.xml"
PAGE = "lib/page.txt"


def _load(filename, project_root):
    """A fresh copy of the module, working on the throwaway app."""
    global _counter
    _counter += 1
    # The installer finds its app from where it lies: .rokct/ in the app.
    path = os.path.join(project_root, ".rokct", filename)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    shutil.copy2(os.path.join(_SRC, filename), path)
    spec = importlib.util.spec_from_file_location(f"host_copies_{_counter}", path)
    module = importlib.util.module_from_spec(spec)
    cwd = os.getcwd()
    os.chdir(project_root)
    try:
        spec.loader.exec_module(module)
    finally:
        os.chdir(cwd)
    module.PROJECT_ROOT = project_root
    return module


def _hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class HostCopiesTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="host_copies_test_")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.write("pubspec.yaml", "name: testapp\nflutter:\n  assets:\n")
        self.templates = {PATHS: "new paths\n", COLOURS: "blue\n", PAGE: "page\n"}

    def write(self, rel, text):
        path = os.path.join(self.root, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)

    def write_own(self, files):
        self.write(".rokct/config/own_files.json", json.dumps({"files": files}))

    def install(self):
        """Runs one SDK's file sync; returns what it recorded."""
        for rel, text in self.templates.items():
            self.write(f".rokct/cache/base/templates/{rel}", text)
        self.write(
            ".rokct/cache/base/manifest.json",
            json.dumps(
                {
                    "name": "base_sdk",
                    "version": "1.0.0",
                    "installs": [
                        {"from": f"templates/{rel}", "to": rel}
                        for rel in self.templates
                    ],
                }
            ),
        )
        base = _load("sdk_installer_base.py", self.root)
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            base.install_sdk_files_and_routes("base_sdk")
        with open(
            os.path.join(self.root, ".rokct", "cache", "install_state.json"),
            encoding="utf-8",
        ) as f:
            return json.load(f)["packages"]["base_sdk"].get("host_copies", {})

    def check(self):
        """(composed, what it printed)"""
        composer = _load("sdk_composer.py", self.root)
        out = io.StringIO()
        with redirect_stdout(out):
            try:
                composer.check_host_copies([{"name": "base_sdk"}])
            except SystemExit as e:
                self.assertEqual(e.code, 1)
                return False, out.getvalue()
        return True, out.getvalue()

    def test_same_copies_are_not_recorded(self):
        # A Windows checkout turns the line endings round; that is no change.
        self.write(PATHS, "new paths\r\n")
        self.write_own({})
        self.assertEqual(self.install(), {})
        self.assertTrue(self.check()[0])

    def test_only_native_files_count(self):
        self.write(PAGE, "the app's page\n")
        self.assertEqual(self.install(), {})

    def test_an_old_copy_stops_the_compose(self):
        self.write(PATHS, "old paths\n")
        self.write_own({})
        self.assertEqual(self.install(), {PATHS: _hash("new paths\n")})
        composed, said = self.check()
        self.assertFalse(composed)
        self.assertIn(PATHS, said)

    def test_a_build_for_one_business_is_not_compared(self):
        self.write(PATHS, "the business's own\n")
        self.write_own({})
        self.install()
        self.assertFalse(self.check()[0])
        with mock.patch.dict(os.environ, {"ROKCT_BRAND": "southriver"}):
            self.assertTrue(self.check()[0])

    def test_a_listed_file_needs_a_reason(self):
        self.write(COLOURS, "green\n")
        self.install()
        self.write_own({COLOURS: {"template": _hash("blue\n"), "why": " "}})
        self.assertFalse(self.check()[0])
        self.write_own({COLOURS: {"template": _hash("blue\n"), "why": "own colours"}})
        self.assertTrue(self.check()[0])

    def test_a_listed_file_is_asked_about_again_when_its_template_changes(self):
        self.write(COLOURS, "green\n")
        self.write_own({COLOURS: {"template": _hash("blue\n"), "why": "own colours"}})
        self.install()
        self.assertTrue(self.check()[0])
        self.templates[COLOURS] = "blue, and a new one\n"
        self.install()
        composed, said = self.check()
        self.assertFalse(composed)
        self.assertIn("template has changed", said)

    def test_a_listed_file_that_is_the_same_again_comes_off_the_list(self):
        self.write_own({COLOURS: {"template": _hash("blue\n"), "why": "own colours"}})
        self.install()
        self.assertFalse(self.check()[0])

    def test_copying_the_template_clears_the_record(self):
        self.write(PATHS, "old paths\n")
        self.write_own({})
        self.install()
        self.assertFalse(self.check()[0])
        self.write(PATHS, "new paths\n")
        self.assertEqual(self.install(), {})
        self.assertTrue(self.check()[0])

    def test_an_app_without_the_list_composes_and_is_told(self):
        self.write(PATHS, "old paths\n")
        self.install()
        composed, said = self.check()
        self.assertTrue(composed)
        self.assertIn("1 native file(s)", said)

    def test_a_file_the_app_does_not_commit_is_no_copy_of_its_own(self):
        # ios/ and windows/ are ignored in some apps: what lies there is what
        # an earlier compose wrote and later steps changed.
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        self.write(PATHS, "old paths\n")
        self.write_own({})
        self.install()
        self.assertTrue(self.check()[0])
        subprocess.run(["git", "add", PATHS], cwd=self.root, check=True)
        self.assertFalse(self.check()[0])

    def test_a_broken_list_stops_the_compose(self):
        self.install()
        self.write(".rokct/config/own_files.json", "{")
        self.assertFalse(self.check()[0])
        self.write(".rokct/config/own_files.json", "[]")
        self.assertFalse(self.check()[0])

    KOTLIN = "android/app/src/main/kotlin/com/app/demo/"
    OURS = "android/app/src/main/kotlin/app/radio/fm/"

    def with_kotlin(self, package="app.radio.fm"):
        text = "package com.app.demo\n\n// com.app.demo stays in words\nclass Bridge\n"
        self.templates = {
            self.KOTLIN + "Bridge.kt": text,
            self.KOTLIN + "MainActivity.kt": text,
        }
        self.write(
            ".rokct/config/own_files.json",
            json.dumps({"kotlin_package": package, "files": {}}),
        )
        return text.replace("package com.app.demo", "package app.radio.fm")

    def read(self, rel):
        with open(os.path.join(self.root, *rel.split("/")), encoding="utf-8") as f:
            return f.read()

    def test_the_sdks_kotlin_goes_to_the_app_s_own_package(self):
        wanted = self.with_kotlin()
        self.assertEqual(self.install(), {})
        self.assertEqual(self.read(self.OURS + "Bridge.kt"), wanted)
        self.assertFalse(
            os.path.exists(os.path.join(self.root, *self.KOTLIN.split("/")))
        )
        self.assertTrue(self.check()[0])

    def test_an_old_copy_in_the_app_s_own_package_stops_the_compose(self):
        wanted = self.with_kotlin()
        self.write(self.OURS + "Bridge.kt", wanted)
        self.write(
            self.OURS + "MainActivity.kt", "package app.radio.fm\n// the app's own\n"
        )
        self.assertEqual(self.install(), {self.OURS + "MainActivity.kt": _hash(wanted)})
        composed, said = self.check()
        self.assertFalse(composed)
        self.assertIn(self.OURS + "MainActivity.kt", said)
        self.assertNotIn("Bridge.kt", said)

    def test_without_a_package_kotlin_stays_where_the_sdk_puts_it(self):
        self.with_kotlin()
        self.write_own({})
        self.assertEqual(self.install(), {})
        self.assertTrue(
            self.read(self.KOTLIN + "Bridge.kt").startswith("package com.app.demo\n")
        )

    def test_a_folder_of_templates_goes_there_too(self):
        wanted = self.with_kotlin()
        self.write(
            f".rokct/cache/base/templates/{self.KOTLIN}Bridge.kt",
            self.templates[self.KOTLIN + "Bridge.kt"],
        )
        base = _load("sdk_installer_base.py", self.root)
        source = os.path.join(self.root, ".rokct", "cache", "base")
        placed = [
            rel
            for _, _, rel in base._expand_install_entry(
                source, "templates/android", "android"
            )
        ]
        self.assertEqual(placed, [self.OURS + "Bridge.kt"])
        self.assertTrue(wanted)

    def test_a_package_that_is_none_stops_the_compose(self):
        self.with_kotlin(package="../radio")
        with self.assertRaises(SystemExit):
            self.install()


if __name__ == "__main__":
    unittest.main()
