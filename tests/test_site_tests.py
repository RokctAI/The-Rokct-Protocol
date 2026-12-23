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
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = [os.path.join(ROOT, "tools", "site_tests")]
import sites  # noqa: E402
import with_sdks  # noqa: E402


class SiteTests(unittest.TestCase):
    def test_plan(self):
        self.assertEqual(
            [(r["site"], r["size"]) for r in sites.plan("all")][:2],
            [("sticks-web", "phone"), ("sticks-web", "computer")],
        )
        for wrong in ("", "nothing-of-ours"):
            with self.assertRaises(SystemExit):
                sites.plan(wrong)

    def test_every_site_has_its_visits_and_known_checks_name_a_site(self):
        folder = os.path.dirname(sites.__file__)
        for name in sites.SITES.values():
            self.assertTrue(os.path.isfile(os.path.join(folder, name + ".mjs")))
        with open(os.path.join(folder, "known.json"), encoding="utf-8") as f:
            known = json.load(f)
        self.assertEqual(set(known) - {"_"} - set(sites.SITES.values()), set())
        for checks in (v for k, v in known.items() if k != "_"):
            for name, where in checks.items():
                self.assertRegex(where, "queue", name)

    def test_only_the_named_sdks_are_replaced(self):
        with tempfile.TemporaryDirectory() as tmp:

            def put(path, text):
                path = os.path.join(tmp, path)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text)

            sdks = []
            for sdk, repo in (("auth", "Users"), ("agent", "agent")):
                for at in (
                    f"site/.rokct/cache/{sdk}",
                    f"work/{repo.lower()}/{sdk}/nextjs",
                ):
                    put(f"{at}/install.py", at[:4])
                    put(f"{at}/manifest.json", json.dumps({"version": at[:4]}))
                put(f"site/.rokct/cache/{sdk}/gone.ts", "old")
                sdks.append(
                    {
                        "name": f"{sdk}_sdk",
                        "git": f"https://github.com/RokctAI/{repo}",
                        "path": f"../{repo}/{sdk}/nextjs",
                        "cache": f".rokct/cache/{sdk}",
                        "version": "site",
                        "content_sha256": "old",
                        "install_py_sha256": "old",
                    }
                )
            put("site/.rokct/lock.json", json.dumps({"sdks": sdks}))
            self.assertEqual(
                with_sdks.put(
                    os.path.join(tmp, "site"), os.path.join(tmp, "work"), ["Users"]
                ),
                ["auth_sdk"],
            )
            with open(
                os.path.join(tmp, "site/.rokct/lock.json"), encoding="utf-8"
            ) as f:
                auth, agent = json.load(f)["sdks"]
            cache = os.path.join(tmp, "site/.rokct/cache/auth")
            self.assertEqual(sorted(os.listdir(cache)), ["install.py", "manifest.json"])
            self.assertEqual(
                (auth["version"], auth["content_sha256"]),
                ("work", with_sdks.content(cache)),
            )
            self.assertEqual(
                (agent["version"], agent["content_sha256"]), ("site", "old")
            )


if __name__ == "__main__":
    unittest.main()
