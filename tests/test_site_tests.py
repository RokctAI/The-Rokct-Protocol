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
from unittest import mock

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
        for asked, (_, name, _) in sites.SITES.items():
            if asked in sites.OWN:  # its visits stand with its SDK, not here
                self.assertRegex(
                    sites.OWN[asked], r"^\.rokct/cache/\w+/tests/\w+\.mjs$"
                )
                self.assertEqual(name, "")
            else:
                self.assertTrue(
                    os.path.isfile(os.path.join(folder, name + ".mjs")), asked
                )
        with open(os.path.join(folder, "known.json"), encoding="utf-8") as f:
            known = json.load(f)
        self.assertEqual(
            set(known)
            - {"_"}
            - {visits for _, visits, _ in sites.SITES.values() if visits},
            set(),
        )
        for checks in (v for k, v in known.items() if k != "_"):
            for name, where in checks.items():
                self.assertRegex(where, "queue", name)

    def test_the_first_paper_is_printed_by_the_servers_own_printer(self):
        with tempfile.TemporaryDirectory() as work:
            os.makedirs(os.path.join(work, "core", "pulsar", "pulsar"))
            printed = os.path.join(work, "printed")
            for name, text in (
                ("__init__.py", ""),
                (
                    "print_pdf.py",
                    f"def get_pdf(html, timeout):\n    open({printed!r}, 'w').write(html)\n",
                ),
            ):
                with open(
                    os.path.join(work, "core", "pulsar", "pulsar", name),
                    "w",
                    encoding="utf-8",
                ) as f:
                    f.write(text)
            self.assertGreater(sites.first_paper(work), 0)
            self.assertTrue(os.path.isfile(printed))

    def test_a_site_whose_sdk_has_no_visits_yet_is_not_built(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.object(sites.run, "quiet") as build,
            mock.patch.object(sites.run, "say") as say,
        ):
            os.makedirs(os.path.join(tmp, "hosting"))
            with mock.patch.dict(os.environ, {"REFS": "{}"}):
                self.assertEqual(sites.test(tmp, "hosting", "phone"), 0)
            build.assert_not_called()
            say.assert_called_once_with(
                "RESULT hosting-phone: the site has no test of its own yet"
            )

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
            put(
                "site/.rokct/cache/install_state.json",
                json.dumps(
                    {
                        "packages": {
                            "auth_sdk": {"integrations": ["old"]},
                            "agent_sdk": {},
                        }
                    }
                ),
            )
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
            with open(
                os.path.join(tmp, "site/.rokct/cache/install_state.json"),
                encoding="utf-8",
            ) as f:
                self.assertEqual(
                    json.load(f), {"packages": {"auth_sdk": {}, "agent_sdk": {}}}
                )  # nothing the old copy put in comes back
            cache = os.path.join(tmp, "site/.rokct/cache/auth")
            self.assertEqual(sorted(os.listdir(cache)), ["install.py", "manifest.json"])
            self.assertEqual(
                (auth["version"], auth["content_sha256"]),
                ("work", with_sdks.content(cache)),
            )
            self.assertEqual(
                (agent["version"], agent["content_sha256"]), ("site", "old")
            )

    def test_an_sdk_on_the_list_joins_once_it_has_pages_for_the_site(self):
        with tempfile.TemporaryDirectory() as tmp:

            def put(path, text=""):
                path = os.path.join(tmp, path)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text)

            block = {
                "sticks": {
                    "common": False,
                    "installs": [{"from": "templates/sticks", "to": "app"}],
                }
            }
            for sdk, manifest in (
                ("erp", {"version": "2", "app_type": block}),
                ("hrms", {"version": "2"}),
            ):
                put(f"work/pay/{sdk}/nextjs/install.py")
                put(f"work/pay/{sdk}/nextjs/manifest.json", json.dumps(manifest))
            put("work/pay/erp/nextjs/templates/sticks/page.tsx")
            put("work/pay/erp/nextjs/templates/app/old.tsx")
            put("site/.rokct/lock.json", json.dumps({"app_type": "sticks", "sdks": []}))
            entries = [
                {
                    "name": f"{n}_sdk",
                    "own_block_only": True,
                    "git": "https://github.com/RokctAI/pay",
                    "path": f"../pay/{n}/nextjs",
                    "ref": "main",
                }
                for n in ("erp", "hrms")
            ]
            with mock.patch.object(with_sdks, "template", lambda app_type: entries):
                self.assertEqual(
                    with_sdks.put(
                        os.path.join(tmp, "site"), os.path.join(tmp, "work"), ["pay"]
                    ),
                    ["erp_sdk"],
                )
            with open(
                os.path.join(tmp, "site/.rokct/lock.json"), encoding="utf-8"
            ) as f:
                self.assertEqual([s["name"] for s in json.load(f)["sdks"]], ["erp_sdk"])
            cache = os.path.join(tmp, "site/.rokct/cache/erp")
            self.assertEqual(
                sorted(os.listdir(cache)), ["install.py", "manifest.json", "templates"]
            )
            self.assertEqual(os.listdir(os.path.join(cache, "templates")), ["sticks"])


if __name__ == "__main__":
    unittest.main()
