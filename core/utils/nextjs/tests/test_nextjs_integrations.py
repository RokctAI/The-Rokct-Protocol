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

"""An SDK's lines land at their own marker in a file.

Two entries with the same marker keep their order. Two entries with
different markers in one file (an import at the top, its use further down)
used to end up together at the first marker: the page then broke on opening.

Run:  python3 core/utils/nextjs/tests/test_nextjs_integrations.py
"""

import contextlib
import importlib.util
import io
import os
import tempfile
import unittest

BASE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), os.pardir, "sdk_installer_base.py"
)
PAGE = 'import { A } from "./a";\n\nexport const Menu = () => (\n  <Content>\n    <A />\n  </Content>\n);\n'
IMPORT = {
    "target": "menu.tsx",
    "placeholder": 'import { A } from "./a";',
    "replacement": 'import { B } from "./b";',
}
USE = {"target": "menu.tsx", "placeholder": "<Content>", "replacement": "    <B />"}


class Integrations(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("installer_under_test", BASE)
        self.base = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.base)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base.PROJECT_ROOT = folder.name
        self.page = os.path.join(folder.name, "menu.tsx")
        with open(self.page, "w", encoding="utf-8") as f:
            f.write(PAGE)

    def wire(self, **packages):
        self.base.load_state = lambda: {
            "packages": {n: {"integrations": e} for n, e in packages.items()}
        }
        self.base.resolve_home_sdk = lambda: None
        with contextlib.redirect_stdout(io.StringIO()):
            self.base.update_integrations()
        with open(self.page, encoding="utf-8") as f:
            return f.read()

    def test_each_line_lands_at_its_own_marker(self):
        lines = self.wire(b=[IMPORT, USE]).split("\n")
        self.assertEqual(lines[:2], [IMPORT["placeholder"], IMPORT["replacement"]])
        self.assertEqual(lines[lines.index("  <Content>") + 1], USE["replacement"])

    def test_the_same_marker_keeps_the_order_they_were_given_in(self):
        second = {**USE, "replacement": "    <C />"}
        page = self.wire(b=[IMPORT, USE], c=[second])
        self.assertIn("  <Content>\n    <B />\n    <C />\n    <A />", page)

    def test_a_second_run_changes_nothing(self):
        once = self.wire(b=[IMPORT, USE])
        self.assertEqual(self.wire(b=[IMPORT, USE]), once)


if __name__ == "__main__":
    unittest.main()
