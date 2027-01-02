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
cache, as its own refresh would, so that a change can be tried on the site before it is merged. An SDK that the site's
template lists and the site doesn't have yet joins it once it has pages for it. The other SDKs stay as the site has them. The site's folder is a throw-away checkout; nothing is committed."""

import hashlib
import json
import os
import shutil
import sys

NEXTJS = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    os.pardir,
    os.pardir,
    "core",
    "utils",
    "nextjs",
)
sys.path.insert(0, NEXTJS)
import sdk_composer  # noqa: E402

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


def template(app_type):
    path = os.path.join(NEXTJS, "composer", f"{app_type}_web.json")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return json.load(f)["sdks"]


def names(site):
    """The SDKs that the site is built with, by its lock; none for a site without one."""
    path = os.path.join(site, ".rokct", "lock.json")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [sdk["name"] for sdk in json.load(f)["sdks"]]


def put(site, work, repos):
    lock_path = os.path.join(site, ".rokct", "lock.json")
    with open(lock_path, encoding="utf-8") as f:
        lock = json.load(f)
    done, repos = [], {r.lower() for r in repos}
    own = {e["name"] for e in template(lock.get("app_type")) if e.get("own_block_only")}
    have = {sdk["name"] for sdk in lock["sdks"]}
    for entry in template(lock.get("app_type")):
        if entry["name"] not in have:
            name = entry["name"].removesuffix("_sdk")
            lock["sdks"].append(
                {
                    "name": entry["name"],
                    "home_sdk": False,
                    "cache": f".rokct/cache/{name}",
                    "git": entry["git"],
                    "path": entry["path"],
                    "ref": entry["ref"],
                    "commit": None,
                }
            )
    for sdk in list(lock["sdks"]):
        repo = sdk["git"].rstrip("/").removesuffix(".git").rsplit("/", 1)[-1].lower()
        new = sdk["name"] not in have
        if repo not in repos:
            if new:
                lock["sdks"].remove(sdk)
            continue
        source = os.path.join(work, repo, *sdk["path"].split("/")[2:])
        with open(os.path.join(source, "manifest.json"), encoding="utf-8") as f:
            manifest = json.load(f)
        block = (manifest.get("app_type") or {}).get(lock.get("app_type"))
        if new and not block:
            lock["sdks"].remove(sdk)
            continue
        cache = os.path.join(site, *sdk["cache"].split("/"))
        shutil.rmtree(cache, ignore_errors=new)
        shutil.copytree(source, cache, ignore=shutil.ignore_patterns(*SKIP))
        if sdk["name"] in own and block and block.get("common") is False:
            sdk_composer.keep_only_named_files(cache, block)
        sdk["version"] = manifest["version"]
        sdk.update(
            install_py_sha256=sha(os.path.join(cache, "install.py")),
            content_sha256=content(cache),
        )
        done.append(sdk["name"])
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
