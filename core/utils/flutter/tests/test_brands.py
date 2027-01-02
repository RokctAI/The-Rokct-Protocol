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

"""One app, many businesses: a build for one of them carries its own name, icon and colours (`brands`, ROKCT_BRAND).

Run:  python -m pytest core/utils/flutter/tests -q
"""

import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ICON = "android/app/src/main/res/mipmap-mdpi/ic_launcher.png"


class Brands(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        old = os.getcwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, old)
        for d in (
            ".rokct/config",
            ".rokct/cache/marketplace/templates/brands/southriver",
            os.path.dirname(ICON),
        ):
            os.makedirs(os.path.join(self.root, d))
        self.write(".rokct/config/app_type", b"customer")
        self.write(
            "composer.json",
            json.dumps(
                {"sdks": [{"name": "marketplace_sdk", "home_sdk": True}]}
            ).encode(),
        )
        self.write("pubspec.yaml", b"name: customer\n")
        self.write(ICON, b"juvo")
        self.write(
            ".rokct/cache/marketplace/templates/brands/southriver/icon.png",
            b"south river",
        )
        self.manifest = {
            "name": "marketplace_sdk",
            "version": "1.0.0",
            "app_name": "Juvo",
            "app_type": {"customer": {"constants": {"overrides": {"appMotto": "'x'"}}}},
            "brands": {
                "southriver": {
                    "app_name": "South River",
                    "constants": {"overrides": {"appTitle": "'South River'"}},
                    "brand_hook": {"body": "red();", "imports": ["import 'red.dart';"]},
                    "installs": [
                        {"from": "templates/brands/southriver/icon.png", "to": ICON}
                    ],
                }
            },
        }
        self.write(
            ".rokct/cache/marketplace/manifest.json", json.dumps(self.manifest).encode()
        )
        path = os.path.join(self.root, ".rokct", "sdk_installer_base.py")
        shutil.copy2(os.path.join(_DIR, "sdk_installer_base.py"), path)
        spec = importlib.util.spec_from_file_location(
            "sdk_installer_base_brands_%d" % id(self), path
        )
        self.installer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.installer)

    def write(self, rel, data):
        with open(os.path.join(self.root, rel), "wb") as f:
            f.write(data)

    def icon(self):
        with open(os.path.join(self.root, ICON), "rb") as f:
            return f.read()

    def compose(self, brand=None):
        with mock.patch.dict(os.environ, {"ROKCT_BRAND": brand or ""}):
            return self.installer.merged_flavor_block(self.manifest)

    def test_the_app_as_it_stands_has_nothing_of_a_business(self):
        for brand in (None, "", "wrapzo"):
            block = self.compose(brand)
            self.assertEqual(block, {"constants": {"overrides": {"appMotto": "'x'"}}})

    def test_a_build_for_a_business_has_its_name_colours_and_icon(self):
        for brand in ("southriver", "South-River"):
            block = self.compose(brand)
            self.assertEqual(block["app_name"], "South River")
            self.assertEqual(
                block["constants"]["overrides"],
                {"appMotto": "'x'", "appTitle": "'South River'"},
            )
            self.assertEqual(block["brand_hook"]["body"], "red();")
            self.assertTrue(block["installs"][0]["replaces"])

    def test_the_icon_replaces_the_shells_own_in_that_build_alone(self):
        run = lambda: self.installer.install_sdk_files_and_routes("marketplace_sdk")
        with mock.patch.dict(os.environ, {"ROKCT_BRAND": ""}):
            run()
        self.assertEqual(self.icon(), b"juvo")
        with mock.patch.dict(os.environ, {"ROKCT_BRAND": "southriver"}):
            run()
        self.assertEqual(self.icon(), b"south river")


if __name__ == "__main__":
    unittest.main()
