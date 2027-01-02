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
"""Can every phone app still be put together with the SDKs as they are?

An app repo keeps its own copies of some of the SDKs' native files (android/, ios/, windows/), and the composer stops on purpose
when one of them is older than the SDK's (`check_host_copies` in core/utils/flutter/sdk_composer.py). So one new line in core's
`MainActivity.kt` kept six apps from being released for two days, and nobody was told (24 December 2026, agent queue item 1034).
This composes every app as its release does, up to where Flutter is needed. That takes seconds, so every test run does it.

  fits.py WORK     WORK holds the app repos and the SDK repos beside each other, as `server.py fetch-apps` leaves them
"""

import concurrent.futures
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import apps  # noqa: E402

MINUTES = 5  # for one app
HOW = """What to do: for each app named here, make a branch of its repo that does what its lines say, and ask again with --ref APP=BRANCH
beside the SDK's own --ref. Merge the apps' branches right after the SDK's, with [skip ci], so that nothing is published."""


def fit(work, app):
    """None when the app can be put together, or why not."""
    folder = os.path.join(work, app)
    env = {k: v for k, v in os.environ.items() if k not in ("SEAL_CERT", "GH_TOKEN")}
    try:
        done = subprocess.run(
            apps.compose(folder),
            cwd=folder,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=MINUTES * 60,
        )
    except subprocess.TimeoutExpired:
        return f"not done after {MINUTES} minutes"
    except OSError as e:
        return f"could not be started: {e}"
    if not done.returncode:
        return None
    said = done.stdout.decode("utf-8", "replace").strip()
    why = re.search(r"^\[!\] Compose FAILED.*", said, re.M | re.S)
    said = why.group(0) if why else "\n".join(said.splitlines()[-40:])
    # An installer that fails says only where it wrote the reason.
    for path in re.findall(r"Error log written to: (\S+)", said):
        if os.path.isfile(os.path.join(folder, path)):
            said += "\n" + apps.read(folder, path)[-4000:]
    return said


def main():
    work = os.path.abspath(sys.argv[1])
    here = [app for app in apps.APPS if os.path.isdir(os.path.join(work, app))]
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        found = {
            app: why
            for app, why in zip(here, pool.map(lambda app: fit(work, app), here))
            if why
        }
    for app, why in found.items():
        print(f"== {app}\n{why}\n")
    if found:
        print(HOW + "\n")
    print(
        f"{len(here)} apps, {len(found)} can't be put together"
        + (": " + " ".join(found) if found else "")
    )
    return 1 if found or not here else 0


if __name__ == "__main__":
    sys.exit(main())
