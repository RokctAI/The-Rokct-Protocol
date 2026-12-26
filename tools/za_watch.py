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
"""Look at the South African figures our payroll uses, and open a draft in pay for each new one.

  python3 tools/za_watch.py PAY_FOLDER

PAY_FOLDER is a clone of RokctAI/pay on main whose origin may be pushed to; GH_TOKEN opens the pull request. For each watch
below it runs that module of pay with --propose. When the module changed its figures file, the change goes to a branch named
after what was found, and a DRAFT pull request is opened. The same finding never opens a second draft, also when the first
was closed. Nothing is merged by itself: a person checks the figures first.

It ends with 1, so that the run shows red, when a page of SARS could not be read or shows another figure than the one in use.
`python3 tools/sdk_tests/ask.py --nightly` tells whoever looks at the nightly tests.
"""
import hashlib
import json
import os
import subprocess
import sys
import urllib.request

REPO = "RokctAI/pay"
SRC = "hrms/pulsar/src"
WATCHES = {
    "za_labour_watch": {
        "title": "hrms: AUTO-PROPOSED BCEA earnings threshold",
        "file": "za_labour_rules.json",
        "check": "Check the figure and its effective date against the gazette. The date in the file is the day the watch ran.",
        # The Department's pages come and go, and the module then keeps the figure in use.
        "must_read": False,
    },
    "za_payroll_watch": {
        "title": "hrms: AUTO-PROPOSED payroll figures from SARS",
        "file": "za_payroll_tables.json",
        "check": "Check each figure against SARS, name the source of those that were taken over from last year, then remove "
                 "`todo_verify`. The tests stay red until it is gone.",
        "must_read": True,
    },
}


def git(pay, *args):
    return subprocess.run(["git", "-C", pay, *args], check=True, capture_output=True, text=True).stdout


def look(pay, module):
    """What the module found, as it prints it; its figures file is changed when there is something to propose."""
    code = ("import runpy, sys; sys.path.insert(0, sys.argv[1]); name = sys.argv[2]; sys.argv = [name, '--propose']; "
            "runpy.run_module('pulsar_hrms.hr.' + name, run_name='__main__')")
    env = {k: v for k, v in os.environ.items() if k != "GH_TOKEN"}
    done = subprocess.run([sys.executable, "-I", "-c", code, os.path.join(pay, SRC), module], capture_output=True, text=True, env=env)
    try:
        return json.loads(done.stdout)
    except ValueError:
        return {"status": "unverified", "notes": [f"The watch itself failed: {(done.stderr.strip().splitlines() or ['no answer'])[-1]}"]}


def branch_name(module, found):
    """Named after the figures, so the same finding next week has the same branch."""
    what = {k: found[k] for k in ("found", "rates", "years") if found.get(k)}
    return f"auto/{module.replace('_', '-')}-{hashlib.sha256(json.dumps(what, sort_keys=True).encode()).hexdigest()[:12]}"


def open_draft(title, branch, body):
    data = json.dumps({"title": title, "head": branch, "base": "main", "draft": True, "body": body}).encode()
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/pulls", data=data, method="POST", headers={
        "Authorization": f"Bearer {os.environ['GH_TOKEN']}", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)["html_url"]


def seen_before(branch):
    """Whether a pull request from this branch was ever opened; its branch may be gone since."""
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/pulls?state=all&head={REPO.split('/')[0]}:{branch}", headers={
        "Authorization": f"Bearer {os.environ['GH_TOKEN']}", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return bool(json.load(r))


def run(pay, opener=open_draft, seen=seen_before):
    """Returns the number of watches that need a person to look."""
    bad = 0
    for module, about in WATCHES.items():
        found = look(pay, module)
        print(f"{module}: {json.dumps(found, ensure_ascii=False)}")
        if found["status"] in ("unverified", "differs"):
            print(f"::{'error' if about['must_read'] else 'warning'}::{module}: {'; '.join(found.get('notes') or ['no page could be read'])}")
            bad += about["must_read"]
        if not git(pay, "status", "--porcelain").strip():
            continue
        branch = branch_name(module, found)
        if seen(branch):
            print(f"{module}: this finding has its draft already ({branch}).")
        else:
            lines = "\n".join(f"- {n}" for n in found.get("notes") or [f"Found: {', '.join(found.get('found', []))} ({found.get('source')})"])
            body = (f"The weekly look at the official pages found something new.\n\n{lines}\n\n**A draft on purpose.** {about['check']} "
                    f"The figures are in `{SRC}/pulsar_hrms/hr/data/{about['file']}`.")
            git(pay, "checkout", "-q", "-b", branch)
            git(pay, "-c", "user.name=rokct-payroll-watch", "-c", "user.email=actions@users.noreply.github.com",
                "commit", "-qam", f"{about['title']} (check before merging)")
            git(pay, "push", "-q", "--force", "origin", branch)
            print(f"{module}: draft {opener(about['title'], branch, body)}")
            git(pay, "checkout", "-q", "main")
        git(pay, "checkout", "-q", "--", ".")
    return bad


if __name__ == "__main__":
    sys.exit(1 if run(sys.argv[1]) else 0)
