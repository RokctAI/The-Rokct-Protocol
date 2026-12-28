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
"""check_sticks_web.py WORK: is a web page of any SDK missing from usesticks.com without anybody saying so?

Ray, 2026-12-23: "means pages in sdks nextjs/ didnt get composed to site", "it must take all sdks now except betassist". The
site had a list of its own with five SDKs, and nothing said that the others were not on it. WORK holds a checkout of every
SDK repo (tools/sdk_tests fetches them). The site's list is core/utils/nextjs/composer/sticks_web.json, and this fails when:

- an SDK has a Next.js half and is neither in "sdks" nor in "not_on_the_site" (only Ray's word puts one there);
- an SDK's pages that are not on the site are not the number that "waiting" gives, each with its item on the agent queue:
  a new page goes on the site (the SDK's app_type.sticks block) or is counted there, and one that joined is taken off. The page and its count stand in two repos, so the count comes
  first, as "coming" with the pull request that brings the pages: until that is merged both numbers are right. Whoever
  merges it adds "coming" to "pages" then;
- the list names an SDK that isn't there any more.
"""

import glob
import json
import os
import sys

TEMPLATE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    os.pardir,
    "core",
    "utils",
    "nextjs",
    "composer",
    "sticks_web.json",
)
OLD_SHOP = (
    "templates/app/admin/",
    "templates/app/manager/",
)  # the kernel's, which the site takes out again (its compose.sh)


def halves(work):
    """{name: its folder} of every Next.js half in WORK/<repo>/nextjs and WORK/<repo>/<sdk>/nextjs."""
    out, seen = {}, set()
    for path in sorted(
        glob.glob(os.path.join(work, "*", "nextjs", "manifest.json"))
        + glob.glob(os.path.join(work, "*", "*", "nextjs", "manifest.json"))
    ):
        if os.path.realpath(path) in seen or "/.rokct/" in path:
            continue
        seen.add(os.path.realpath(path))
        with open(path, encoding="utf-8") as f:
            out[json.load(f)["name"]] = os.path.dirname(path)
    return out


def not_shown(folder, own_block_only):
    """The pages of one SDK that don't reach the site."""
    with open(os.path.join(folder, "manifest.json"), encoding="utf-8") as f:
        block = (json.load(f).get("app_type") or {}).get("sticks") or {}
    pages = [
        os.path.relpath(p, folder).replace(os.sep, "/")
        for p in glob.glob(
            os.path.join(folder, "templates", "**", "page.tsx"), recursive=True
        )
    ]
    if not own_block_only:
        return [p for p in pages if p.startswith(OLD_SHOP)]
    shown = [
        os.path.normpath(i["from"]).replace(os.sep, "/")
        for i in block.get("installs") or []
        if isinstance(i, dict) and i.get("from")
    ]
    return [p for p in pages if not any(p == s or p.startswith(s + "/") for s in shown)]


def problems(work, template):
    found, out = halves(work), []
    listed = {s["name"]: s for s in template["sdks"]}
    waiting, left_out = template["waiting"], template["not_on_the_site"]
    for name in sorted(set(found) - set(listed) - set(left_out)):
        out.append(
            f"{name} has web pages and is not on usesticks.com's list: add it to sdks in sticks_web.json"
        )
    for name in sorted((set(listed) | set(waiting)) - set(found)):
        out.append(
            f"{name} is in sticks_web.json and has no Next.js half any more: take it out"
        )
    for name in sorted(set(listed) & set(found)):
        left = len(not_shown(found[name], listed[name].get("own_block_only")))
        said = (waiting.get(name) or {}).get("pages", 0)
        coming = (waiting.get(name) or {}).get("coming") or {}
        if coming and not coming.get("pr"):
            out.append(
                f"{name}: coming in sticks_web.json doesn't name its pull request"
            )
        if left > said + coming.get("pages", 0):
            out.append(
                f"{name}: {left - said - coming.get('pages', 0)} page(s) are not on usesticks.com and nobody said so. Put them in its app_type.sticks "
                "block, or count them under waiting in sticks_web.json with their queue item"
            )
        elif left < said:
            out.append(
                f"{name}: only {left} page(s) still wait, and waiting in sticks_web.json says {said}"
            )
        elif said and not waiting[name].get("queue"):
            out.append(
                f"{name}: waiting in sticks_web.json has no queue item for its {said} page(s)"
            )
    return out


def main(work):
    with open(TEMPLATE, encoding="utf-8") as f:
        template = json.load(f)
    found = problems(work, template)
    if not halves(work):
        found = [f"no SDK with a Next.js half in {work}"]
    for line in found:
        print(line)
    print(
        f"RESULT usesticks.com's list: {'complete' if not found else f'{len(found)} to put right'}"
    )
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
