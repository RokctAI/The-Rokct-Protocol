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


"""A release cut from fixed commits (.rokct/config/fixed_commits.json, Ray 2026-12-27), and that an app without the file
composes exactly as before.

Run:  python -m pytest core/utils/flutter/tests -q
"""

import contextlib
import copy
import glob
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

_HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _import_composer():
    name = "sdk_composer_under_fixed_commits_test"
    spec = importlib.util.spec_from_file_location(
        name, os.path.join(_HERE, "sdk_composer.py")
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _git(repo, *args):
    return subprocess.run(
        [
            "git",
            "-C",
            repo,
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@example.com",
            *args,
        ],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


class FixedCommits(unittest.TestCase):
    def setUp(self):
        self.composer = _import_composer()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = self._tmp.name

    def _write(self, content):
        path = os.path.join(self.root, ".rokct", "config")
        os.makedirs(path, exist_ok=True)
        with open(os.path.join(path, "fixed_commits.json"), "w", encoding="utf-8") as f:
            f.write(content if isinstance(content, str) else json.dumps(content))

    def _apply(self, sdks):
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            out = self.composer.apply_fixed_commits(sdks, self.root)
        return out, said.getvalue()

    def _apps(self):
        for path in sorted(glob.glob(os.path.join(_HERE, "composer", "*.json"))):
            with open(path, encoding="utf-8") as f:
                yield os.path.basename(path), json.load(f)["sdks"]

    def test_without_the_file_nothing_changes_for_any_app(self):
        apps = list(self._apps())
        self.assertGreater(len(apps), 9)
        for name, sdks in apps:
            with self.subTest(name):
                before = copy.deepcopy(sdks)
                out, said = self._apply(sdks)
                self.assertIs(out, sdks)
                self.assertEqual(out, before)
                self.assertEqual(said, "")

    def test_with_the_file_every_sdk_of_sticks_is_fixed(self):
        sdks = dict(self._apps())["sticks.json"]
        repos = sorted({self.composer.extract_repo_name(s["git"]) for s in sdks})
        commits = {r: f"{i:x}" * 40 for i, r in enumerate(repos, 1)}
        self._write({"why": "a test", "commits": commits})
        out, said = self._apply(sdks)
        self.assertEqual(
            [s["ref"] for s in out],
            [commits[self.composer.extract_repo_name(s["git"])] for s in sdks],
        )
        self.assertEqual([s["name"] for s in out], [s["name"] for s in sdks])
        self.assertEqual(
            [s.get("sha256") for s in out], [s.get("sha256") for s in sdks]
        )
        self.assertIn("FIXED COMMITS", said)

    def test_a_repo_that_is_missing_or_a_branch_name_stops_the_compose(self):
        sdks = [
            {
                "name": "a",
                "source": "git",
                "git": "https://github.com/RokctAI/agent",
                "ref": "main",
            },
            {
                "name": "b",
                "source": "git",
                "git": "https://github.com/RokctAI/core",
                "ref": "main",
            },
        ]
        good = "a" * 40
        for commits in (
            {"agent": good},
            {"agent": good, "core": "main"},
            {"agent": good, "core": good[:8]},
            {},
        ):
            with self.subTest(commits), self.assertRaises(SystemExit):
                self._write({"commits": commits})
                self._apply(sdks)

    def test_a_file_that_does_not_read_stops_the_compose(self):
        for content in ("{", "[]", '{"why": "no commits"}', '{"commits": ["agent"]}'):
            with self.subTest(content), self.assertRaises(SystemExit):
                self._write(content)
                self._apply([])

    def test_a_commit_is_fetched_as_it_was_though_the_branch_went_on(self):
        repo = os.path.join(self.root, "agent")
        os.makedirs(repo)
        _git(repo, "init", "-q", "-b", "main")
        _git(repo, "config", "uploadpack.allowAnySHA1InWant", "true")
        shas = []
        for word in ("then", "now"):
            with open(os.path.join(repo, "word.txt"), "w", encoding="utf-8") as f:
                f.write(word)
            _git(repo, "add", "-A")
            _git(repo, "commit", "-qm", word)
            shas.append(_git(repo, "rev-parse", "HEAD"))
        for ref, word in ((shas[0], "then"), (shas[1], "now"), ("main", "now")):
            dest = os.path.join(self.root, f"out-{ref[:8]}")
            self.composer.clone_ref("file://" + repo, ref, dest)
            with open(os.path.join(dest, "word.txt"), encoding="utf-8") as f:
                self.assertEqual(f.read(), word)


if __name__ == "__main__":
    unittest.main()
