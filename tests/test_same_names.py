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
"""tools/sdk_tests/same_names.py: two SDKs of one app that use one name for two things."""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(os.path.abspath(__file__)), os.pardir, "tools", "sdk_tests"
    ),
)
import same_names  # noqa: E402


class SameNames(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.top = os.path.realpath(tmp.name)
        self.work = os.path.join(self.top, "work")
        sdks = [
            {"name": f"{n}_sdk", "path": f"../core/{n}/dart", "enabled": n != "off"}
            for n in ("base", "comms", "corp", "off")
        ]
        self.write("../profiles/one.json", json.dumps({"sdks": sdks}))
        patch = mock.patch.object(
            same_names, "PROFILES", os.path.join(self.top, "profiles")
        )
        patch.start()
        self.addCleanup(patch.stop)
        for n in ("base", "comms", "corp", "off"):
            self.sdk(n)
        self.addCleanup(same_names.read.cache_clear)
        self.addCleanup(same_names.declared.cache_clear)

    def write(self, name, text=""):
        path = os.path.normpath(os.path.join(self.work, name))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def sdk(self, name, code="", manifest=None, **files):
        self.write(f"core/{name}/dart/manifest.json", json.dumps(manifest or {}))
        self.write(f"core/{name}/dart/lib/{name}_sdk.dart", code)
        for file, text in files.items():
            self.write(f"core/{name}/dart/lib/src/{file}.dart", text)

    def main_dart(self, text):
        self.write("core/base/dart/templates/main.dart", text)

    def look(self):
        same_names.read.cache_clear()
        same_names.declared.cache_clear()
        return [(where, name) for where, name, *_ in same_names.look(self.work)[1]]

    def test_the_fault_of_21_december(self):
        """Both had a PolicyPage, in files of their own, and a manifest put the name in main.dart."""
        self.sdk("comms", "export 'src/reader.dart';", reader="class PolicyPage {}\n")
        self.sdk(
            "corp",
            "export 'src/page.dart';",
            page="class PolicyPage extends StatelessWidget {}\n",
            manifest={
                "embedded_widgets": [{"code": "Widget policy() => const PolicyPage();"}]
            },
        )
        self.assertEqual(self.look(), [("main.dart", "PolicyPage")])

    def test_a_shared_name_that_the_app_never_says_is_fine(self):
        self.sdk("comms", "class Contract {}")
        self.sdk("corp", "class Contract {}")
        self.main_dart(
            "// Contract is only spoken of here, and in 'a Contract', and x.Contract, and f(Contract: 1)\nvoid main() {}"
        )
        self.assertEqual(self.look(), [])

    def test_a_name_inside_a_string_counts_when_it_is_code(self):
        self.sdk("comms", "const place = 1;")
        self.sdk("corp", "String get place => '';")
        self.main_dart("final said = 'at ${place}';")
        self.assertEqual(self.look(), [("main.dart", "place")])

    def test_one_thing_that_two_ways_lead_to_is_no_clash(self):
        self.sdk("comms", "export 'src/a.dart';", a="enum Mode { on }")
        self.sdk("corp", "export 'package:comms_sdk/comms_sdk.dart';")
        self.main_dart("final m = Mode.on;")
        self.assertEqual(self.look(), [])

    def test_show_hide_and_as_keep_them_apart(self):
        self.sdk("comms", "class Card {}")
        self.sdk(
            "corp", "export 'src/c.dart' hide Card;", c="class Card {}\nclass Other {}"
        )
        self.main_dart("final c = Card(); final o = Other();")
        self.assertEqual(self.look(), [])
        for how, clash in (("as corp", 0), ("show Other", 0), ("", 1)):
            self.write(
                "core/base/dart/templates/page.dart",
                f"import 'package:comms_sdk/comms_sdk.dart';\nimport 'package:corp_sdk/src/c.dart' {how};\nfinal c = Card();",
            )
            self.assertEqual(len(self.look()), clash, how)

    def test_a_file_that_makes_the_name_itself_is_fine(self):
        self.sdk("comms", "class Card {}")
        self.sdk("corp", "class Card {}")
        self.write(
            "core/base/dart/templates/page.dart",
            "import 'package:comms_sdk/comms_sdk.dart';\n"
            "import 'package:corp_sdk/corp_sdk.dart';\nclass Card {}\nfinal c = Card();",
        )
        self.assertEqual(self.look(), [])

    def test_an_sdk_that_is_off_does_not_count(self):
        self.sdk("comms", "class Card {}")
        self.sdk("off", "class Card {}")
        self.main_dart("final c = Card();")
        self.assertEqual(self.look(), [])

    def test_what_a_file_makes(self):
        self.write(
            "x.dart",
            "@immutable\nabstract class A<T> {}\nsealed class B {}\nmixin C on A {}\nextension D on int {}\n"
            "typedef E = void Function();\nfinal f = 1;\nconst Map<String, int> g = {};\nfinal h = Provider<int>((ref) => 1);\n"
            "Future<void> i(int x) async {\n  var hidden = 1;\n  return j();\n}\nbool get k => true;\nclass _L {}\n"
            "// class M {}\nfinal n = '''\nclass O {}\n''';\nenum P { q }\nlate int r;\n",
        )
        same_names.declared.cache_clear()
        self.assertEqual(
            "".join(sorted(same_names.declared(os.path.join(self.work, "x.dart")))),
            "ABCDEPfghiknr",
        )

    def test_the_answer_names_both_and_the_apps(self):
        self.sdk("comms", "class Card {}")
        self.sdk("corp", "class Card {}")
        self.main_dart("final c = Card();")
        out = io.StringIO()
        with (
            mock.patch.object(sys, "argv", ["same_names.py", self.work]),
            contextlib.redirect_stdout(out),
        ):
            self.assertEqual(same_names.main(), 1)
        self.assertEqual(
            out.getvalue(),
            "main.dart: 'Card' comes from both package:comms_sdk/comms_sdk.dart and "
            "package:corp_sdk/corp_sdk.dart (apps: one)\n1 apps, 1 names that clash\n",
        )


if __name__ == "__main__":
    unittest.main()
