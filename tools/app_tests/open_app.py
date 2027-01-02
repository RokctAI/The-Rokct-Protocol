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
"""Opens one built Android app on an emulator the way a person does, and says whether it opened.

  open_app.py APP.apk                 the app as people install it: it has to stay open and show a page with words on it
  open_app.py APP.apk --steps OUT     built from open_test.dart: also walks the first screens with made-up data, twice

Needs a running emulator and adb, and nothing but Python. Prints a line for each thing that is wrong, in words of our
own: the app's own log can quote code, so it goes to OUT (or nowhere) and is never printed.
Exit code 0: it opened. 1: it didn't. 3: the emulator broke, which says nothing about the app.
"""

import argparse
import glob
import io
import os
import re
import struct
import subprocess
import sys
import tarfile
import time
import zipfile
import zlib

WATCH = 45  # seconds an app is watched after it starts
SILENCE = 150  # seconds without a word from open_test.dart before we call it stuck
LIMIT = 1500  # seconds for all steps
BLANK = 0.004  # a page with less ink than this is empty
EDGE = 0.06  # part of the height at the top and the bottom that belongs to the phone, not to the app

# Google Play Protect refuses to install a downloaded app (from a browser, a chat or the file manager) that declares one of
# these, in South Africa and other countries. An emulator doesn't, so only the file can tell. Google's own list:
# https://developers.google.com/android/play-protect/warning-dev-guidance ("App blocked to protect your device")
GOOGLE_BLOCKS = {
    "android.permission.RECEIVE_SMS": "receive text messages",
    "android.permission.READ_SMS": "read text messages",
    "android.permission.BIND_NOTIFICATION_LISTENER_SERVICE": "see notifications",
    "android.permission.BIND_ACCESSIBILITY_SERVICE": "use the phone for somebody (accessibility)",
}

# Parts of an app that tell another company by themselves that somebody opened it. Ours hold none of Google's (Ray 2026-12-27,
# agent queue item 1098). A library can bring one along unasked, so the built file is looked at: its manifest names each part
# whatever the code is shrunk to, and the counting has one address.
COUNTERS = {
    "com.google.android.gms.measurement.AppMeasurement": "Google Analytics",
    "com.google.firebase.analytics.connector.internal.AnalyticsConnectorRegistrar": "Google Analytics",
    "com.google.firebase.inappmessaging": "Firebase In-App Messaging",
    "com.google.firebase.crashlytics": "Firebase Crashlytics",
    "com.google.firebase.perf": "Firebase Performance",
    "com.google.android.gms.ads.MobileAdsInitProvider": "Google's adverts",
}
COUNTING_ADDRESS = b"app-measurement.com"


class EmulatorBroke(Exception):
    pass


def adb(*args, timeout=60, raw=False):
    try:
        done = subprocess.run(["adb", *args], capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise EmulatorBroke(args[0]) from None
    text = (done.stdout + done.stderr).decode("utf-8", "replace")
    if done.returncode and re.search(
        r"device offline|no devices|device '.*' not found|closed", text
    ):
        raise EmulatorBroke(text.strip()[:200])
    return done.stdout if raw else text.replace("\r", "")


def package_of(apk):
    sdk = (
        os.environ.get("ANDROID_HOME")
        or os.environ.get("ANDROID_SDK_ROOT")
        or "/usr/local/lib/android/sdk"
    )
    tools = sorted(glob.glob(os.path.join(sdk, "build-tools", "*", "aapt2")))
    if not tools:
        sys.exit("No aapt2 on this computer")
    return subprocess.run(
        [tools[-1], "dump", "packagename", apk],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


# Since Android 11 an app sees only what it says it looks for. Without these words in its manifest Android tells it that the
# phone has no voice and no ears, on every phone, and nothing warns while it is built. By the name
# under which the plugin that needs it answers the app.
LOOKS_FOR = {
    b"flutter_tts": (
        "android.intent.action.TTS_SERVICE",
        "speak with the phone's own voice",
    ),
    b"plugin.csdcorp.com/speech_to_text": (
        "android.speech.RecognitionService",
        "turn speech into words",
    ),
}


def deaf_or_mute(apk):
    """What the app can do in its code and Android won't let it do on a phone, or []."""
    with zipfile.ZipFile(apk) as z:
        manifest = z.read("AndroidManifest.xml")
        code = [z.read(n) for n in z.namelist() if re.fullmatch(r"classes\d*\.dex", n)]
    return [
        f"phone: it can't {what}, its manifest doesn't look for {name}"
        for plugin, (name, what) in LOOKS_FOR.items()
        if any(plugin in dex for dex in code)
        and not any(name.encode(e) in manifest for e in ("utf-16-le", "utf-8"))
    ]


def blocked_by_google(apk):
    """Why people couldn't install this file on a phone with Play Protect on, or []."""
    with zipfile.ZipFile(apk) as z:
        manifest = z.read("AndroidManifest.xml")
    # The packed manifest keeps its words whole, in one of these two encodings.
    asks = [
        what
        for name, what in GOOGLE_BLOCKS.items()
        if any(name.encode(e) in manifest for e in ("utf-16-le", "utf-8"))
    ]
    return [
        f"download: Google blocks it on people's phones, because it can ask to {what}"
        for what in asks
    ]


def counted_by_google(apk):
    """Which parts of this file tell Google that somebody opened the app, or []."""
    with zipfile.ZipFile(apk) as z:
        manifest = z.read("AndroidManifest.xml")
        address = any(
            COUNTING_ADDRESS in z.read(n)
            for n in z.namelist()
            if re.fullmatch(r"classes\d*\.dex", n)
        )
    parts = [
        what
        for name, what in COUNTERS.items()
        if any(name.encode(e) in manifest for e in ("utf-16-le", "utf-8"))
    ]
    if address:
        parts.append("Google Analytics")
    return [
        f"counting: {what} is in it, which tells Google who opens the app"
        for what in dict.fromkeys(parts)
    ]


def counted_by_facebook(apk):
    """Whether Facebook's part starts with the app, or []. It then tells Facebook who opens it, and Facebook's own settings can switch
    that on whatever the app says. It comes with a sign-in that no app offers today (agent queue item 1164)."""
    with zipfile.ZipFile(apk) as z:
        manifest = z.read("AndroidManifest.xml")
    if any(
        "com.facebook.internal.FacebookInitProvider".encode(e) in manifest
        for e in ("utf-16-le", "utf-8")
    ):
        return [
            "counting: Facebook's part starts with the app, which tells Facebook who opens it"
        ]
    return []


# ---- what the phone says -------------------------------------------------------------------------------------------


def crash_in(log, package):
    """Why the app closed, from Android's crash log, or ''. Only the kind of error: the rest can quote code."""
    java = re.search(
        rf"FATAL EXCEPTION.*\n.*Process: {re.escape(package)}\b.*\n[^\n]*?((?:\w+\.)+\w*(?:Exception|Error))",
        log,
    )
    if java:
        return java.group(1).rsplit(".", 1)[-1]
    if re.search(rf"FATAL EXCEPTION.*\n.*Process: {re.escape(package)}\b", log):
        return "an error in the Android part"
    native = re.search(rf"signal \d+ \((SIG\w+)\)", log)
    return native.group(1) if native and f">>> {package} <<<" in log else ""


def errors_in(log):
    """How many errors the app caught itself (base_sdk's main.dart writes them), each kind once."""
    return len(
        set(re.findall(r"Uncaught (?:Flutter|platform) error: ([^\n]{0,160})", log))
    )


def words_on(dump):
    """The words and named buttons on the page, from Android's own reading of it (what a screen reader hears)."""
    found = re.findall(r'(?:text|content-desc)="([^"]*)"', dump)
    return [
        w for w in (re.sub(r"&#\d+;|&\w+;|\s+", " ", f).strip() for f in found) if w
    ]


def opening(words):
    """Whether the app still shows its opening picture: nothing to read yet, or only the line at its foot."""
    return words is not None and (
        not words or re.search(r"\bfrom rokct$", " ".join(words), re.I) is not None
    )


def ink(raw):
    """How much of the page differs from its most common colour, 0 to 1. raw is what adb's screencap writes."""
    wide, high = struct.unpack("<II", raw[:8])
    pixels = raw[len(raw) - wide * high * 4 :]
    counts = {}
    seen = 0
    for y in range(int(high * EDGE), int(high * (1 - EDGE)), 6):
        row = y * wide * 4
        for x in range(0, wide, 6):
            at = row + x * 4
            colour = (pixels[at] >> 3, pixels[at + 1] >> 3, pixels[at + 2] >> 3)
            counts[colour] = counts.get(colour, 0) + 1
            seen += 1
    return 1 - max(counts.values()) / seen if seen else 0.0


def png(raw):
    """The same picture as a small PNG, every second pixel."""
    wide, high = struct.unpack("<II", raw[:8])
    pixels = memoryview(raw)[len(raw) - wide * high * 4 :]
    lines = bytearray()
    for y in range(0, high, 2):
        lines.append(0)
        row = pixels[y * wide * 4 : (y + 1) * wide * 4]
        line = bytearray(len(range(0, wide, 2)) * 3)
        for part in range(3):
            line[part::3] = row[part::8]
        lines += line

    def chunk(kind, data):
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data))
        )

    head = struct.pack(
        ">IIBBBBB", len(range(0, wide, 2)), len(range(0, high, 2)), 8, 2, 0, 0, 0
    )
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", head)
        + chunk(b"IDAT", zlib.compress(bytes(lines), 6))
        + chunk(b"IEND", b"")
    )


# ---- one opening ---------------------------------------------------------------------------------------------------


class Phone:
    def __init__(self, package, out):
        self.package, self.out, self.shots = package, out, 0

    def pid(self):
        found = adb("shell", "pidof", self.package).split()
        return found[0] if found else ""

    def picture(self, name):
        raw = adb("exec-out", "screencap", raw=True)
        if len(raw) < 1000:
            raise EmulatorBroke("no picture")
        if self.out:
            self.shots += 1
            with open(
                os.path.join(self.out, f"{self.shots:02d}-{name}.png"), "wb"
            ) as f:
                f.write(png(raw))
        return raw

    def words(self):
        """What a screen reader would read out, or None when Android can't tell (a page that never stops moving)."""
        for _ in range(3):
            adb("shell", "rm", "-f", "/sdcard/page.xml")
            adb("shell", "uiautomator", "dump", "/sdcard/page.xml", timeout=90)
            page = adb("shell", "cat", "/sdcard/page.xml")
            if "<hierarchy" in page:
                mine = "".join(
                    re.findall(
                        rf'<node[^>]*package="{re.escape(self.package)}"[^>]*>', page
                    )
                )
                return words_on(mine)
            time.sleep(4)
        return None

    def start(self, again=False):
        adb("shell", "am", "force-stop", self.package)
        adb("shell", "setprop", "debug.apptest.again", "1" if again else "0")
        for name, service in (
            ("voice", "android.intent.action.TTS_SERVICE"),
            ("ears", "android.speech.RecognitionService"),
        ):
            has = (
                "name="
                in adb(
                    "shell", "cmd", "package", "query-services", "-a", service
                ).lower()
            )
            adb("shell", "setprop", f"debug.apptest.{name}", "1" if has else "0")
        adb("logcat", "-b", "all", "-c")
        main = adb(
            "shell",
            "cmd",
            "package",
            "resolve-activity",
            "--brief",
            "-c",
            "android.intent.category.LAUNCHER",
            self.package,
        )
        activity = main.split()[-1] if "/" in main else f"{self.package}/.MainActivity"
        adb("shell", "am", "start", "-n", activity, timeout=120)
        time.sleep(4)
        return self.pid()

    def closed(self, pid):
        """Why the app is no longer the one that was started, or ''."""
        why = crash_in(adb("logcat", "-b", "crash", "-d"), self.package)
        if why:
            return f"it closed itself ({why})"
        now = self.pid()
        if not now:
            return "it closed itself"
        if now != pid:
            return "it closed itself and started again"
        for hangs in set(
            re.findall(
                r"Application Not Responding: ([\w.]+)",
                adb("shell", "dumpsys", "window", "windows"),
            )
        ):
            if hangs == self.package:
                return "it hangs"
            # Another app of a slow emulator, mostly its home screen: its message would cover the page.
            adb("shell", "am", "force-stop", hangs)
        return ""

    def keep_log(self, name):
        log = adb("logcat", "-d", timeout=120)
        if self.out:
            with open(
                os.path.join(self.out, f"{name}.log"), "w", encoding="utf-8"
            ) as f:
                f.write(
                    log[-3_000_000:]
                    + "\n--- crash log ---\n"
                    + adb("logcat", "-b", "crash", "-d")
                )
        return log


CANNOT_DRAW = re.compile(
    r"can.t (load|show)|problem loading|couldn.t (load|add)", re.I
)  # what a home screen writes in its place


def widgets_of(package, dump):
    """The app's home screen widgets, from what Android says of all of them."""
    found = re.findall(rf"{re.escape(package)}/([\w.$]+)", dump.split("Widgets:")[0])
    return list(dict.fromkeys(package + c if c.startswith(".") else c for c in found))


def middle_of(node):
    left, top, right, bottom = map(
        int, re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', node).groups()
    )
    return str((left + right) // 2), str((top + bottom) // 2)


def read_page():
    adb("shell", "rm", "-f", "/sdcard/page.xml")
    adb("shell", "uiautomator", "dump", "/sdcard/page.xml", timeout=90)
    return adb("shell", "cat", "/sdcard/page.xml")


def add_widgets(phone):
    """Puts each widget of the running app on the phone's home screen and looks whether it draws there."""
    wrong, names = [], widgets_of(phone.package, adb("shell", "dumpsys", "appwidget"))
    for name in names:
        short = name.rsplit(".", 1)[-1]
        button, page = None, ""
        # The home screen of a slow test phone may let the first ask go by, so it is woken and asked up to three times.
        for _ in range(3):
            adb("shell", "setprop", "debug.apptest.widget", "wait")
            adb("shell", "input", "keyevent", "KEYCODE_HOME")
            time.sleep(6)
            adb(
                "shell",
                "monkey",
                "-p",
                phone.package,
                "-c",
                "android.intent.category.LAUNCHER",
                "1",
            )
            time.sleep(4)
            adb("shell", "setprop", "debug.apptest.widget", name)
            end = time.time() + 40
            while time.time() < end and not button:
                time.sleep(2)
                page = read_page()
                button = re.search(r'<node[^>]*text="Add (?:to|auto)[^"]*"[^>]*>', page)
            if button:
                break
        said = re.search(
            rf"APPTEST ?: WIDGET {re.escape(name)} (\w+)",
            adb("logcat", "-d", "-s", "APPTEST:I"),
        )
        if not button:
            phone.picture(f"widget-{short}-not-offered")
            why = f"the app said {said.group(1)}" if said else "the app said nothing"
            print(
                f"widget {short}: not tried, the phone did not offer to add it ({why})"
            )
            print(
                f"  on the page: {[w for w in re.findall(r'text="([^"]+)"', page)][:12] or 'it could not be read'}"
            )
            continue
        adb("shell", "input", "tap", *middle_of(button.group(0)))
        time.sleep(4)
        adb("shell", "input", "keyevent", "KEYCODE_HOME")
        for _ in range(4):
            time.sleep(3)
            page = read_page()
            if f'resource-id="{phone.package}:id/' in page or CANNOT_DRAW.search(page):
                break
            # A slow test phone says so of its own home screen, on top of the widget.
            wait = re.search(r'<node[^>]*text="Wait"[^>]*>', page)
            if wait:
                adb("shell", "input", "tap", *middle_of(wait.group(0)))
                continue
            adb(
                "shell", "input", "swipe", "900", "1000", "100", "1000", "200"
            )  # it may be on the next page
        phone.picture(f"widget-{short}")
        if f'resource-id="{phone.package}:id/' in page:
            print(f"widget {short}: on the home screen")
        elif CANNOT_DRAW.search(page):
            wrong.append(f"widget {short}: the phone can't draw it")
        else:
            print(f"widget {short}: added, but not found on the home screen")
    adb("shell", "setprop", "debug.apptest.widget", "none")
    why = crash_in(adb("logcat", "-b", "crash", "-d"), phone.package) if names else ""
    return [*wrong, f"widget: the app closed itself ({why})"] if why else wrong


def as_installed(phone):
    """Opens the app and looks at it from outside only, as for a build that people download."""
    pid = phone.start()
    if not pid:
        return [
            f"start: {crash_in(adb('logcat', '-b', 'crash', '-d'), phone.package) or 'it does not start'}"
        ]
    end = time.time() + WATCH
    while time.time() < end:
        why = phone.closed(pid)
        if why:
            return [f"start: {why}"]
        time.sleep(3)
    words = phone.words()
    end = time.time() + WATCH
    while opening(words) and time.time() < end:
        time.sleep(5)
        words = phone.words()
    raw = phone.picture("first-page")
    why = phone.closed(pid)
    if why:
        return [f"start: {why}"]
    if ink(raw) < BLANK:
        return ["first page: it is empty"]
    if opening(words):
        return ["first page: it never got past its opening picture"]
    print(
        f"first page: {len(words) if words is not None else 'some'} words and buttons"
    )
    return []


def press(keys, hold):
    """Presses the phone's own buttons, as a check of the app asked for (phone.dart). hold: milliseconds."""
    if len(keys) == 1 and not hold:
        adb("shell", "input", "keyevent", *keys)
    else:
        adb(
            "shell",
            "input",
            "keycombination",
            "-t",
            str(max(hold, 100)),
            *keys,
            timeout=60 + hold // 1000,
        )


def in_front(package):
    """Whether the app has the phone's keys, and not a window that Android or another app put over it."""
    focus = re.findall(
        r"mCurrentFocus=.*", adb("shell", "dumpsys", "window", "displays")
    )
    return not focus or any(package in f for f in focus)


def allow(phone, name):
    """Says yes to what Android itself asks the person (may the app use the microphone?). Gives how often it asked."""
    asked = 0
    for _ in range(4):
        yes = re.search(
            r'<node[^>]*id/permission_allow(?:_foreground_only)?_button"[^>]*>',
            read_page(),
        )
        if yes:
            asked += 1
            phone.picture(f"{name}-asks-{asked}")
            adb("shell", "input", "tap", *middle_of(yes.group(0)))
        elif asked:
            break
        time.sleep(2)
    return asked


def with_steps(phone, again):
    """Lets open_test.dart walk the screens and judges each one. again: only that it opens a second time, signed in."""
    pid = phone.start(again)
    wrong, seen, heard, began = [], 0, time.time(), time.time()
    if not pid:
        return [
            f"start: {crash_in(adb('logcat', '-b', 'crash', '-d'), phone.package) or 'it does not start'}"
        ], 0
    while True:
        said = re.findall(
            r"APPTEST ?: (\S+) (\S+) ?(.*)", adb("logcat", "-d", "-s", "APPTEST:I")
        )
        for kind, key, rest in said[seen:]:
            seen += 1
            heard = time.time()
            if kind == "BAD":
                wrong.append(f"{key}: {rest}")
            elif kind == "PAGE" and ink(phone.picture(key)) < BLANK:
                wrong.append(f"{key}: the page is empty")
            elif kind == "NOTE":
                print(f"{key}: {rest}")
            elif kind == "KEY":
                if not in_front(phone.package):
                    phone.picture("covered")
                    wrong.append(
                        "something of the phone stands over the app and gets its keys"
                    )
                press(key.split("+"), int(rest or 0))
            elif kind == "ALLOW":
                adb(
                    "shell",
                    "setprop",
                    "debug.apptest.allowed",
                    f"{rest.strip()}:{allow(phone, key)}",
                )
            elif kind == "DONE":
                return wrong, int(key)
        why = phone.closed(pid)
        if why:
            last = said[-1][1] if said else "start"
            return [*wrong, f"after {last}: {why}"], 0
        if time.time() - heard > SILENCE or time.time() - began > LIMIT:
            phone.picture("stuck")
            return [
                *wrong,
                f"after {said[-1][1] if said else 'start'}: it got stuck",
            ], 0
        time.sleep(1)


# Android copies an app's own files to the person's Google account every night, unless the app says no. What an app keeps on
# the phone (chats, lessons, a sign-in) is not ours to hand on, so our apps let it copy one empty mark and nothing else
# (core base/dart/templates/android, res/xml/backup_rules.xml). One file of each kind is put in the app here, to see it stay.
PLANTED = {
    "files/sticks_chats/planted.json": "a chat",
    "files/planted.txt": "a file",
    "app_flutter/planted.txt": "a document",
    "databases/planted.db": "a database",
    "shared_prefs/planted.xml": "a setting",
}
LOCAL = "com.android.localtransport/.LocalTransport"  # Android's own stand-in for the Google account: it keeps the copy here


def goes_along(names):
    """What of PLANTED is in a copy, by the names in it (apps/PACKAGE/KIND/PATH)."""
    kinds = {
        "files": "f",
        "app_flutter": "r/app_flutter",
        "databases": "db",
        "shared_prefs": "sp",
    }
    found = {n.split("/", 2)[-1] for n in names}
    return [
        what
        for path, what in PLANTED.items()
        if kinds[path.split("/", 1)[0]] + "/" + path.split("/", 1)[1] in found
    ]


def copied_to_google(phone):
    """What of the app Android would copy to the person's Google account."""
    adb("root")
    adb("wait-for-device")
    time.sleep(2)
    if adb("shell", "id", "-u").strip() != "0":
        print("backup: not tried, this phone lets nobody look")
        return []
    home = f"/data/data/{phone.package}"
    owner = adb("shell", "stat", "-c", "%u", home).strip()
    for path in PLANTED:
        adb(
            "shell",
            f"mkdir -p {home}/{os.path.dirname(path)} && echo '<map />' > {home}/{path}",
        )
        adb("shell", f"chown -R {owner}:{owner} {home}/{path.split('/', 1)[0]}")
    adb("shell", "restorecon", "-R", home)
    adb("shell", "bmgr", "enable", "true")
    adb("shell", "bmgr", "transport", LOCAL)
    said = adb("shell", "bmgr", "backupnow", phone.package, timeout=180)
    kept = adb(
        "shell", f"find /data/data/{LOCAL.split('/')[0]} -type f -name {phone.package}"
    ).split()
    result = re.search(
        rf"Package {re.escape(phone.package)} with result: ([^\n]+)", said
    )
    if not kept:
        print(
            f"backup: nothing was copied ({result.group(1).strip() if result else 'Android said nothing'})"
        )
        return []
    try:
        with tarfile.open(
            fileobj=io.BytesIO(adb("exec-out", "cat", kept[0], raw=True))
        ) as copy:
            names = [m.name for m in copy if m.isfile()]
    except tarfile.TarError:
        print("backup: the copy could not be read")
        return []
    print(f"backup: {len(names)} files in the copy")
    return [
        f"backup: {what} on the phone goes to the person's Google account"
        for what in goes_along(names)
    ]


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("apk")
    ap.add_argument(
        "--steps", action="store_true", help="the APK is built from open_test.dart"
    )
    ap.add_argument(
        "--not-yet",
        action="append",
        default=[],
        metavar="PERMISSION",
        help="Android still asks the person for this one",
    )
    ap.add_argument(
        "--out", default="", help="folder for the pictures and the app's log"
    )
    a = ap.parse_args()
    if a.out:
        os.makedirs(a.out, exist_ok=True)
    blocked = (
        blocked_by_google(a.apk)
        + deaf_or_mute(a.apk)
        + counted_by_google(a.apk)
        + counted_by_facebook(a.apk)
    )
    if not counted_by_google(a.apk):
        print("counting: no part of Google that counts who opens it")
    if not counted_by_facebook(a.apk):
        print("counting: Facebook's part doesn't start with it")
    package = package_of(a.apk)
    phone = Phone(package, a.out)
    adb("wait-for-device", timeout=300)
    adb(
        "shell",
        "settings",
        "put",
        "secure",
        "immersive_mode_confirmations",
        "confirmed",
    )
    adb("uninstall", package)
    # -g: Android's own questions (notifications, place) would cover the page.
    said = adb("install", "-g", a.apk, timeout=600)
    if "Success" not in said:
        reason = re.search(r"INSTALL_\w+", said)
        if not reason:
            raise EmulatorBroke("install")
        for line in [*blocked, f"install: Android refuses it ({reason.group(0)})"]:
            print("WRONG " + line)
        return 1
    for permission in a.not_yet:
        adb("shell", "pm", "revoke", package, permission)
    if a.steps:
        wrong, pages = with_steps(phone, False)
        errors = errors_in(phone.keep_log("walk"))
        print(f"{pages} pages walked, {errors} errors it caught itself")
        # What went wrong on one page doesn't keep it from being opened again.
        if not any(w.startswith(("after ", "start: ")) for w in wrong):
            adb("shell", "setprop", "debug.apptest.widget", "wait")
            # Put over itself, as a new version is: what the app keeps, a sign-in first of all, has to outlast that.
            if "Success" not in adb("install", "-r", a.apk, timeout=600):
                wrong.append("update: Android does not install it over itself")
            second, _ = with_steps(phone, True)
            wrong += [f"second start, {w}" for w in second]
            wrong += [] if second else add_widgets(phone)
            phone.keep_log("second-start")
    else:
        wrong = as_installed(phone)
        print(f"{errors_in(phone.keep_log('as-installed'))} errors it caught itself")
    wrong += blocked + copied_to_google(phone)
    for line in wrong:
        print("WRONG " + line)
    return 1 if wrong else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except EmulatorBroke as e:
        print(f"The emulator broke: {e}")
        sys.exit(3)
