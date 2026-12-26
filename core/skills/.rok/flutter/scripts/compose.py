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

"""
The-Rokct-Protocol: compose.py wrapper for Flutter
Fetches sdk_composer.py and sdk_installer_base.py from GitHub pinned to
PROTOCOL_REF, verifies their SHA-256, then executes the composer locally.
"""

import hashlib, os, sys, subprocess, tempfile, time, urllib.request

# A CI runner can lose its connection to raw.githubusercontent.com for a few
# seconds (TLS handshake or read timeouts), and that server can be busy for a
# minute (503, 2026-12-26). One failed read must not look like a missing
# composer, so each script is tried for a minute and a half before giving up.
FETCH_ATTEMPTS = 7
FETCH_MAX_DELAY_SECONDS = 30
FETCH_TIMEOUT_SECONDS = 30

# Pinned by tools/gen_protocol_lock.py - do not edit these constants by hand.
PROTOCOL_REF = "16a273374ca5b27b150b8db607a5e87326b69d4e"
COMPOSER_PATH = "core/utils/flutter/sdk_composer.py"
INSTALLER_BASE_PATH = "core/utils/flutter/sdk_installer_base.py"
GITHUB_RAW_BASE = (
    f"https://raw.githubusercontent.com/RokctAI/The-Rokct-Protocol/{PROTOCOL_REF}"
)
EXPECTED_SHA256 = {
    "core/utils/flutter/sdk_composer.py": "91005e30e3219c7c3365173184f1bc80fa58f4773f77a7967ca91a86b40eb946",
    "core/utils/flutter/sdk_installer_base.py": "1d51d5874fae00a598537b4998a5c740f75c47d2b55d863bbaf3fa931ab4b71a",
}


def fetch_script(path):
    url = f"{GITHUB_RAW_BASE}/{path}"
    data = None
    last_error = None
    for attempt in range(1, FETCH_ATTEMPTS + 1):
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": "Mozilla/5.0",
                    "X-Trace-Id": "flutter-bootstrap",
                },
            )
            with urllib.request.urlopen(req, timeout=FETCH_TIMEOUT_SECONDS) as resp:
                if resp.status == 200:
                    data = resp.read()
                    break
                last_error = f"HTTP {resp.status}"
        except Exception as exc:  # network, TLS, timeout or HTTP error
            last_error = repr(exc)
        if attempt < FETCH_ATTEMPTS:
            time.sleep(min(2**attempt, FETCH_MAX_DELAY_SECONDS))
    if data is None:
        print(
            f"[compose] Could not fetch {path} at {PROTOCOL_REF} after "
            f"{FETCH_ATTEMPTS} attempts: {last_error}",
            file=sys.stderr,
        )
        return None
    digest = hashlib.sha256(data).hexdigest()
    if digest != EXPECTED_SHA256[path]:
        print(
            f"[compose] Integrity check failed for {path} (ref {PROTOCOL_REF}):",
            file=sys.stderr,
        )
        print(f"[compose]   expected sha256 {EXPECTED_SHA256[path]}", file=sys.stderr)
        print(f"[compose]   actual   sha256 {digest}", file=sys.stderr)
        print("[compose] Refusing to execute unverified code.", file=sys.stderr)
        sys.exit(1)
    return data.decode("utf-8")


def main():
    composer_code = fetch_script(COMPOSER_PATH)
    installer_base_code = fetch_script(INSTALLER_BASE_PATH)

    if not composer_code or not installer_base_code:
        print("Error: Flutter composer scripts not found on GitHub.", file=sys.stderr)
        sys.exit(1)

    # Write both to the current working directory temporarily so imports match.
    # sdk_installer_base.py must land in .rokct/ specifically: each cached SDK's
    # install.py does sys.path.append(os.path.join(os.getcwd(), '.rokct')) before
    # importing it, so writing it to the cwd root (as this used to do) causes
    # "ModuleNotFoundError: No module named 'sdk_installer_base'" for every SDK.
    tmp_composer = os.path.join(os.getcwd(), "_tmp_sdk_composer.py")
    rokct_dir = os.path.join(os.getcwd(), ".rokct")
    os.makedirs(rokct_dir, exist_ok=True)
    tmp_installer_base = os.path.join(rokct_dir, "sdk_installer_base.py")

    with open(tmp_composer, "w", encoding="utf-8") as f:
        f.write(composer_code)

    # Always overwrite with the freshly-fetched copy: a stale local file left
    # over from a prior run must never shadow fixes pushed to GitHub.
    with open(tmp_installer_base, "w", encoding="utf-8") as f:
        f.write(installer_base_code)

    try:
        result = subprocess.run(
            [sys.executable, tmp_composer] + sys.argv[1:], check=False
        )
        sys.exit(result.returncode)
    finally:
        if os.path.exists(tmp_composer):
            os.unlink(tmp_composer)
        if os.path.exists(tmp_installer_base):
            os.unlink(tmp_installer_base)


if __name__ == "__main__":
    main()
