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
"""Runs the tests of an SDK's own Android code (Kotlin) on an emulator, on a GitHub runner of this public repo.

An SDK that has such tests keeps them in dart/test/native/android, a small Gradle project that takes the code from the
SDK's templates. Like the other tests here only counts are printed; what failed, and the lines a test logs as FACT, go
out sealed for whoever asked.

  native.py fetch WORK SDK   -> clones the SDK's repo (GH_TOKEN, REFS)
  native.py build WORK SDK   -> builds the tests
  native.py open  WORK SDK   -> runs them on the emulator that is up, and says RESULT
"""

import glob
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, os.pardir, "sdk_tests"))
import run  # noqa: E402


PICTURES = "/data/local/tmp/pictures"  # a test's screencap writes here; it stays when the tests are taken off the phone


def folder_of(work, sdk):
    return os.path.join(work, run.SDKS[sdk], "dart", "test", "native", "android")


def fetch(work, sdk):
    # core beside it: a test may take what an SDK shares with it as it stands, like the look of every app's notifications.
    run.REPOS = list(dict.fromkeys([run.SDKS[sdk].split("/")[0], "core"]))
    refs = json.loads(os.environ.get("REFS") or "{}")
    os.environ["REFS"] = json.dumps(
        {r: ref for r, ref in refs.items() if r in run.REPOS}
    )
    os.environ.pop("PICTURES", None)
    run.fetch(work)


def gradle(folder, *args):
    return run.quiet(["gradle", "--no-daemon", "--console=plain", *args], folder)


def build(work, sdk):
    folder = folder_of(work, sdk)
    if not os.path.isdir(folder):
        run.say(f"RESULT {sdk}: has no tests of Android code")
        return 1
    if gradle(folder, "assembleDebug", "assembleDebugAndroidTest"):
        run.say(f"RESULT {sdk}: its Android code does not build")
        run.seal("".join(run.LOG)[-60000:])
        return 1
    return 0


def bring_pictures(work, sdk):
    """What the tests put into PICTURES on the phone, for whoever asked for it."""
    drawn = os.path.join(work, "pictures", "build", "render")
    os.makedirs(drawn, exist_ok=True)
    subprocess.run(
        ["adb", "pull", f"{PICTURES}/.", drawn], check=False, capture_output=True
    )
    run.seal_pictures(sdk, os.path.join(work, "pictures"))


def open_it(work, sdk):
    folder = folder_of(work, sdk)
    subprocess.run(
        ["adb", "shell", f"rm -rf {PICTURES}; mkdir -p {PICTURES}"],
        check=False,
        capture_output=True,
    )
    subprocess.run(["adb", "logcat", "-G", "8M"], check=False, capture_output=True)
    subprocess.run(["adb", "logcat", "-c"], check=False, capture_output=True)
    code = gradle(folder, "connectedDebugAndroidTest")
    log = subprocess.run(
        ["adb", "logcat", "-d", "-v", "tag"],
        capture_output=True,
        text=True,
        errors="replace",
    ).stdout.splitlines()
    facts = [line for line in log if line.startswith("I/FACT")]
    counts, failed = {"passed": 0, "failed": 0, "skipped": 0}, []
    for path in glob.glob(
        os.path.join(
            folder, "app", "build", "outputs", "androidTest-results", "**", "*.xml"
        ),
        recursive=True,
    ):
        for case in ET.parse(path).getroot().iter("testcase"):
            bad = (
                case.find("failure")
                if case.find("failure") is not None
                else case.find("error")
            )
            kind = (
                "failed"
                if bad is not None
                else "skipped"
                if case.find("skipped") is not None
                else "passed"
            )
            counts[kind] += 1
            if bad is not None:
                failed.append(f"FAILED {case.get('name')}\n{(bad.text or '')[:4000]}")
    run.say(
        f"RESULT {sdk} (Android code): {counts['passed']} passed, {counts['failed']} failed, {counts['skipped']} skipped"
    )
    if os.environ.get("PICTURES") == "1":
        bring_pictures(work, sdk)
    ours = [
        line
        for line in log
        if line[:2] == "E/" or "SpeechRecogn" in line or "AndroidRuntime" in line
    ][-400:]
    run.seal(
        "\n".join(
            facts
            + [""]
            + failed
            + (["", *ours, "".join(run.LOG)[-15000:]] if code else [])
        )
    )
    return 0 if code == 0 and counts["passed"] and not counts["failed"] else 1


if __name__ == "__main__":
    what, at, name = sys.argv[1:4]
    if name not in run.SDKS:
        sys.exit("Unknown SDK")
    try:
        sys.exit(
            {"fetch": fetch, "build": build, "open": open_it}[what](
                os.path.abspath(at), name
            )
            or 0
        )
    except Exception as e:
        # A traceback could quote a private file; the kind of error can't.
        sys.exit(f"The test run itself broke: {type(e).__name__}")
