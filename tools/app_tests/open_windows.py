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
"""Opens a built Windows app on a Windows computer the way a person does, and says whether it opened.

  open_windows.py sticks-windows-setup-v1.2.3.exe    the installer people download: installed for this person only, into a
                                                     folder of its own, opened, looked at and taken off again
  open_windows.py --app FOLDER\\sticks.exe            a build that isn't packed yet: only opened and looked at

Nothing but Python. It stays off a computer that already has the app. It never signs in and types nothing. What the app
writes for itself while it is open (its own settings) stays where Windows keeps such things, so a throwaway computer is best.
Prints a line for each thing that is wrong, in words of our own: the app's log can quote code, so it goes to OUT (or
nowhere) and is never printed. It can't read the words in the window, so it can't tell an app that is stuck on its opening
picture.
Exit code 0: it opened. 1: it didn't. 3: the computer was in the way, which says nothing about the app.
"""

import argparse
import contextlib
import glob
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time

from open_app import BLANK, ink, png

WATCH = 45  # seconds an app is watched after it starts
WINDOW = 20  # seconds it gets to show a window
HANGS = (
    5  # seconds in a row without an answer before we say so: a busy start may miss one
)
INSTALL = 300  # seconds
SILENT = [
    "/VERYSILENT",
    "/SUPPRESSMSGBOXES",
    "/NORESTART",
    "/SP-",
    "/CURRENTUSER",
]  # Inno Setup, which our release uses
UNINSTALL = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
# Windows' own words for "this file may not run here": no right, a virus found, stopped by the person, by a rule
REFUSED = (5, 225, 1223, 1260)


class ComputerInTheWay(Exception):
    pass


def name_of(setup):
    """The app's own name, from the installer's: sticks-windows-setup-v1.2.3.exe is sticks."""
    found = re.fullmatch(
        r"([\w.]+?)-windows-setup-v[\w.+-]+\.exe", re.split(r"[\\/]", setup)[-1], re.I
    )
    if not found:
        raise ComputerInTheWay(
            "the file isn't named like one of our installers, so nobody can tell whether it is here already"
        )
    return found.group(1)


def app_in(folder):
    """The app itself among what the installer put down, or ''."""
    found = [
        f
        for f in sorted(glob.glob(os.path.join(folder, "*.exe")))
        if not re.match(r"unins\d+", os.path.basename(f), re.I)
    ]
    return found[0] if len(found) == 1 else ""


def run(cmd, limit):
    """A program's exit code, or None when it took too long. ComputerInTheWay when Windows won't let it run."""
    try:
        return subprocess.run(
            cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=limit
        ).returncode
    except subprocess.TimeoutExpired:
        return None
    except OSError as e:
        if getattr(e, "winerror", None) in REFUSED:
            raise ComputerInTheWay("Windows doesn't let this file run here") from e
        raise


# ---- judging: no Windows needed ------------------------------------------------------------------------------------


def look(app, watch=WATCH, window=WINDOW, hangs=HANGS):
    """What is wrong with a started app, as a list of lines. app is a Started, or a made-up one."""
    began, seen, quiet = app.now(), False, None
    while True:
        why = app.closed()
        if why:
            return [f"start: {why}"]
        at = app.now()
        shows = app.window()
        seen = seen or shows
        if not seen and at - began >= window:
            return ["start: it shows no window"]
        if shows and not app.answers():
            quiet = at if quiet is None else quiet
            if at - quiet >= hangs:
                return ["start: it hangs"]
        else:
            quiet = None
        if at - began >= watch:
            break
        app.wait()
    if not app.window():
        return ["start: its window went away"]
    raw = app.picture()
    why = app.closed()
    if why:
        return [f"start: {why}"]
    much = ink(raw)
    print(f"first page: {much:.1%} of the window is drawn on")
    return ["first page: it is empty"] if much < BLANK else []


# ---- Windows itself ------------------------------------------------------------------------------------------------


class Started:
    """An app this program started, seen through Windows."""

    def __init__(self, cmd, out="", log=None):
        import ctypes
        from ctypes import wintypes

        self.c, self.w, self.user, self.gdi = (
            ctypes,
            wintypes,
            ctypes.windll.user32,
            ctypes.windll.gdi32,
        )
        for call in ("GetDC", "GetDesktopWindow"):
            getattr(self.user, call).restype = ctypes.c_void_p
        for call in ("CreateCompatibleDC", "CreateCompatibleBitmap", "SelectObject"):
            getattr(self.gdi, call).restype = ctypes.c_void_p
        with contextlib.suppress(OSError, AttributeError):
            self.user.SetProcessDPIAware()  # so that the picture is as large as the window
        self.out, self.file = out, cmd[0]
        self.process = subprocess.Popen(
            cmd,
            cwd=os.path.dirname(cmd[0]) or None,
            stdin=subprocess.DEVNULL,
            stdout=log or subprocess.DEVNULL,
            stderr=subprocess.STDOUT,
        )

    now = staticmethod(time.monotonic)

    def wait(self):
        time.sleep(0.5)

    def others(self):
        """Whether another copy of the same file runs now."""
        here = os.path.normcase(os.path.abspath(self.file)).replace("'", "''")
        ask = f"@(Get-Process | Where-Object {{ $_.Path -and $_.Path.ToLower() -eq '{here}' -and $_.Id -ne {self.process.pid} }}).Id"
        done = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ask],
            capture_output=True,
            text=True,
            timeout=60,
        )
        return [int(n) for n in done.stdout.split() if n.isdigit()]

    def closed(self):
        code = self.process.poll()
        if code is None:
            return ""
        time.sleep(1)
        if self.others():
            return "it closed itself and started again"
        return "it closed itself" + (f" (code {code & 0xFFFFFFFF:#x})" if code else "")

    def handle(self):
        """The app's largest window that a person can see, or 0."""
        found = []
        kind = self.c.WINFUNCTYPE(self.w.BOOL, self.w.HWND, self.w.LPARAM)

        def each(window, _):
            pid = self.w.DWORD()
            self.user.GetWindowThreadProcessId(self.w.HWND(window), self.c.byref(pid))
            if pid.value == self.process.pid and self.user.IsWindowVisible(
                self.w.HWND(window)
            ):
                wide, high = self.size(window)
                if wide > 50 and high > 50:
                    found.append((wide * high, window))
            return True

        self.user.EnumWindows(kind(each), 0)
        return max(found)[1] if found else 0

    def size(self, window):
        box = self.w.RECT()
        self.user.GetClientRect(self.w.HWND(window), self.c.byref(box))
        return box.right, box.bottom

    def window(self):
        return bool(self.handle())

    def answers(self):
        return not self.user.IsHungAppWindow(self.w.HWND(self.handle()))

    def picture(self):
        """The inside of the app's own window, never the rest of the screen: how wide, how high, four bytes a dot."""
        window = self.handle()
        wide, high = self.size(window)
        void = self.c.c_void_p
        screen = self.user.GetDC(None)
        paper = self.gdi.CreateCompatibleDC(void(screen))
        sheet = self.gdi.CreateCompatibleBitmap(void(screen), wide, high)
        self.gdi.SelectObject(void(paper), void(sheet))
        # 1: the inside only. 2: also what the graphics card draws, as Flutter does.
        drawn = self.user.PrintWindow(self.w.HWND(window), void(paper), 3)
        head = self.c.create_string_buffer(
            struct.pack("<IiiHHIIiiII", 40, wide, -high, 1, 32, 0, 0, 0, 0, 0, 0), 44
        )
        dots = self.c.create_string_buffer(wide * high * 4)
        lines = self.gdi.GetDIBits(void(paper), void(sheet), 0, high, dots, head, 0)
        self.gdi.DeleteObject(void(sheet))
        self.gdi.DeleteDC(void(paper))
        self.user.ReleaseDC(None, void(screen))
        if not drawn or lines != high:
            raise ComputerInTheWay("Windows gave no picture of the window")
        raw = bytearray(dots.raw)
        raw[0::4], raw[2::4] = raw[2::4], raw[0::4]  # Windows puts blue first
        raw = struct.pack("<II", wide, high) + bytes(raw)
        if self.out:
            with open(os.path.join(self.out, "first-page.png"), "wb") as f:
                f.write(png(raw))
        return raw

    def end(self):
        """Closes this app and a copy it started of itself, nothing else."""
        for pid in [self.process.pid, *self.others()]:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(pid)],
                capture_output=True,
                timeout=60,
            )
        with contextlib.suppress(subprocess.TimeoutExpired):
            self.process.wait(20)


def is_here(name):
    """Why this computer must be left alone, or ''."""
    import winreg

    for whose in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for bits in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            with contextlib.suppress(OSError):
                winreg.CloseKey(
                    winreg.OpenKey(
                        whose, rf"{UNINSTALL}\{name}_is1", 0, winreg.KEY_READ | bits
                    )
                )
                return f"{name} is installed on this computer already"
    said = subprocess.run(
        ["tasklist", "/FI", f"IMAGENAME eq {name}.exe", "/NH"],
        capture_output=True,
        text=True,
        timeout=60,
    ).stdout
    return (
        f"{name} runs on this computer already"
        if f"{name}.exe".lower() in said.lower()
        else ""
    )


def open_and_look(file, out):
    with (
        open(os.path.join(out, "app.log"), "wb")
        if out
        else contextlib.nullcontext() as log
    ):
        app = Started([file], out, log)
        try:
            return look(app)
        finally:
            app.end()


def take_off(folder):
    """Runs the app's own uninstaller and clears the folder. What is still there afterwards, in words, or ''."""
    for file in glob.glob(os.path.join(folder, "unins*.exe")):
        run([file, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], INSTALL)
    # The uninstaller goes on for a moment in a copy of itself.
    end = time.monotonic() + 60
    while glob.glob(os.path.join(folder, "unins*.exe")) and time.monotonic() < end:
        time.sleep(1)
    left = bool(glob.glob(os.path.join(folder, "unins*.exe")))
    shutil.rmtree(folder, ignore_errors=True)
    return "uninstall: it doesn't take itself off" if left else ""


def as_installed(
    setup, out, install=run, here=is_here, opens=open_and_look, off=take_off
):
    """Installs, opens, looks, takes off. The last four are there for the tests."""
    why = here(name_of(setup))
    if why:
        raise ComputerInTheWay(why)
    top = tempfile.mkdtemp(prefix="open-windows-")
    folder, wrong = os.path.join(top, "app"), []
    try:
        code = install(
            [
                setup,
                *SILENT,
                "/NOICONS",
                f"/DIR={folder}",
                *([f"/LOG={os.path.join(out, 'install.log')}"] if out else []),
            ],
            INSTALL,
        )
        if code != 0:
            wrong = [
                "install: it takes too long"
                if code is None
                else f"install: it doesn't install (code {code})"
            ]
        else:
            app = app_in(folder)
            wrong = (
                opens(app, out)
                if app
                else ["install: there is no app in what it installed"]
            )
    finally:
        left = off(folder)
        shutil.rmtree(top, ignore_errors=True)
    return [*wrong, *([left] if left else [])]


def main(args=None):
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("setup", nargs="?", help="the installer")
    ap.add_argument(
        "--app", help="an app that isn't packed yet, in place of the installer"
    )
    ap.add_argument("--out", default="", help="folder for the picture and the logs")
    a = ap.parse_args(args)
    if bool(a.setup) == bool(a.app):
        ap.error("name the installer, or --app and the app")
    try:
        if sys.platform != "win32":
            raise ComputerInTheWay("this isn't Windows")
        out = os.path.abspath(a.out) if a.out else ""
        if out:
            os.makedirs(out, exist_ok=True)
        wrong = (
            as_installed(os.path.abspath(a.setup), out)
            if a.setup
            else open_and_look(os.path.abspath(a.app), out)
        )
    except ComputerInTheWay as e:
        print(f"Not tried: {e}")
        return 3
    for line in wrong:
        print("WRONG " + line)
    if not wrong:
        print("It opened.")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
