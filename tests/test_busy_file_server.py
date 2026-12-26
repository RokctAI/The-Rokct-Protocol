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
"""GitHub's file server can be busy for a minute: what a build fetches from it is tried for longer than that."""

import contextlib
import http.client
import importlib.util
import io
import os
import unittest
import urllib.error
from unittest import mock

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir)


def load(path):
    spec = importlib.util.spec_from_file_location("fetches", os.path.join(ROOT, path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Clock:
    """A server that says `code` until `busy` seconds have been slept."""

    def __init__(self, busy, code=503):
        self.now, self.busy, self.code, self.asked = 0, busy, code, 0

    def sleep(self, seconds):
        self.now += seconds

    def open(self, req, timeout=None):
        self.asked += 1
        if self.now < self.busy:
            raise urllib.error.HTTPError(
                req.full_url,
                self.code,
                "Backend.max_conn reached",
                http.client.HTTPMessage(),
                None,
            )
        answer = io.BytesIO(b"here it is")
        answer.status = 200
        return answer


class BusyFileServer(unittest.TestCase):
    def play(self, path, clock, call):
        module = load(path)
        with (
            mock.patch.object(module.time, "sleep", clock.sleep),
            mock.patch.object(module.urllib.request, "urlopen", clock.open),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            return call(module)

    def test_setting_up_waits_out_a_busy_minute(self):
        for profile in ("web", "local"):
            with self.subTest(profile):
                got = self.play(
                    f"profiles/{profile}/initiate.py",
                    Clock(60),
                    lambda m: m.fetch_url("https://files.test/a"),
                )
                self.assertEqual(got, b"here it is")

    def test_a_file_that_is_not_there_fails_at_once(self):
        for profile in ("web", "local"):
            clock = Clock(60, 404)
            with self.subTest(profile), self.assertRaises(urllib.error.HTTPError):
                self.play(
                    f"profiles/{profile}/initiate.py",
                    clock,
                    lambda m: m.fetch_url("https://files.test/a"),
                )
            self.assertEqual(clock.asked, 1)

    def test_the_composer_waits_out_a_busy_minute(self):
        def fetch(module):
            module.EXPECTED_SHA256 = {
                "a.py": module.hashlib.sha256(b"here it is").hexdigest()
            }
            return module.fetch_script("a.py")

        got = self.play("core/skills/.rok/flutter/scripts/compose.py", Clock(60), fetch)
        self.assertEqual(got, "here it is")

    def test_it_gives_up_within_two_minutes(self):
        clock = Clock(10**6)
        with self.assertRaises(urllib.error.HTTPError):
            self.play(
                "profiles/web/initiate.py",
                clock,
                lambda m: m.fetch_url("https://files.test/a"),
            )
        self.assertLessEqual(clock.now, 120)


if __name__ == "__main__":
    unittest.main()
