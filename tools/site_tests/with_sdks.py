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
"""with_sdks.py SITE WORK REPO...: puts the SDKs of the checked-out repos WORK/REPO into a website's committed SDK
cache, as its own refresh would, so that a change can be tried on the site before it is merged. The other SDKs stay as
the site has them. The site's folder is a throw-away checkout; nothing is committed."""

import hashlib
import json
import os
import shutil
import sys

SKIP = {
    ".git",
    "node_modules",
    "__pycache__",
    ".next",
    "build",
}  # compose.sh HASH_EXCLUDED_DIRS


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read().replace(b"\r\n", b"\n")).hexdigest()


def content(folder):
    """compose.sh cache_dir_hash."""
    out = []
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d not in SKIP]
        out += [
            (
                os.path.relpath(os.path.join(root, f), folder).replace("\\", "/"),
                sha(os.path.join(root, f)),
            )
            for f in files
            if not f.endswith(".pyc")
        ]
    h = hashlib.sha256()
    for rel, digest in sorted(out):
        h.update(f"{rel}\0{digest}\n".encode())
    return h.hexdigest()


def put(site, work, repos):
    lock_path = os.path.join(site, ".rokct", "lock.json")
    with open(lock_path, encoding="utf-8") as f:
        lock = json.load(f)
    done, repos = [], {r.lower() for r in repos}
    for sdk in lock["sdks"]:
        repo = sdk["git"].rstrip("/").removesuffix(".git").rsplit("/", 1)[-1].lower()
        if repo not in repos:
            continue
        cache = os.path.join(site, *sdk["cache"].split("/"))
        shutil.rmtree(cache)
        shutil.copytree(
            os.path.join(work, repo, *sdk["path"].split("/")[2:]),
            cache,
            ignore=shutil.ignore_patterns(*SKIP),
        )
        with open(os.path.join(cache, "manifest.json"), encoding="utf-8") as f:
            sdk["version"] = json.load(f)["version"]
        sdk.update(
            install_py_sha256=sha(os.path.join(cache, "install.py")),
            content_sha256=content(cache),
        )
        done.append(sdk["name"])
    state = os.path.join(site, ".rokct", "cache", "install_state.json")
    if os.path.exists(state):
        os.remove(
            state
        )  # what the old copies put where; a refresh drops it too, and with it menu lines would come twice
    with open(lock_path, "w", encoding="utf-8") as f:
        json.dump(lock, f, indent=2)
    # The installers write down the lines they put into shared files and put the old ones back too: a line an SDK has
    # changed since, like a menu entry, would then stand there twice.
    state_path = os.path.join(site, ".rokct", "cache", "install_state.json")
    if os.path.exists(state_path):
        with open(state_path, encoding="utf-8") as f:
            state = json.load(f)
        for name in done:
            state.get("packages", {}).get(name, {}).pop("integrations", None)
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)
    return done


if __name__ == "__main__":
    print(
        "From the branches:",
        ", ".join(put(sys.argv[1], sys.argv[2], sys.argv[3:])) or "nothing",
    )
