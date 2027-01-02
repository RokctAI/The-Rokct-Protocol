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
"""Asks GitHub to run SDK tests in this public repo, and reads the answer.

  python3 tools/sdk_tests/ask.py comms agent --ref core=my-branch --ref agent=my-branch
  python3 tools/sdk_tests/ask.py comms --test test/one_press_test.dart
  python3 tools/sdk_tests/ask.py polaris --test test/render/admin_built_render_test.dart --pictures
  python3 tools/sdk_tests/ask.py agent --test test/windows_hands_real_test.dart --windows
  python3 tools/sdk_tests/ask.py base --zone Africa/Johannesburg               (as a phone there; GitHub's computers keep UTC)
  python3 tools/sdk_tests/ask.py --server pay core --ref pay=my-branch     (server and website tests of whole repos)
  python3 tools/sdk_tests/ask.py --server pay --test wallet
  python3 tools/sdk_tests/ask.py --calls --ref pay=my-branch       (only: does the server know every call the apps name?
                                                                     Still running? The same command goes on with it.)
  python3 tools/sdk_tests/ask.py --server pay --test test_print_picture --pictures   (also the pictures a server test draws)
  python3 tools/sdk_tests/ask.py --site sticks-web --ref agent=my-branch --pictures   (a website in a real browser)
  python3 tools/sdk_tests/ask.py --app paas_driver --ref zones=my-branch --pictures   (opens the phone app itself)
  python3 tools/sdk_tests/ask.py --native agent --ref agent=my-branch      (an SDK's own Kotlin, on an emulator)
  python3 tools/sdk_tests/ask.py --read RUN_ID        (pick up a run again)
  python3 tools/sdk_tests/ask.py --nightly            (what last night's run of everything said)

Makes a throwaway key for each run in ~/.sdk_tests, so only this computer can
open the failure details and the pictures. Needs gh with access to RokctAI/The-Rokct-Protocol.
Exit code 0 when every SDK passed, 1 when one failed, 2 when still running.
"""

import argparse
import base64
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import time
import zipfile
import zlib
import zoneinfo

REPO = "RokctAI/The-Rokct-Protocol"
KEYS = os.path.expanduser("~/.sdk_tests")
APPS, SERVER, SITES = "sdk-tests.yml", "server-tests.yml", "site-tests.yml"
NIGHTLY, CALLS, PHONE = "nightly-tests.yml", "calls-check.yml", "app-tests.yml"


def gh(*args, body=None):
    cmd = ["gh", "api", *args] + (["--input", "-"] if body is not None else [])
    done = subprocess.run(
        cmd,
        input=json.dumps(body) if body is not None else None,
        capture_output=True,
        text=True,
    )
    if done.returncode:
        raise RuntimeError(done.stderr.strip()[:500])
    return done.stdout


def new_key(tag):
    os.makedirs(KEYS, mode=0o700, exist_ok=True)
    key, cert = (os.path.join(KEYS, f"{tag}.{end}") for end in ("key", "pem"))
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:3072",
            "-nodes",
            "-days",
            "7",
            "-subj",
            "/CN=app-tests",
            "-keyout",
            key,
            "-out",
            cert,
        ],
        check=True,
        capture_output=True,
    )
    os.chmod(key, 0o600)
    with open(cert, "rb") as f:
        return base64.b64encode(f.read()).decode()


def unseal(log, tag, word):
    """The bytes a job's log holds under word: empty when none, None when sealed for another computer."""
    out = []
    for block in re.split(
        rf"\b{word}-BEGIN", log
    ):  # a job that finds two things wrong seals each by itself
        body = "".join(re.findall(rf"\b{word} ([A-Za-z0-9+/=]+)", block))
        if not body:
            continue
        done = subprocess.run(
            [
                "openssl",
                "cms",
                "-decrypt",
                "-binary",
                "-inform",
                "DER",
                "-inkey",
                os.path.join(KEYS, f"{tag}.key"),
                os.path.join(KEYS, f"{tag}.pem"),
            ],
            input=base64.b64decode(body),
            capture_output=True,
        )
        if done.returncode:
            return None
        out.append(zlib.decompress(done.stdout))
    return b"\n\n".join(out)


def open_sealed(log, tag):
    """The details in a job's log, or an empty text when it has none."""
    raw = unseal(log, tag, "SEALED")
    return (
        "(the details were sealed for another computer)"
        if raw is None
        else raw.decode("utf-8", "replace")
    )


def save_pictures(log, tag, folder):
    """Writes the pictures in a job's log to folder and returns their names."""
    raw = unseal(log, tag, "PICTURES")
    if not raw:
        return []
    os.makedirs(folder, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        for name in z.namelist():
            with open(os.path.join(folder, os.path.basename(name)), "wb") as f:
                f.write(z.read(name))
        return z.namelist()


def read(run_id, wait, short=False):
    end = time.time() + wait
    while True:
        run = json.loads(gh(f"repos/{REPO}/actions/runs/{run_id}"))
        if run["status"] == "completed":
            break
        if time.time() > end:
            print(f"Still running. Read it later with: ask.py --read {run_id}")
            return 2
        time.sleep(20)
    tag = re.search(r"[0-9a-f]{12}", run["display_title"])
    tag = tag.group(0) if tag else ""
    for job in json.loads(gh(f"repos/{REPO}/actions/runs/{run_id}/jobs?per_page=100"))[
        "jobs"
    ]:
        sdk = job["name"].split(" / ")[-1]
        if job["conclusion"] == "skipped":
            continue
        if sdk == "plan":
            if job["conclusion"] != "success":
                print("The run could not start: check the SDK names.")
            continue
        if short and job["conclusion"] == "success":
            continue
        log = gh(f"repos/{REPO}/actions/jobs/{job['id']}/logs")
        result = re.findall(r"RESULT (.*)", log)
        result = list(
            {line.split(":")[0]: line for line in result}.values()
        )  # one job can answer several questions
        print(
            "\n".join(result) if result else f"{sdk}: no result ({job['conclusion']})"
        )
        details = open_sealed(log, tag)
        if details:
            out = os.path.join(KEYS, f"{run_id}-{sdk}.txt")
            with open(out, "w", encoding="utf-8") as f:
                f.write(details)
            print(f"  details: {out}")
        folder = os.path.join(KEYS, f"{run_id}-{sdk}-pictures")
        names = save_pictures(log, tag, folder)
        if names:
            print(f"  {len(names)} pictures: {folder}")
    print(run["html_url"])
    return 0 if run["conclusion"] == "success" else 1


def look_note(refs):
    """Where the run that looks at these branches is remembered. It is named after their newest commits, so a push asks anew."""
    heads = {}
    for repo, ref in sorted(refs.items()):
        # A pull request's merge ref moves with main, so its own newest commit names it.
        ref = re.sub(r"^(refs/)?(pull/\d+)/merge$", r"\2/head", ref)
        heads[repo.lower()] = json.loads(gh(f"repos/RokctAI/{repo}/commits/{ref}"))[
            "sha"
        ]
    name = hashlib.sha256(json.dumps(heads, sort_keys=True).encode()).hexdigest()[:16]
    return os.path.join(KEYS, f"look-{name}.txt")


def unread_look(note):
    """The run an earlier question of the last hour started and nobody has read to the end, or None."""
    try:
        if time.time() - os.path.getmtime(note) < 3600:
            with open(note, encoding="utf-8") as f:
                return f.read().strip() or None
    except FileNotFoundError:
        pass
    return None


def read_look(run_id, wait, note):
    """Reads a look at the calls. Until it has ended it stays remembered, so that asking again goes on with the same run."""
    code = read(run_id, wait)
    if code != 2 and os.path.exists(note):
        os.remove(note)
    return code


def nightly():
    """The newest finished run of everything on main: one line for each part that failed."""
    runs = json.loads(
        gh(f"repos/{REPO}/actions/workflows/{NIGHTLY}/runs?status=completed&per_page=1")
    )["workflow_runs"]
    if not runs:
        print("No night has run yet.")
        return 2
    print(
        f"{runs[0]['created_at']}: {'everything passed' if runs[0]['conclusion'] == 'success' else 'these failed'}"
    )
    return read(runs[0]["id"], 0, short=True)


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "sdks", nargs="*", help='SDK names (repo names with --server), or "all"'
    )
    ap.add_argument(
        "--ref",
        action="append",
        default=[],
        metavar="REPO=REF",
        help="test this branch, not main",
    )
    ap.add_argument(
        "--test",
        action="append",
        default=[],
        metavar="FILE",
        help="only this test file (with --server: only the test files whose path holds this word)",
    )
    ap.add_argument(
        "--pictures",
        nargs="?",
        const="1",
        default="",
        metavar="WORD",
        help="also bring back the PNGs that render tests draw, or the website's pages; with a word only those that have it in their name",
    )
    ap.add_argument(
        "--windows",
        action="store_true",
        help="on a real Windows computer, not on Linux",
    )
    ap.add_argument(
        "--zone",
        metavar="NAME",
        help="as a phone in this time zone, e.g. Africa/Johannesburg (default UTC)",
    )
    ap.add_argument(
        "--server",
        action="store_true",
        help="the server and website tests; name repos, not SDKs",
    )
    ap.add_argument(
        "--calls",
        action="store_true",
        help="only look whether the server knows every call the apps and websites name, and whether every app can be put together",
    )
    ap.add_argument(
        "--site",
        action="store_true",
        help="use a website in a real browser; name its repo, e.g. sticks-web",
    )
    ap.add_argument(
        "--app",
        action="store_true",
        help="open the phone app on an emulator; name its repo, e.g. paas_driver, or all",
    )
    ap.add_argument(
        "--brand",
        default="",
        help='with --app: open the app as built for one business, e.g. "southriver"',
    )
    ap.add_argument(
        "--native",
        action="store_true",
        help="an SDK's own Android code (dart/test/native/android), on an emulator",
    )
    ap.add_argument(
        "--how",
        default="",
        help='with --app: "steps" (made-up data) or "installed" (as people get it); both when left out',
    )
    ap.add_argument(
        "--nightly",
        action="store_true",
        help="read what last night's run of everything said",
    )
    ap.add_argument("--read", metavar="RUN_ID", help="read a run started before")
    ap.add_argument(
        "--wait", type=int, default=540, help="seconds to wait (default 540)"
    )
    ap.add_argument(
        "--tool-ref",
        default="main",
        metavar="REF",
        help="this repo's branch to run the tool from (default main)",
    )
    a = ap.parse_args()
    if a.read:
        return read(a.read, a.wait)
    if a.nightly:
        return nightly()
    if bool(a.sdks) == a.calls:
        ap.error("--calls takes no names" if a.calls else "name at least one SDK")
    if a.zone and (a.calls or a.server or a.site or a.app or a.native):
        ap.error("--zone goes with an SDK's app tests only")
    if (
        a.zone and a.zone not in zoneinfo.available_timezones()
    ):  # a wrong name would quietly run as UTC
        ap.error(f"no time zone {a.zone}")
    refs = dict(r.split("=", 1) for r in a.ref)
    tag = os.urandom(6).hex()
    workflow = (
        CALLS
        if a.calls
        else SERVER
        if a.server
        else SITES
        if a.site
        else PHONE
        if a.app or a.native
        else APPS
    )
    inputs = {"refs": json.dumps(refs), "cert": new_key(tag), "tag": tag}
    if a.calls:
        if a.server or a.pictures or a.windows or a.test:
            ap.error("--calls takes only --ref")
        # GitHub's line can be longer than one command may wait. Asking again must not go to the end of that line.
        note = (
            look_note(refs) if refs else ""
        )  # main alone moves all day, so that is always asked anew
        earlier = unread_look(note)
        if earlier:
            print(f"Run {earlier} already looks at this, going on with it.")
            return read_look(earlier, a.wait, note)
    elif a.server:
        if a.windows or len(a.test) > 1:
            ap.error("--server takes no --windows, and one --test word at most")
        inputs.update(
            repos=" ".join(a.sdks),
            word="".join(a.test),
            **({"pictures": a.pictures} if a.pictures else {}),
        )
    elif a.site:
        if a.windows or a.test:
            ap.error("--site takes no --test or --windows")
        inputs.update(sites=" ".join(a.sdks), pictures=a.pictures)
    elif a.native:
        if a.windows or a.test or len(a.sdks) > 1:
            ap.error("--native takes one SDK, --ref and --pictures")
        inputs.update(native=a.sdks[0], pictures="1" if a.pictures else "")
    elif a.app:
        if a.windows or a.test:
            ap.error("--app takes no --test or --windows")
        inputs.update(
            apps=" ".join(a.sdks),
            pictures="1" if a.pictures else "",
            **({"how": a.how} if a.how else {}),
            **({"brand": a.brand} if a.brand else {}),
        )
    else:
        inputs.update(
            sdks=" ".join(a.sdks),
            tests=" ".join(a.test),
            pictures=a.pictures,
            # Named only when asked for, so a branch from before it still runs.
            **({"windows": "1"} if a.windows else {}),
            **({"zone": a.zone} if a.zone else {}),
        )
    gh(
        "-X",
        "POST",
        f"repos/{REPO}/actions/workflows/{workflow}/dispatches",
        body={"ref": a.tool_ref, "inputs": inputs},
    )
    for _ in range(12):
        time.sleep(5)
        runs = json.loads(
            gh(f"repos/{REPO}/actions/workflows/{workflow}/runs?per_page=20")
        )["workflow_runs"]
        mine = [r["id"] for r in runs if tag in r["display_title"]]
        if mine:
            print(f"Run {mine[0]} started.")
            if a.calls and note:
                with open(note, "w", encoding="utf-8") as f:
                    f.write(str(mine[0]))
                return read_look(mine[0], a.wait, note)
            return read(mine[0], a.wait)
    print("GitHub took the request but shows no run yet.")
    return 2


if __name__ == "__main__":
    sys.exit(main())
