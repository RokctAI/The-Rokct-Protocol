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
"""tools/sdk_tests/server.py: finds every folder of server and website tests, counts truly, prints no private word.

Run:  python tests/test_server_tests.py
"""

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import textwrap
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools", "sdk_tests"))
import ask  # noqa: E402
import server  # noqa: E402

GOOD = """
    import unittest

    class T(unittest.TestCase):
        def test_ok(self):
            pass

        @unittest.skip("private reason")
        def test_later(self):
            pass
"""
BAD = """
    import unittest

    class T(unittest.TestCase):
        def test_private_name(self):
            print("private print")
            self.assertEqual("private value", 1)

        def test_parts(self):
            for i in range(3):
                with self.subTest(i=i):
                    self.assertNotEqual(i, 1)
"""


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.work = self.tmp.name
        for name in ("SEAL_CERT", "RUNNER_TEMP"):
            old = os.environ.pop(name, None)
            self.addCleanup(
                lambda n=name, o=old: (
                    os.environ.pop(n, None) if o is None else os.environ.update({n: o})
                )
            )

    def write(self, path, text=""):
        path = os.path.join(self.work, path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(textwrap.dedent(text))

    def run_repo(self, repo, word=""):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = server.test(repo, self.work, word)
        return code, out.getvalue()

    def test_it_finds_the_folders_in_use_and_leaves_the_old_ones(self):
        for path in (
            "pay/wallet/pulsar/cmds_tests/test_a.py",
            "pay/wallet/nextjs/tests/test_b.py",
            "pay/wallet/frappe/tests/test_old.py",
            "pay/wallet/pulsar/cmds_tests/helper.py",
            "pay/scripts/test_c.py",
        ):
            self.write(path)
        self.write("core/pulsar/tests/plans/test_d.py")
        found = [
            (name, os.path.relpath(top, self.work), modules)
            for repo in ("pay", "core")
            for name, top, modules in server.sets(self.work, repo)
        ]
        self.assertEqual(
            sorted(found),
            [
                ("core/pulsar/tests/plans", "core/pulsar", ["tests.plans.test_d"]),
                ("pay/wallet/nextjs/tests", "pay/wallet/nextjs/tests", ["test_b"]),
                (
                    "pay/wallet/pulsar/cmds_tests",
                    "pay/wallet/pulsar",
                    ["cmds_tests.test_a"],
                ),
            ],
        )

    def test_passed_and_skipped_are_counted(self):
        self.write("pay/wallet/pulsar/cmds_tests/__init__.py")
        self.write("pay/wallet/pulsar/cmds_tests/test_a.py", GOOD)
        code, said = self.run_repo("pay")
        self.assertEqual(code, 0)
        self.assertIn("RESULT pay: 1 passed, 0 failed, 1 skipped", said)

    def test_failures_are_counted_and_only_the_asker_reads_them(self):
        self.write("pay/wallet/pulsar/cmds_tests/__init__.py")
        self.write("pay/wallet/pulsar/cmds_tests/test_a.py", BAD)
        ask.KEYS, os.environ["RUNNER_TEMP"] = self.work, self.work
        os.environ["SEAL_CERT"] = ask.new_key("s")
        code, said = self.run_repo("pay")
        self.assertEqual(code, 1)
        self.assertIn("RESULT pay: 0 passed, 2 failed, 0 skipped", said)
        self.assertNotIn("private", said)
        self.assertIn("private value", ask.open_sealed(said, "s"))

    def test_a_file_that_breaks_or_holds_no_test_is_a_failure(self):
        for name, text in (("test_a", "import nothing_like_this"), ("test_b", "x = 1")):
            with self.subTest(name):
                self.write("pay/%s/pulsar/cmds_tests/__init__.py" % name)
                self.write("pay/%s/pulsar/cmds_tests/%s.py" % (name, name), text)
                code, said = self.run_repo("pay", name)
                self.assertEqual(code, 1)
                self.assertIn("RESULT pay: 0 passed, 1 failed", said)

    def test_a_process_that_dies_is_a_failure(self):
        self.write("pay/wallet/pulsar/cmds_tests/__init__.py")
        self.write("pay/wallet/pulsar/cmds_tests/test_a.py", "import os\nos._exit(0)\n")
        code, said = self.run_repo("pay")
        self.assertEqual(code, 1)
        self.assertIn("1 failed", said)

    def test_a_word_picks_files_and_a_wrong_word_is_not_a_pass(self):
        self.write("pay/wallet/pulsar/cmds_tests/__init__.py")
        self.write("pay/wallet/pulsar/cmds_tests/test_a.py", GOOD)
        self.write("pay/wallet/pulsar/cmds_tests/test_b.py", BAD)
        self.assertEqual(self.run_repo("pay", "test_a")[0], 0)
        self.assertEqual(self.run_repo("pay", "wallet")[0], 1)
        self.assertEqual(self.run_repo("pay", "no-such-word")[0], 1)

    def calls(self, tool):
        folder = os.path.join(self.tmp.name, "agent", ".rokct", "tools")
        os.makedirs(folder)
        if tool:
            with open(
                os.path.join(folder, "missing_calls.py"), "w", encoding="utf-8"
            ) as f:
                f.write(textwrap.dedent(tool))
            with open(
                os.path.join(folder, "missing_calls_known.txt"), "w", encoding="utf-8"
            ):
                pass
        out = io.StringIO()
        with (
            contextlib.redirect_stdout(out),
            mock.patch.object(server, "web_pages", lambda work: 0),
            mock.patch.object(server, "names", lambda work: 0),
            mock.patch.object(server, "fits", lambda work: 0),
        ):
            return server.calls(self.tmp.name), out.getvalue()

    def test_a_call_without_an_answer_fails_and_its_name_stays_private(self):
        code, said = self.calls("""
            import sys
            print("9 calls named, 1 not on the server, 1 of them new")
            print("  api.private.name  private/file.dart")
            sys.exit(1 if "--check" in sys.argv else 5)
        """)
        self.assertEqual(code, 1)
        self.assertIn(
            "RESULT calls: failed, 9 calls named, 1 not on the server, 1 of them new",
            said,
        )
        self.assertNotIn("private", said)

    def test_a_web_page_missing_from_usesticks_fails_and_its_name_stays_private(self):
        self.write(
            "pay/secret/nextjs/manifest.json",
            '{"name": "secret_sdk", "version": "1.0.0"}',
        )
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(server.web_pages(self.work), 1)
        self.assertIn("RESULT usesticks.com's pages: failed", out.getvalue())
        self.assertNotIn("secret", out.getvalue())

    def test_a_name_that_two_sdks_use_fails_and_stays_private(self):
        for repo, sdk in (
            ("core", "base"),
            ("core", "comms"),
            ("corporate", "corporate"),
        ):
            self.write(f"{repo}/{sdk}/dart/manifest.json", "{}")
            self.write(
                f"{repo}/{sdk}/dart/lib/{sdk}_sdk.dart",
                "" if sdk == "base" else "class SecretPage {}",
            )
        self.write("core/base/dart/templates/main.dart", "final page = SecretPage();")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(server.names(self.work), 1)
        self.assertRegex(
            out.getvalue(), r"RESULT names: failed, \d+ apps, 1 names that clash"
        )
        self.assertNotIn("Secret", out.getvalue())

    def test_an_app_that_does_not_fit_fails_and_the_reason_stays_private(self):
        out, broken = (
            io.StringIO(),
            os.path.join(self.work + "_apps", "radio", ".rokct", "config", "app_type"),
        )
        with contextlib.redirect_stdout(out):
            self.assertEqual(server.fits(self.work), 1)
            self.assertIn("not fetched", out.getvalue())
            os.makedirs(os.path.dirname(broken))
            self.addCleanup(shutil.rmtree, self.work + "_apps")
            with open(broken, "w", encoding="utf-8") as f:
                f.write("secret-kind-of-app")
            self.assertEqual(server.fits(self.work), 1)
        self.assertRegex(
            out.getvalue(),
            r"RESULT apps: failed, 1 apps, 1 can't be put together: radio\n",
        )
        self.assertNotIn("secret", out.getvalue())

    def test_the_app_repos_stand_beside_the_sdks_and_not_among_them(self):
        seen = []

        def fetch(work):
            seen.append((work, list(server.run.REPOS), json.loads(os.environ["REFS"])))
            os.makedirs(work)

        self.write("core/base/dart/manifest.json", "{}")
        self.addCleanup(shutil.rmtree, self.work + "_apps", True)
        refs = json.dumps({"core": "a", "polaris": "b"})
        with (
            mock.patch.object(server.run, "fetch", fetch),
            mock.patch.object(server.run, "REPOS", []),
            mock.patch.dict(os.environ, {"REFS": refs}),
        ):
            server.fetch_apps(self.work)
        self.assertEqual(
            seen, [(self.work + "_apps", list(server.run.APPS), {"polaris": "b"})]
        )
        self.assertTrue(
            os.path.isfile(
                os.path.join(
                    self.work + "_apps", "core", "base", "dart", "manifest.json"
                )
            )
        )
        self.assertFalse(os.path.exists(os.path.join(self.work, "polaris")))

    def test_names_without_any_code_is_not_a_pass(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(server.names(self.work), 1)

    def test_calls_that_all_have_an_answer_pass(self):
        code, said = self.calls(
            """print("9 calls named, 0 not on the server, 0 of them new")"""
        )
        self.assertEqual(code, 0)
        self.assertIn("RESULT calls: passed", said)

    def test_a_tool_that_breaks_is_not_a_pass(self):
        code, said = self.calls("raise SystemExit('a private word')")
        self.assertEqual(code, 1)
        self.assertNotIn("private", said)

    def test_an_agent_branch_from_before_the_check_says_so(self):
        self.assertIn("not looked at", self.calls("")[1])

    def test_tests_see_neither_the_key_nor_the_token(self):
        self.write("pay/wallet/pulsar/cmds_tests/__init__.py")
        self.write(
            "pay/wallet/pulsar/cmds_tests/test_a.py",
            """
            import os
            import unittest

            class T(unittest.TestCase):
                def test_env(self):
                    self.assertNotIn("SEAL_CERT", os.environ)
                    self.assertNotIn("GH_TOKEN", os.environ)
        """,
        )
        os.environ["SEAL_CERT"] = "x"
        self.addCleanup(os.environ.pop, "SEAL_CERT", None)
        self.assertEqual(self.run_repo("pay")[0], 0)


if __name__ == "__main__":
    unittest.main()
