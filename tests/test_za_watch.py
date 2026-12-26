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
"""The look at the payroll figures (tools/za_watch.py), on a made-up pay repo with made-up watches."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "tools"), os.path.join(ROOT, "tools", "sdk_tests")]
import ask  # noqa: E402
import za_watch as zw  # noqa: E402

WATCH = """
import json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
assert "GH_TOKEN" not in os.environ
with open(os.path.join(os.environ["ANSWERS"], "{name}.json")) as f:
    res = json.load(f)
if "--propose" in sys.argv and (res.get("rates") or res.get("found")):
    with open(os.path.join(here, "data", "{file}"), "a") as f:
        f.write(json.dumps(res) + "\\n")
print(json.dumps(res))
sys.exit(res["status"] != "match")
"""
FINE = {"status": "match", "notes": []}
RATE = {"status": "changed", "notes": ["New official interest rate: 8.00% from 2027-02-01."], "rates": [["2027-02-01", "8.00"]]}


def git(folder, *args):
    return subprocess.run(["git", "-C", folder, "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                          check=True, capture_output=True, text=True).stdout


class ZaWatch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.answers, self.origin, self.pay = (os.path.join(tmp.name, n) for n in ("answers", "origin", "pay"))
        os.makedirs(self.answers)
        subprocess.run(["git", "init", "-q", "-b", "main", self.origin], check=True)
        hr = os.path.join(self.origin, zw.SRC, "pulsar_hrms", "hr")
        os.makedirs(os.path.join(hr, "data"))
        for folder in (hr, os.path.dirname(hr)):
            open(os.path.join(folder, "__init__.py"), "w").close()
        with open(os.path.join(self.origin, ".gitignore"), "w") as f:
            f.write("__pycache__/\n")
        for name, about in zw.WATCHES.items():
            with open(os.path.join(hr, f"{name}.py"), "w") as f:
                f.write(textwrap.dedent(WATCH).replace("{name}", name).replace("{file}", about["file"]))
            with open(os.path.join(hr, "data", about["file"]), "w") as f:
                f.write("{}\n")
        git(self.origin, "add", "-A")
        git(self.origin, "commit", "-qm", "start")
        subprocess.run(["git", "clone", "-q", self.origin, self.pay], check=True)
        self.drafts = []
        env = mock.patch.dict(os.environ, {"ANSWERS": self.answers, "GH_TOKEN": "x"})
        env.start()
        self.addCleanup(env.stop)

    def run_with(self, labour=FINE, payroll=FINE):
        for name, res in (("za_labour_watch", labour), ("za_payroll_watch", payroll)):
            with open(os.path.join(self.answers, f"{name}.json"), "w") as f:
                f.write(res if isinstance(res, str) else json.dumps(res))

        def opener(title, branch, body):
            self.drafts.append((title, branch, body))
            return "https://example.invalid/1"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            bad = zw.run(self.pay, opener, lambda branch: branch in [d[1] for d in self.drafts])
        self.assertEqual(git(self.pay, "status", "--porcelain"), "")
        self.assertEqual(git(self.pay, "branch", "--show-current").strip(), "main")
        return bad, out.getvalue()

    def test_nothing_new_opens_nothing(self):
        self.assertEqual(self.run_with()[0], 0)
        self.assertEqual(self.drafts, [])

    def test_a_new_figure_opens_one_draft_and_not_again(self):
        self.assertEqual([self.run_with(payroll=RATE)[0], self.run_with(payroll=RATE)[0]], [0, 0])
        [(title, branch, body)] = self.drafts
        self.assertIn("SARS", title)
        self.assertIn("8.00% from 2027-02-01", body)
        changed = git(self.origin, "diff", "--name-only", "main", branch).split()
        self.assertEqual(changed, [f"{zw.SRC}/pulsar_hrms/hr/data/za_payroll_tables.json"])
        self.run_with(payroll={**RATE, "rates": [["2027-02-01", "8.00"], ["2027-04-01", "7.75"]]})
        self.assertEqual(len(self.drafts), 2, "a newer figure has a draft of its own")

    def test_two_findings_have_a_draft_each(self):
        self.run_with(labour={"status": "changed", "found": ["277688.93"], "source": "the gazette"}, payroll=RATE)
        self.assertEqual(len(self.drafts), 2)
        self.assertIn("277688.93", self.drafts[0][2])
        self.assertEqual([len(git(self.origin, "diff", "--name-only", "main", d[1]).split()) for d in self.drafts], [1, 1])

    def test_a_page_of_sars_that_cannot_be_read_shows_red(self):
        dead = {"status": "unverified", "notes": ["Not read: the page (OSError)."]}
        bad, out = self.run_with(payroll=dead)
        self.assertEqual(bad, 1)
        self.assertIn("::error::za_payroll_watch: Not read: the page", out)
        self.assertEqual(self.run_with(payroll={**FINE, "status": "differs"})[0], 1)
        self.assertEqual(self.run_with(labour={"status": "unverified", "found": []})[0], 0, "only a warning, as before")

    def test_one_dead_page_still_opens_the_draft_of_another(self):
        self.assertEqual(self.run_with(payroll={**RATE, "status": "unverified"})[0], 1)
        self.assertEqual(len(self.drafts), 1)

    def test_a_watch_that_breaks_shows_red(self):
        bad, out = self.run_with(payroll="not json")
        self.assertEqual(bad, 1)
        self.assertIn("The watch itself failed", out)


class Nightly(unittest.TestCase):
    def said(self, *runs):
        out = io.StringIO()
        with mock.patch.object(ask, "gh", return_value=json.dumps({"workflow_runs": list(runs)})), contextlib.redirect_stdout(out):
            ask.payroll_watch()
        return out.getvalue()

    def test_it_speaks_only_when_a_person_must_look(self):
        def run(days, conclusion):
            at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - days * 86400))
            return {"created_at": at, "conclusion": conclusion, "html_url": "https://example.invalid/2"}
        self.assertEqual(self.said(run(6, "success")), "")
        self.assertIn("needs a person", self.said(run(1, "failure")))
        self.assertIn("nine days", self.said(run(10, "success")))
        self.assertIn("nine days", self.said())


if __name__ == "__main__":
    unittest.main()
