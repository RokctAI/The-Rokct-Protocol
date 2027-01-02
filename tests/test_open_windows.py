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
import io
import os
import struct
import sys
import tempfile
import textwrap
import unittest
from contextlib import redirect_stdout
from unittest import mock

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = [os.path.join(ROOT, "tools", "app_tests")]
import open_windows as ow  # noqa: E402


def page(rows, wide=100, high=200):
    """A white window with that many black rows in its middle."""
    return struct.pack("<II", wide, high) + b"".join(
        (b"\0" if 80 <= y < 80 + rows else b"\xff") * 4 * wide for y in range(high)
    )


class FakeApp:
    """An app that does what each test says, by a clock of its own."""

    def __init__(
        self,
        opens=2,
        closes=None,
        why="it closed itself",
        quiet=(0, 0),
        hides=None,
        rows=20,
    ):
        self.t, self.opens, self.closes, self.why, self.quiet, self.hides, self.rows = (
            0,
            opens,
            closes,
            why,
            quiet,
            hides,
            rows,
        )

    def now(self):
        return self.t

    def wait(self):
        self.t += 1

    def closed(self):
        return self.why if self.closes is not None and self.t >= self.closes else ""

    def window(self):
        return (
            self.opens is not None
            and self.t >= self.opens
            and not (self.hides is not None and self.t >= self.hides)
        )

    def answers(self):
        return not self.quiet[0] <= self.t < self.quiet[1]

    def picture(self):
        return page(self.rows)


def judged(app):
    with redirect_stdout(io.StringIO()):
        return ow.look(app)


class TheRules(unittest.TestCase):
    def test_an_app_that_opens_and_stays(self):
        app = FakeApp()
        self.assertEqual(judged(app), [])
        self.assertGreaterEqual(app.t, ow.WATCH, "it is watched the whole time")

    def test_it_closes_itself(self):
        self.assertEqual(judged(FakeApp(closes=0)), ["start: it closed itself"])
        self.assertEqual(
            judged(FakeApp(closes=40)), ["start: it closed itself"], "late, too"
        )
        self.assertEqual(
            judged(FakeApp(closes=9, why="it closed itself and started again")),
            ["start: it closed itself and started again"],
        )

    def test_no_window_or_one_that_goes_away(self):
        self.assertEqual(judged(FakeApp(opens=None)), ["start: it shows no window"])
        self.assertEqual(
            judged(FakeApp(opens=ow.WINDOW + 5)), ["start: it shows no window"]
        )
        self.assertEqual(judged(FakeApp(hides=30)), ["start: its window went away"])

    def test_it_hangs(self):
        self.assertEqual(judged(FakeApp(quiet=(10, 60))), ["start: it hangs"])
        self.assertEqual(
            judged(FakeApp(quiet=(3, 6))), [], "a busy moment at the start is no fault"
        )

    def test_an_empty_window(self):
        self.assertEqual(judged(FakeApp(rows=0)), ["first page: it is empty"])


class TheInstaller(unittest.TestCase):
    SETUP = "sticks-windows-setup-v1.2.53.exe"

    def go(
        self,
        code=0,
        here="",
        opens=lambda app, out: [],
        put=("sticks.exe", "unins000.exe"),
        off=lambda folder: "",
    ):
        self.ran, self.folders = [], []

        def install(cmd, limit):
            self.ran.append(cmd)
            folder = next(c[5:] for c in cmd if c.startswith("/DIR="))
            os.makedirs(folder)
            for name in put:
                open(os.path.join(folder, name), "w").close()
            return code

        def gone(folder):
            self.folders.append(folder)
            return off(folder)

        return ow.as_installed(
            self.SETUP,
            "",
            install=install,
            here=lambda name: here,
            opens=opens,
            off=gone,
        )

    def test_it_installs_for_this_person_only_and_takes_everything_off(self):
        opened = []
        self.assertEqual(self.go(opens=lambda app, out: opened.append(app) or []), [])
        for switch in ("/VERYSILENT", "/CURRENTUSER", "/NORESTART", "/NOICONS"):
            self.assertIn(switch, self.ran[0])
        self.assertEqual(os.path.basename(opened[0]), "sticks.exe")
        self.assertFalse(
            os.path.exists(os.path.dirname(self.folders[0])), "nothing of ours is left"
        )

    def test_it_takes_everything_off_when_it_stops_halfway(self):
        def breaks(app, out):
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            self.go(opens=breaks)
        self.assertEqual(len(self.folders), 1)
        self.assertFalse(os.path.exists(os.path.dirname(self.folders[0])))

    def test_a_computer_that_has_the_app_is_left_alone(self):
        with self.assertRaisesRegex(ow.ComputerInTheWay, "already"):
            self.go(here="sticks is installed on this computer already")
        self.assertEqual((self.ran, self.folders), ([], []))

    def test_what_can_be_wrong_with_it(self):
        self.assertEqual(self.go(code=2), ["install: it doesn't install (code 2)"])
        self.assertEqual(self.go(code=None), ["install: it takes too long"])
        self.assertEqual(
            self.go(put=("unins000.exe",)),
            ["install: there is no app in what it installed"],
        )
        self.assertEqual(
            self.go(
                opens=lambda app, out: ["start: it hangs"],
                off=lambda f: "uninstall: it doesn't take itself off",
            ),
            ["start: it hangs", "uninstall: it doesn't take itself off"],
        )

    def test_names(self):
        self.assertEqual(
            ow.name_of(r"C:\Users\me\sticks-windows-setup-v1.2.53.exe"), "sticks"
        )
        self.assertEqual(
            ow.name_of("/tmp/paas_manager-windows-setup-v2.0.0-beta.1.exe"),
            "paas_manager",
        )
        with self.assertRaises(ow.ComputerInTheWay):
            ow.name_of("setup.exe")

    def test_windows_refusing_a_file_is_no_fault_of_the_app(self):
        refused = OSError()
        refused.winerror = 1260
        with (
            mock.patch.object(ow.subprocess, "run", side_effect=refused),
            self.assertRaises(ow.ComputerInTheWay),
        ):
            ow.run(["x"], 1)
        with mock.patch.object(
            ow.subprocess, "run", side_effect=ow.subprocess.TimeoutExpired("x", 1)
        ):
            self.assertIsNone(ow.run(["x"], 1))


class TheAnswer(unittest.TestCase):
    def answer(self, *args, **patches):
        said = io.StringIO()
        with (
            mock.patch.multiple(ow, as_installed=patches.get("as_installed")),
            redirect_stdout(said),
        ):
            return ow.main(list(args)), said.getvalue()

    def test_exit_codes(self):
        with mock.patch.object(ow.sys, "platform", "win32"):
            self.assertEqual(
                self.answer("s.exe", as_installed=lambda s, o: []), (0, "It opened.\n")
            )
            self.assertEqual(
                self.answer("s.exe", as_installed=lambda s, o: ["start: it hangs"]),
                (1, "WRONG start: it hangs\n"),
            )

            def stops(setup, out):
                raise ow.ComputerInTheWay("sticks runs on this computer already")

            self.assertEqual(
                self.answer("s.exe", as_installed=stops),
                (3, "Not tried: sticks runs on this computer already\n"),
            )

    @unittest.skipIf(sys.platform == "win32", "not on Windows")
    def test_elsewhere_it_says_so(self):
        self.assertEqual(self.answer("s.exe"), (3, "Not tried: this isn't Windows\n"))


@unittest.skipUnless(sys.platform == "win32", "needs Windows")
class ForReal(unittest.TestCase):
    """Small windows made with Python's own tkinter, seen by the real thing."""

    def seen(self, code, **limits):
        with tempfile.TemporaryDirectory() as folder:
            file = os.path.join(folder, "app.py")
            with open(file, "w", encoding="utf-8") as f:
                f.write(textwrap.dedent(code))
            app = ow.Started([sys.executable, file], folder)
            app.others = lambda: []  # this test is a Python too
            try:
                with redirect_stdout(io.StringIO()):
                    return ow.look(
                        app, **{"watch": 8, "window": 6, "hangs": 3, **limits}
                    )
            finally:
                app.end()
                self.assertIsNotNone(app.process.poll(), "it is closed afterwards")

    WINDOW = "import time, tkinter as tk\nw = tk.Tk(); w.geometry('400x300'); w.configure(bg='white')\n"

    def test_a_window_with_words(self):
        self.assertEqual(
            self.seen(
                self.WINDOW
                + "tk.Label(w, text='Good morning', font=('Arial', 40)).pack(expand=1)\nw.mainloop()"
            ),
            [],
        )

    def test_an_empty_window(self):
        self.assertEqual(
            self.seen(self.WINDOW + "w.mainloop()"), ["first page: it is empty"]
        )

    def test_one_that_closes(self):
        self.assertEqual(
            self.seen("raise SystemExit(7)"), ["start: it closed itself (code 0x7)"]
        )

    def test_one_without_a_window(self):
        self.assertEqual(
            self.seen("import time; time.sleep(60)"), ["start: it shows no window"]
        )

    def test_one_that_hangs(self):
        self.assertEqual(
            self.seen(self.WINDOW + "w.update()\ntime.sleep(90)", watch=25),
            ["start: it hangs"],
        )


if __name__ == "__main__":
    unittest.main()
