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
"""tools/sdk_tests/ask.py --calls: asking again goes on with the run already in GitHub's line, it never starts a second one.

Run:  python tests/test_ask_again.py
"""

import contextlib
import io
import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools", "sdk_tests"))
import ask  # noqa: E402

PR = ["--calls", "--ref", "core=refs/pull/7/merge"]


class GitHub:
    """A made-up GitHub: each start makes a run, and a run ends when the test says so."""

    def __init__(self):
        self.heads, self.runs, self.asked = (
            {"pull/7/head": "aaa", "refs/heads/x": "xxx"},
            [],
            [],
        )

    def __call__(self, *args, body=None):
        path = args[-1]
        if path.endswith("/dispatches"):
            self.runs.append(
                {
                    "id": 100 + len(self.runs),
                    "display_title": f"Calls Check {body['inputs']['tag']}",
                    "status": "queued",
                    "conclusion": None,
                    "html_url": "url",
                }
            )
            return ""
        if "/commits/" in path:
            self.asked.append(path)
            return json.dumps({"sha": self.heads[path.split("/commits/")[1]]})
        if "/workflows/" in path:
            return json.dumps({"workflow_runs": self.runs})
        if "/jobs" in path:
            return json.dumps({"jobs": []})
        return json.dumps(
            next(r for r in self.runs if str(r["id"]) == path.rsplit("/", 1)[1])
        )


class AskAgain(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.github = GitHub()
        for patch in (
            mock.patch.object(ask, "KEYS", folder.name),
            mock.patch.object(ask, "gh", self.github),
            mock.patch.object(ask, "new_key", lambda tag: "cert"),
            mock.patch.object(ask.time, "sleep", lambda s: None),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def ask(self, *args):
        out = io.StringIO()
        with (
            mock.patch.object(sys, "argv", ["ask.py", *args, "--wait", "0"]),
            contextlib.redirect_stdout(out),
        ):
            code = ask.main()
        return code, out.getvalue()

    def end(self, conclusion):
        self.github.runs[-1].update(status="completed", conclusion=conclusion)

    def test_goes_on_with_the_run_in_the_line_and_gives_its_answer(self):
        self.assertEqual(self.ask(*PR)[0], 2)
        code, said = self.ask(*PR)
        self.assertEqual((code, len(self.github.runs)), (2, 1))
        self.assertIn("Run 100 already looks at this", said)
        self.end("success")
        self.assertEqual((self.ask(*PR)[0], len(self.github.runs)), (0, 1))

    def test_an_answer_is_given_once(self):
        """After a "no" somebody mends another repo, so the next question needs a new look."""
        self.ask(*PR)
        self.end("failure")
        self.assertEqual(self.ask(*PR)[0], 1)
        self.assertEqual((self.ask(*PR)[0], len(self.github.runs)), (2, 2))

    def test_a_push_asks_anew(self):
        self.ask(*PR)
        self.github.heads["pull/7/head"] = "bbb"
        self.ask(*PR)
        self.assertEqual(len(self.github.runs), 2)

    def test_another_question_asks_anew(self):
        self.ask(*PR)
        self.ask(*PR, "--ref", "pay=refs/heads/x")
        self.assertEqual(len(self.github.runs), 2)

    def test_main_alone_is_always_asked_anew(self):
        self.ask("--calls")
        self.ask("--calls")
        self.assertEqual((len(self.github.runs), self.github.asked), (2, []))

    def test_a_run_of_over_an_hour_ago_is_not_used(self):
        self.ask(*PR)
        note = os.path.join(
            ask.KEYS, next(f for f in os.listdir(ask.KEYS) if f.startswith("look-"))
        )
        os.utime(note, (time.time() - 3700,) * 2)
        self.ask(*PR)
        self.assertEqual(len(self.github.runs), 2)


if __name__ == "__main__":
    unittest.main()
