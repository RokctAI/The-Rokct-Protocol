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
"""Runs one repo's server and website tests on a GitHub runner of this public repo.

The repos are private and this repo's logs are public, so only counts are
printed, like run.py next to it. Failure details go out sealed.

  server.py plan  REPOS            -> JSON list for the job matrix
  server.py fetch WORK             -> clones the repos (GH_TOKEN, REFS)
  server.py needs WORK             -> installs what the server code asks for
  server.py test  REPO WORK [WORD] -> runs the tests, or only the files whose path holds WORD
  server.py fetch-apps WORK        -> the app repos too, in WORK_apps, with the SDKs beside them
  server.py calls WORK             -> does the server know every call that an app or website names? Do two SDKs of one app
                                      use the same name for two things (same_names.py)? And can every app still be put
                                      together (../app_tests/fits.py)?

A set is a folder of tests: every `<sdk>/pulsar/*tests`, every
`<sdk>/nextjs/tests`, and the folders in EXTRA (with pytest). The old `frappe/` trees are
left out: their tests check code that is no longer in use.

Each set runs in processes of its own (core one file at a time), so a test
can't pass or fail because of what an earlier one left behind.
"""

import concurrent.futures
import glob
import json
import os
import re
import subprocess
import sys
import tempfile
from xml.etree import ElementTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run  # noqa: E402

REPOS = (
    "agent",
    "commerce",
    "control",
    "core",
    "corporate",
    "designer",
    "hardware",
    "pay",
    "plugins",
    "productivity",
    "Users",
    "zones",
)
# Tests outside pulsar/ and nextjs/, which pytest runs: folder -> the folder it is started from.
EXTRA = {
    "agent/lms/team/scripts/tests": "agent/lms/team/scripts",
    "Users/auth/hub-token/py/tests": "Users/auth/hub-token/py",
    "hardware/hosting/server_agent/tests": "hardware/hosting/server_agent",
}
SKIP_FOLDERS = {".git", "frappe", "node_modules", "__pycache__", ".rokct"}
FILES_A_PROCESS = 40
MINUTES = 25  # for one process
WHOLE = "core/pulsar/tests/who_may_change"  # checks every SDK's calls at once, so it runs with each repo's tests too
CHILD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "server_child.py")


def plan(wanted):
    names = list(REPOS) if wanted.strip() == "all" else wanted.replace(",", " ").split()
    known = {r.lower(): r for r in REPOS}
    unknown = [n for n in names if n.lower() not in known]
    if unknown or not names:
        sys.exit("Unknown repo. Known: " + " ".join(REPOS))
    run.say(json.dumps(list(dict.fromkeys(known[n.lower()] for n in names))))


def fetch(work):
    run.REPOS = sorted(REPOS)
    run.fetch(work)
    # Beside its real name a second copy of Users would load every one of its calls twice.
    twin = os.path.join(work, "users")
    if os.path.islink(twin):
        os.unlink(twin)


def fetch_apps(work):
    """The app repos hold copies of SDK code, so they stay out of WORK, where the calls are counted."""
    beside = work + "_apps"
    refs = json.loads(os.environ.get("REFS") or "{}")
    os.environ["REFS"] = json.dumps(
        {r: ref for r, ref in refs.items() if r in run.APPS}
    )
    run.REPOS = list(run.APPS)
    run.fetch(beside)
    for repo in REPOS:
        os.symlink(os.path.join(work, repo), os.path.join(beside, repo))


def needs(work):
    """The packages the server code lists, which are the ones the live server is built with."""
    lists = [
        p
        for name in (
            "requirements.txt",
            "requirements-extras.txt",
            "requirements-dev.txt",
        )
        for p in [os.path.join(work, "core", "pulsar", "pulsar", name)]
        if os.path.isfile(p)
    ]
    lists += sorted(
        glob.glob(os.path.join(work, "*", "*", "pulsar", "requirements.txt"))
    )
    cmd = [sys.executable, "-m", "pip", "install", "-q"]
    for path in lists:
        cmd += ["-r", path]
    if run.quiet(cmd, work):
        sys.exit("The packages of the server code could not be installed")
    run.say(f"{len(lists)} package lists installed")


def sets(work, repo):
    """[(name, folder the imports start from, test modules)] of a repo."""
    out = []
    root = os.path.join(work, repo)
    for at, folders, files in os.walk(root):
        folders[:] = sorted(f for f in folders if f not in SKIP_FOLDERS)
        rel = os.path.relpath(at, work).replace(os.sep, "/")
        found = sorted(f[:-3] for f in files if re.fullmatch(r"test_\w+\.py", f))
        if not found:
            continue
        if rel in EXTRA:
            continue
        if rel.endswith("/nextjs/tests"):
            top = rel
        elif re.match(r"core/pulsar/", rel):
            top = "core/pulsar"
        elif "/pulsar/" in rel:
            top = rel[: rel.index("/pulsar/") + len("/pulsar")]
        else:
            continue
        package = "" if rel == top else rel[len(top) + 1 :].replace("/", ".") + "."
        out.append((rel, os.path.join(work, top), [package + m for m in found]))
    return out


def node_sets(work, repo):
    """Website tests that Node runs by itself: (name, folder, command)."""
    out = []
    for start in sorted(
        glob.glob(
            os.path.join(work, repo, "**", "nextjs", "tests", "register.mjs"),
            recursive=True,
        )
    ):
        folder = os.path.dirname(start)
        files = sorted(glob.glob(os.path.join(folder, "*.test.ts")))
        if files:
            out.append(
                (
                    os.path.relpath(folder, work).replace(os.sep, "/") + " (node)",
                    folder,
                    [
                        "node",
                        "--import",
                        start,
                        "--test",
                        "--test-reporter=tap",
                        *files,
                    ],
                )
            )
    return out


def run_child(job):
    name, top, modules, env = job
    with tempfile.TemporaryDirectory() as d:
        answer = os.path.join(d, "answer.json")
        try:
            done = subprocess.run(
                [sys.executable, CHILD, top, answer, *modules],
                cwd=top,
                env=env,
                timeout=MINUTES * 60,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            )
            said = done.stdout.decode("utf-8", "replace")
        except subprocess.TimeoutExpired as e:
            said = (e.stdout or b"").decode(
                "utf-8", "replace"
            ) + f"\nstopped after {MINUTES} minutes"
        if os.path.isfile(answer):
            with open(answer, encoding="utf-8") as f:
                return name, json.load(f)
    return name, {
        "passed": 0,
        "skipped": 0,
        "failures": [["did not finish: " + " ".join(modules)[:300], said[-6000:]]],
    }


def run_node(job):
    name, folder, cmd = job
    done = subprocess.run(
        cmd,
        cwd=folder,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    said = done.stdout.decode("utf-8", "replace")
    count = {
        word: int((re.findall(rf"^# {word} (\d+)", said, re.M) or ["0"])[-1])
        for word in ("pass", "fail", "cancelled", "skipped")
    }
    bad = count["fail"] + count["cancelled"] or int(done.returncode != 0)
    return name, {
        "passed": count["pass"],
        "skipped": count["skipped"],
        "failures": [[name, said[-20000:]]] * min(bad, 1)
        + [[name, "see above"]] * max(bad - 1, 0),
    }


def run_pytest(job):
    name, top, folder, env = job
    with tempfile.TemporaryDirectory() as d:
        report = os.path.join(d, "report.xml")
        done = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "-p",
                "no:cacheprovider",
                "--junitxml",
                report,
                folder,
            ],
            cwd=top,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        said = done.stdout.decode("utf-8", "replace")
        cases = (
            list(ElementTree.parse(report).getroot().iter("testcase"))
            if os.path.isfile(report)
            else []
        )
    bad = [
        [
            c.get("name") or "?",
            "\n".join(e.text or "" for e in c if e.tag in ("failure", "error")),
        ]
        for c in cases
        if any(e.tag in ("failure", "error") for e in c)
    ]
    if done.returncode and not bad:
        bad = [["did not finish", said[-6000:]]]
    skipped = sum(any(e.tag == "skipped" for e in c) for c in cases)
    return name, {
        "passed": max(len(cases) - len(bad) - skipped, 0),
        "skipped": skipped,
        "failures": bad,
    }


def test(repo, work, word=""):
    env = dict(
        os.environ,
        PULSAR_SDK_ROOT=work,
        PULSAR_CORE=os.path.join(work, "core", "pulsar"),
        PULSAR_PLUGINS_ROOT=os.path.join(work, "plugins"),
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONWARNINGS="ignore",
    )
    env.pop("SEAL_CERT", None)
    env.pop("GH_TOKEN", None)
    pictures = os.environ.get("PICTURES")  # "1" for all, or a word in their names
    drawn = tempfile.mkdtemp() if pictures else ""
    if pictures:
        env["RENDER_DIR"] = os.path.join(drawn, "build", "render")
        os.makedirs(env["RENDER_DIR"])
    jobs, node = [], [n for n in node_sets(work, repo) if word in n[0]]
    whole = (
        [s for s in sets(work, "core") if s[0] == WHOLE]
        if repo != "core" and not word
        else []
    )
    for name, top, modules in sets(work, repo) + whole:
        if word not in name:
            modules = [m for m in modules if word in m]
        size = 1 if name.startswith("core/pulsar/") else FILES_A_PROCESS
        jobs += [
            (name, top, modules[i : i + size], env)
            for i in range(0, len(modules), size)
        ]
    extra = [
        (name, os.path.join(work, top), os.path.join(work, name), env)
        for name, top in EXTRA.items()
        if name.startswith(repo + "/")
        and word in name
        and os.path.isdir(os.path.join(work, name))
    ]
    if not jobs and not node and not extra:
        run.say(f"RESULT {repo}: no tests" + (" with that word" if word else ""))
        return 1 if word else 0
    totals = {}
    with concurrent.futures.ThreadPoolExecutor(max(2, (os.cpu_count() or 2))) as pool:
        for name, got in [
            *pool.map(run_child, jobs),
            *map(run_node, node),
            *map(run_pytest, extra),
        ]:
            t = totals.setdefault(name, {"passed": 0, "skipped": 0, "failures": []})
            t["passed"] += got["passed"]
            t["skipped"] += got["skipped"]
            t["failures"] += got["failures"]
    for name, t in sorted(totals.items()):
        if not (t["passed"] or t["skipped"] or t["failures"]):
            t["failures"].append(
                [
                    "no test ran",
                    "The folder has test files, and not one test in them ran.",
                ]
            )
        run.say(
            f"{name}: {t['passed']} passed, {len(t['failures'])} failed, {t['skipped']} skipped"
        )
    failures = [
        f"FAILED {name}: {title}\n{text[-6000:]}"
        for name, t in sorted(totals.items())
        for title, text in t["failures"]
    ]
    run.say(
        f"RESULT {repo}: {sum(t['passed'] for t in totals.values())} passed, {len(failures)} failed, "
        f"{sum(t['skipped'] for t in totals.values())} skipped"
    )
    if failures:
        run.seal("\n\n".join(failures))
    if pictures:
        run.seal_pictures(repo, drawn, "" if pictures == "1" else pictures)
    return 1 if failures else 0


def calls(work):
    """Runs the agent repo's own tool, which holds the list of what is let through. Only its counts are said in the open."""
    tools = os.path.join(work, "agent", ".rokct", "tools")
    if not os.path.isfile(os.path.join(tools, "missing_calls_known.txt")):
        run.say(
            "RESULT calls: not looked at, this agent branch is from before the check. Merge main in and ask again"
        )
        return 0
    env = {k: v for k, v in os.environ.items() if k not in ("SEAL_CERT", "GH_TOKEN")}
    done = subprocess.run(
        [sys.executable, os.path.join(tools, "missing_calls.py"), work, "--check"],
        cwd=work,
        env=dict(env, PYTHONDONTWRITEBYTECODE="1", PYTHONWARNINGS="ignore"),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    said = done.stdout.decode("utf-8", "replace")
    counts = re.search(
        r"^\d+ calls named, \d+ not on the server, \d+ of them new$", said, re.M
    )
    run.say(
        f"RESULT calls: {'passed' if done.returncode == 0 else 'failed'}, {counts.group(0) if counts else 'no counts'}"
    )
    if done.returncode:
        run.seal("FAILED calls\n" + said)
    return int(done.returncode != 0) | web_pages(work) | names(work) | fits(work)


def web_pages(work):
    """Is a page of any SDK missing from usesticks.com without anybody saying so? The names stay sealed."""
    done = subprocess.run(
        [
            sys.executable,
            os.path.join(os.path.dirname(CHILD), os.pardir, "check_sticks_web.py"),
            work,
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    said = done.stdout.decode("utf-8", "replace")
    run.say(
        "RESULT usesticks.com's pages: "
        + (
            "passed"
            if done.returncode == 0
            else "failed, some are missing and nobody said so"
        )
    )
    if done.returncode:
        run.seal("FAILED usesticks.com's pages (tools/check_sticks_web.py)\n" + said)
    return int(done.returncode != 0)


def names(work):
    """Would an app stop building because two of its SDKs use one name? The names stay sealed."""
    done = subprocess.run(
        [sys.executable, os.path.join(os.path.dirname(CHILD), "same_names.py"), work],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    said = done.stdout.decode("utf-8", "replace")
    counts = re.search(r"^\d+ apps, \d+ names that clash$", said, re.M)
    run.say(
        f"RESULT names: {'passed' if done.returncode == 0 else 'failed'}, {counts.group(0) if counts else 'no counts'}"
    )
    if done.returncode:
        run.seal("FAILED names (tools/sdk_tests/same_names.py)\n" + said)
    return int(done.returncode != 0)


def fits(work):
    """Can every app still be put together? An app stops when a file of its own is older than the SDK's. Reasons stay sealed."""
    if not os.path.isdir(work + "_apps"):
        run.say("RESULT apps: failed, the app repos were not fetched")
        return 1
    done = subprocess.run(
        [
            sys.executable,
            os.path.join(os.path.dirname(CHILD), os.pardir, "app_tests", "fits.py"),
            work + "_apps",
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    said = done.stdout.decode("utf-8", "replace")
    counts = re.search(r"^\d+ apps, \d+ can't be put together(: [\w ]+)?$", said, re.M)
    run.say(
        f"RESULT apps: {'passed' if done.returncode == 0 else 'failed'}, {counts.group(0) if counts else 'no counts'}"
    )
    if done.returncode:
        run.seal("FAILED apps (tools/app_tests/fits.py)\n" + said)
    return int(done.returncode != 0)


def main():
    what, *rest = sys.argv[1:]
    if what == "plan":
        plan(rest[0])
        return 0
    if what == "calls":
        return calls(os.path.abspath(rest[0]))
    if what in ("fetch", "fetch-apps", "needs"):
        {"fetch": fetch, "fetch-apps": fetch_apps, "needs": needs}[what](
            os.path.abspath(rest[0])
        )
        return 0
    return test(rest[0], os.path.abspath(rest[1]), rest[2] if len(rest) > 2 else "")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        # A traceback could quote a private file; the kind of error can't.
        sys.exit(f"The test run itself broke: {type(e).__name__}")
