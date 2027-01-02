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
"""tools/sdk_tests: the public log holds counts only, the details open for the asker.

Run:  python tests/test_sdk_tests.py
"""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools", "sdk_tests"))
import ask  # noqa: E402
import run  # noqa: E402

EVENTS = [
    {"type": "suite", "suite": {"id": 0, "path": "test/a_test.dart"}},
    {"type": "testStart", "test": {"id": 1, "suiteID": 0, "name": "adds"}},
    {
        "type": "testDone",
        "testID": 1,
        "result": "success",
        "skipped": False,
        "hidden": False,
    },
    {"type": "testStart", "test": {"id": 2, "suiteID": 0, "name": "loading"}},
    {
        "type": "testDone",
        "testID": 2,
        "result": "success",
        "skipped": False,
        "hidden": True,
    },
    {"type": "testStart", "test": {"id": 3, "suiteID": 0, "name": "private name"}},
    {"type": "error", "testID": 3, "error": "private line", "stackTrace": "x.dart 1:1"},
    {
        "type": "testDone",
        "testID": 3,
        "result": "failure",
        "skipped": False,
        "hidden": False,
    },
    {"type": "done", "success": False},
]


class SdkTests(unittest.TestCase):
    def test_a_pull_request_is_tried_on_todays_main(self):
        with tempfile.TemporaryDirectory() as d:
            hub = os.path.join(d, "hub")

            def git(*args):
                subprocess.run(
                    [
                        "git",
                        "-C",
                        hub,
                        "-c",
                        "user.name=t",
                        "-c",
                        "user.email=t@t",
                        *args,
                    ],
                    check=True,
                    capture_output=True,
                )

            def put(name, text):
                with open(os.path.join(hub, name), "w", encoding="utf-8") as f:
                    f.write(text)
                git("add", "-A")
                git("commit", "-qm", name)

            subprocess.run(["git", "init", "-q", "-b", "main", hub], check=True)
            git("config", "uploadpack.allowFilter", "true")
            put("old", "x")
            for number, name in ((1, "from_the_pr"), (2, "both")):
                git("checkout", "-q", "-b", f"pr{number}", "main")
                put(name, "the pull request's")
                git("update-ref", f"refs/pull/{number}/head", "HEAD")
                git("checkout", "-q", "main")
            put("both", "main's, later")
            good, clash = os.path.join(d, "good"), os.path.join(d, "clash")
            os.makedirs(good)
            os.makedirs(clash)
            self.assertTrue(
                run.fetch_merged(good, "file://" + hub, "refs/pull/1/merge", None)
            )
            self.assertEqual(
                {"old", "both", "from_the_pr"}, set(os.listdir(good)) - {".git"}
            )
            self.assertFalse(
                run.fetch_merged(clash, "file://" + hub, "refs/pull/2/merge", None)
            )

    def test_counts_and_failures(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "r.json")
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(map(json.dumps, EVENTS)))
            counts, failures, finished = run.read_results(path)
        self.assertEqual(counts, {"passed": 1, "failed": 1, "skipped": 0})
        self.assertTrue(finished)
        self.assertIn("test/a_test.dart: private name", failures[0])
        self.assertIn("private line", failures[0])

    def test_words_go_where_the_composer_puts_them(self):
        with tempfile.TemporaryDirectory() as d:
            services = os.path.join(d, "base", "lib", "src", "services")
            os.makedirs(services)
            path = os.path.join(services, "tr_keys.dart")
            with open(path, "w", encoding="utf-8") as f:
                f.write(
                    "class TrKeys {\n  // @sdk-tr-keys-start\n  // @sdk-tr-keys-end\n"
                    "  static const String send = 'send';\n}\n"
                )
            with open(os.path.join(d, "manifest.json"), "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "tr_keys": {"send": "other", "a": "it's"},
                        "app_type": {"driver": {"tr_keys": {"b": "b"}}},
                    },
                    f,
                )
            for _ in range(2):  # a second run changes nothing
                run.add_words(os.path.join(d, "base"), [d])
            with open(path, encoding="utf-8") as f:
                self.assertEqual(
                    f.read(),
                    "class TrKeys {\n  // @sdk-tr-keys-start\n"
                    "  static const String a = 'it\\'s';\n  static const String b = 'b';\n"
                    "  // @sdk-tr-keys-end\n  static const String send = 'send';\n}\n",
                )

    def test_details_are_sealed(self):
        with tempfile.TemporaryDirectory() as d:
            ask.KEYS, os.environ["RUNNER_TEMP"] = d, d
            os.environ["SEAL_CERT"] = ask.new_key("t")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                run.seal("private line\n" * 500)
            self.assertNotIn("private", out.getvalue())
            self.assertEqual(
                ask.open_sealed(out.getvalue(), "t"), "private line\n" * 500
            )
            with contextlib.redirect_stdout(
                out
            ):  # a job that finds two things wrong seals each by itself
                run.seal("the second")
            self.assertEqual(
                ask.open_sealed(out.getvalue(), "t"),
                "private line\n" * 500 + "\n\nthe second",
            )

    def test_pictures_are_sealed_and_come_back(self):
        png = b"\x89PNG private pixels" * 1000
        with tempfile.TemporaryDirectory() as d:
            ask.KEYS, os.environ["RUNNER_TEMP"] = d, d
            os.environ["SEAL_CERT"] = ask.new_key("p")
            deep = os.path.join(d, "sdk", "build", "render", "admin")
            os.makedirs(deep)
            with open(os.path.join(deep, "list.png"), "wb") as f:
                f.write(png)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                run.seal_pictures("polaris", os.path.join(d, "sdk"))
                run.seal("private line")
            self.assertNotIn("private", out.getvalue())
            self.assertNotIn("list.png", out.getvalue())
            self.assertEqual(
                ask.save_pictures(out.getvalue(), "p", os.path.join(d, "back")),
                ["list.png"],
            )
            with open(os.path.join(d, "back", "list.png"), "rb") as f:
                self.assertEqual(f.read(), png)
            self.assertEqual(ask.open_sealed(out.getvalue(), "p"), "private line")
            for word, names in (
                ("list", ["list.png"]),
                ("invoice", []),
            ):  # only the pictures with a word in their name
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    run.seal_pictures("site", os.path.join(d, "sdk"), word)
                self.assertEqual(
                    ask.save_pictures(out.getvalue(), "p", os.path.join(d, word)), names
                )

    def test_no_certificate_prints_no_details(self):
        os.environ.pop("SEAL_CERT", None)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            run.seal("private line")
        self.assertNotIn("private line", out.getvalue())


if __name__ == "__main__":
    unittest.main()
