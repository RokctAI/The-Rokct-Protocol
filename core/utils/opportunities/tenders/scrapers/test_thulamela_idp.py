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


# Rows copied from Thulamela "IDP Review 2026 27 2028 29.pdf" capital budget
# (pdfplumber extract_tables), trimmed. The real file parses to R278,255,000
# for 2026/27, equal to its own TOTAL CAPITAL BUDGET line.

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import thulamela_idp as t  # noqa: E402

YEARS = ["2026/27", "2027/28", "2028/29"]
ROWS = [
    ["SegmentDesc", "", "FINAL BUDGET\n2027/2028", "FINAL BUDGET\n2028/2029"],
    [None, "FINAL BUDGET", None, None],
    ["CORPORATE SERVICES", "", "", ""],
    [None, "", None, None],
    ["CS MOTOR VEHICLE", "", "-", ""],
    [None, "3,000,000", None, None],
    ["", "", "540,000", "140,000"],
    [None, "780,000", None, None],
    ["COMMUNITY SERVICES", "", "", ""],
    [None, "", None, None],
    ["CONSTRUCTION OF GUNDANI LANDFILL CELL", "", "4,000,000", "-"],
    [None, "5,461,000", None, None],
    [None, "", None, None],
    ["DEVELOPMENT OF NEW LANDFILL SITE", "", "", ""],
    [None, "-", None, None],
    ["Acquisitions (PLANT;MACHINERY AND EQUIPMENT) NEW", "", "800,000.00", "900,000.00"],
    [None, "1,500,000.00", None, None],
    ["TOTAL CAPITAL BUDGET", "", "311,150,426", "300,840,366"],
    [None, "278,255,000", None, None],
    ["GRANTS", "", "126,940,000", "110,940,366"],
    [None, "131,305,000", None, None],
]


class CapitalRows(unittest.TestCase):
    def setUp(self):
        self.projects = {p["name"]: p for p in t.parse_capital_rows(ROWS, YEARS)}

    def test_first_year_comes_from_the_offset_row(self):
        p = self.projects["CONSTRUCTION OF GUNDANI LANDFILL CELL"]
        self.assertEqual(p["amounts"], {"2026/27": 5461000, "2027/28": 4000000})
        self.assertEqual(p["department"], "Community Services")

    def test_department_heading_and_subtotal(self):
        self.assertEqual(self.projects["CS MOTOR VEHICLE"]["department"], "Corporate Services")
        self.assertNotIn("", self.projects)

    def test_zero_projects_and_funding_split_dropped(self):
        self.assertNotIn("DEVELOPMENT OF NEW LANDFILL SITE", self.projects)
        self.assertNotIn("GRANTS", self.projects)
        self.assertNotIn("TOTAL CAPITAL BUDGET", self.projects)

    def test_decimals(self):
        p = self.projects["Acquisitions (PLANT;MACHINERY AND EQUIPMENT) NEW"]
        self.assertEqual(p["amounts"]["2026/27"], 1500000)


class Matching(unittest.TestCase):
    def test_tender_title_matches_project(self):
        projects = t.parse_capital_rows(ROWS, YEARS)
        p, score = t.match_project("CONSTRUCTION OF GUNDANI LANDFILL CELL PHASE 2", projects)
        self.assertEqual(p["name"], "CONSTRUCTION OF GUNDANI LANDFILL CELL")
        none, _ = t.match_project("SUPPLY AND DELIVERY OF COLD MIX ASPHALT", projects)
        self.assertIsNone(none)


class LatestIdp(unittest.TestCase):
    def test_newest_review_not_draft_or_plan(self):
        html = (
            "<a href='../Documents/IDP REVIEW 2025 26 2027 28.pdf'>a</a>"
            "<a href='../Documents/IDP Process Plan 2026 27.pdf'>b</a>"
            "<a href='../Documents/DRAFT IDP REVIEW 2027 28.pdf'>c</a>"
            "<a href='../Documents/IDP Review 2026 27 2028 29.pdf'>d</a>"
        )
        title, url = t.find_latest_idp(html)
        self.assertEqual(title, "IDP Review 2026 27 2028 29")
        self.assertTrue(url.endswith("/Documents/IDP%20Review%202026%2027%202028%2029.pdf"))


if __name__ == "__main__":
    unittest.main()
