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
import json
import os
import struct
import sys
import tarfile
import tempfile
import unittest
import zipfile
from unittest import mock

import yaml

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = [os.path.join(ROOT, "tools", "app_tests")]
import apps  # noqa: E402
import fits  # noqa: E402
import open_app  # noqa: E402

JAVA = """--------- beginning of crash
E AndroidRuntime: FATAL EXCEPTION: main
E AndroidRuntime: Process: com.app.demo, PID: 4711
E AndroidRuntime: java.lang.RuntimeException: Unable to start activity
"""
NATIVE = "F DEBUG   : pid: 1, tid: 1, name: x  >>> com.app.demo <<<\nF DEBUG   : signal 11 (SIGSEGV), code 1\n"


def screen(draw=0, wide=100, high=200):
    """A white screen as adb's screencap writes it, with that many black rows in its middle."""
    rows = [
        b"\0\0\0\xff" * wide if 80 <= y < 80 + draw else b"\xff" * 4 * wide
        for y in range(high)
    ]
    return struct.pack("<IIII", wide, high, 1, 0) + b"".join(rows)


class FakePhone(open_app.Phone):
    """A phone that says what each test gives it."""

    def __init__(self, pids=("1",), raw=None, words=("Sign in",)):
        super().__init__("com.app.demo", "")
        self.pids, self.raw, self.read = list(pids), raw or screen(40), words

    def pid(self):
        return self.pids.pop(0) if len(self.pids) > 1 else self.pids[0]

    def start(self, again=False):
        return self.pid()

    def picture(self, name):
        return self.raw

    def words(self):
        return self.read if self.read is None else list(self.read)


class AppTests(unittest.TestCase):
    def setUp(self):
        self.logs = {"crash": "", "steps": "", "windows": ""}

        def adb(*args, **_):
            return self.logs[
                "crash"
                if "crash" in args
                else "steps"
                if "APPTEST:I" in args
                else "windows"
            ]

        for patch in (
            mock.patch.object(open_app, "adb", adb),
            mock.patch.object(open_app.time, "sleep", lambda s: None),
            mock.patch.object(open_app, "WATCH", 0.05),
            mock.patch("builtins.print"),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def test_a_file_that_google_blocks_is_named(self):
        def apk(*names, encoding):
            made = io.BytesIO()
            with zipfile.ZipFile(made, "w") as z:
                z.writestr(
                    "AndroidManifest.xml",
                    b"\x03\x00\x08\x00"
                    + b"\0\0".join(n.encode(encoding) for n in names),
                )
            return made

        fine = (
            "android.permission.READ_CALL_LOG",
            "android.permission.POST_NOTIFICATIONS",
            "android.permission.REQUEST_INSTALL_PACKAGES",
        )
        for encoding in ("utf-16-le", "utf-8"):
            self.assertEqual(
                open_app.blocked_by_google(apk(*fine, encoding=encoding)), []
            )
            for name, what in open_app.GOOGLE_BLOCKS.items():
                self.assertEqual(
                    [
                        what in line
                        for line in open_app.blocked_by_google(
                            apk(*fine, name, encoding=encoding)
                        )
                    ],
                    [True],
                )

    def test_an_app_that_speaks_or_listens_says_so_to_android(self):
        def apk(code, *names, encoding="utf-16-le"):
            made = io.BytesIO()
            with zipfile.ZipFile(made, "w") as z:
                z.writestr(
                    "AndroidManifest.xml",
                    b"\x03\x00\x08\x00"
                    + b"\0\0".join(n.encode(encoding) for n in names),
                )
                z.writestr("classes2.dex", b"dex\n039\0" + code)
            return made

        voice, ears = (
            ("flutter_tts", "android.intent.action.TTS_SERVICE"),
            ("plugin.csdcorp.com/speech_to_text", "android.speech.RecognitionService"),
        )
        self.assertEqual(open_app.deaf_or_mute(apk(b"nothing of the kind")), [])
        for plugin, name in (voice, ears):
            self.assertIn(name, "".join(open_app.deaf_or_mute(apk(plugin.encode()))))
            for encoding in ("utf-16-le", "utf-8"):
                self.assertEqual(
                    open_app.deaf_or_mute(
                        apk(plugin.encode(), name, encoding=encoding)
                    ),
                    [],
                )
        self.assertEqual(
            len(open_app.deaf_or_mute(apk((voice[0] + ears[0]).encode()))), 2
        )

    def test_a_check_of_the_app_names_what_is_not_yet_allowed(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(apps.not_yet_allowed(folder), [])
            apps.write(
                "// Words.\n// Not yet allowed: android.permission.RECORD_AUDIO\n",
                folder,
                "integration_test",
                "blind.phone.dart",
            )
            self.assertEqual(
                apps.not_yet_allowed(folder), ["android.permission.RECORD_AUDIO"]
            )

    def test_a_check_of_the_app_says_yes_to_what_android_asks(self):
        page = '<node text="While using the app" resource-id="com.android.permissioncontroller:id/permission_allow_foreground_only_button" bounds="[0,100][200,300]" />'
        taps, pictures, shown = [], [], [page]

        def adb(*a, **_):
            if "tap" in a:
                taps.append(a[-2:])
                shown[0] = '<node text="Ready" resource-id="" bounds="[0,0][9,9]" />'
            return shown[0] if "cat" in a else ""

        phone = mock.Mock(picture=pictures.append)
        with (
            mock.patch.object(open_app, "adb", adb),
            mock.patch.object(open_app.time, "sleep"),
        ):
            self.assertEqual(open_app.allow(phone, "blind"), 1)
            self.assertEqual(open_app.allow(phone, "blind"), 0)
        self.assertEqual((taps, pictures), ([("100", "200")], ["blind-asks-1"]))

    def test_a_check_of_the_app_presses_the_phones_buttons(self):
        pressed = []
        self.logs["steps"] = (
            "I APPTEST : NOTE blind a word\nI APPTEST : KEY 25 0\nI APPTEST : KEY 25+24 4500\nI APPTEST : BAD blind it is silent\nI APPTEST : DONE 3 \n"
        )
        adb = open_app.adb
        with mock.patch.object(
            open_app,
            "adb",
            lambda *a, **k: pressed.append(a[2:]) if "input" in a else adb(*a, **k),
        ):
            self.assertEqual(
                open_app.with_steps(FakePhone(), False), (["blind: it is silent"], 3)
            )
        self.assertEqual(
            pressed, [("keyevent", "25"), ("keycombination", "-t", "4500", "25", "24")]
        )

    def test_keys_that_another_window_gets_are_a_fault(self):
        self.logs["steps"] = "I APPTEST : KEY 25 0\nI APPTEST : DONE 3 \n"
        adb = open_app.adb
        for window, wrong in (
            ("com.app.demo/.MainActivity", []),
            (
                "com.android.server.telecom/.ConfirmCallDialogActivity",
                ["something of the phone stands over the app and gets its keys"],
            ),
        ):
            with mock.patch.object(
                open_app,
                "adb",
                lambda *a, **k: (
                    f" mCurrentFocus=Window{{1 u0 {window}}}"
                    if "displays" in a
                    else ""
                    if "input" in a
                    else adb(*a, **k)
                ),
            ):
                self.assertEqual(open_app.with_steps(FakePhone(), False), (wrong, 3))

    def test_only_the_apps_own_checks_come_along(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in (
                "sticks.blind.phone.dart",
                "radio.play.phone.dart",
                "agent.tour.yaml",
            ):
                apps.write(
                    "// " + name,
                    folder,
                    ".rokct",
                    "cache",
                    "agent",
                    "test",
                    "tour",
                    name,
                )
            for app, checks in (
                ("sticks", "{'blind': blind.check}"),
                ("polaris", "{}"),
            ):
                apps.own_checks(folder, app)
                self.assertIn(
                    checks, apps.read(folder, "integration_test", "phone_checks.g.dart")
                )
            self.assertEqual(
                sorted(os.listdir(os.path.join(folder, "integration_test"))),
                ["blind.phone.dart", "phone.dart", "phone_checks.g.dart"],
            )

    def test_a_part_of_google_that_counts_is_named(self):
        def apk(*names, encoding="utf-8", code=b"dex"):
            made = io.BytesIO()
            with zipfile.ZipFile(made, "w") as z:
                z.writestr(
                    "AndroidManifest.xml",
                    b"\x03\x00\x08\x00"
                    + b"\0\0".join(n.encode(encoding) for n in names),
                )
                z.writestr("classes.dex", b"dex")
                z.writestr("classes2.dex", code)
            return made

        # What messages to the phone and a sign-in need stays.
        fine = (
            "com.google.firebase.messaging.FirebaseMessagingService",
            "com.google.firebase.provider.FirebaseInitProvider",
            "com.google.firebase.auth.FirebaseAuthRegistrar",
            "com.google.android.datatransport.runtime.backends.TransportBackendDiscovery",
        )
        for encoding in ("utf-16-le", "utf-8"):
            self.assertEqual(
                open_app.counted_by_google(apk(*fine, encoding=encoding)), []
            )
            for name, what in open_app.COUNTERS.items():
                self.assertEqual(
                    [
                        what in line
                        for line in open_app.counted_by_google(
                            apk(*fine, name, encoding=encoding)
                        )
                    ],
                    [True],
                )
        # Facebook's part may be in the app for a sign-in, but not start with it. Counting that is switched off doesn't help.
        idle, starts = (
            (
                "com.facebook.FacebookActivity",
                "com.facebook.sdk.AutoLogAppEventsEnabled",
            ),
            "com.facebook.internal.FacebookInitProvider",
        )
        for encoding in ("utf-16-le", "utf-8"):
            self.assertEqual(
                [
                    len(open_app.counted_by_facebook(apk(*n, encoding=encoding)))
                    for n in (fine, idle, (*idle, starts))
                ],
                [0, 0, 1],
            )
        # A part that hides its name from the manifest still needs the address; both together are one fault.
        hidden = b"..https://app-measurement.com/a.."
        self.assertEqual(len(open_app.counted_by_google(apk(*fine, code=hidden))), 1)
        self.assertEqual(
            len(
                open_app.counted_by_google(
                    apk(*list(open_app.COUNTERS)[:2], code=hidden)
                )
            ),
            1,
        )

    def test_a_blocked_file_fails_even_when_the_app_opens(self):
        for blocked, code in (([], 0), (["download: Google blocks it"], 1)):
            with (
                mock.patch.object(open_app, "blocked_by_google", return_value=blocked),
                mock.patch.object(open_app, "deaf_or_mute", return_value=[]),
                mock.patch.object(open_app, "counted_by_google", return_value=[]),
                mock.patch.object(open_app, "counted_by_facebook", return_value=[]),
                mock.patch.object(open_app, "package_of", return_value="com.app.demo"),
                mock.patch.object(open_app, "Phone", lambda *_: FakePhone()),
                mock.patch.object(open_app, "adb", return_value="Success"),
                mock.patch.object(FakePhone, "closed", return_value=""),
                mock.patch.object(sys, "argv", ["open_app.py", "app.apk"]),
            ):
                self.assertEqual(open_app.main(), code)

    def test_plan(self):
        self.assertEqual(apps.plan("all"), list(apps.APPS))
        self.assertEqual(apps.plan("betassist radio"), ["BetAssist", "radio"])
        for wrong in ("", "nothing-of-ours"):
            with self.assertRaises(SystemExit):
                apps.plan(wrong)

    def test_every_app_has_its_composer_file_and_known_faults_name_an_app(self):
        kinds = {
            f[:-5]
            for f in os.listdir(
                os.path.join(ROOT, "core", "utils", "flutter", "composer")
            )
            if f.endswith(".json")
        }
        self.assertLessEqual(
            {a.replace("paas_", "").replace("mini", "").lower() for a in apps.APPS},
            kinds,
        )
        with open(
            os.path.join(ROOT, "tools", "app_tests", "known.json"), encoding="utf-8"
        ) as f:
            for app, faults in json.load(f).items():
                self.assertIn(app, apps.APPS)
                for where in faults.values():
                    self.assertRegex(where, "queue")

    def test_an_app_that_does_not_fit_says_why(self):
        with tempfile.TemporaryDirectory() as work:
            os.makedirs(os.path.join(work, "radio", ".rokct"))
            with open(
                os.path.join(work, "radio", ".rokct", "x.log"), "w", encoding="utf-8"
            ) as f:
                f.write("the real reason")

            def fit(code):
                with mock.patch.object(
                    fits.apps, "compose", return_value=[sys.executable, "-c", code]
                ):
                    return fits.fit(work, "radio")

            self.assertIsNone(fit("print('[!] a warning')"))
            why = fit(
                "print('a long story'); print('[!] Compose FAILED: old'); print('    - the file'); raise SystemExit(1)"
            )
            self.assertEqual(why, "[!] Compose FAILED: old\n    - the file")
            self.assertIn(
                "the real reason",
                fit(
                    "raise SystemExit('Installer failed. Error log written to: .rokct/x.log')"
                ),
            )
            self.assertIn(
                "token: None",
                fit(
                    "import os; raise SystemExit('token: ' + str(os.environ.get('GH_TOKEN')))"
                ),
            )

    def test_an_app_that_opens(self):
        self.assertEqual(open_app.as_installed(FakePhone()), [])
        self.assertEqual(open_app.as_installed(FakePhone(words=None)), [])

    def test_an_app_that_closes_itself(self):
        self.assertIn(
            "closed itself", open_app.as_installed(FakePhone(pids=("1", "")))[0]
        )
        self.assertIn(
            "started again", open_app.as_installed(FakePhone(pids=("1", "2")))[0]
        )
        self.assertIn("does not start", open_app.as_installed(FakePhone(pids=("",)))[0])
        for log, kind in ((JAVA, "RuntimeException"), (NATIVE, "SIGSEGV")):
            self.logs["crash"] = log
            self.assertIn(kind, open_app.as_installed(FakePhone())[0])
            self.assertEqual(open_app.crash_in(log, "com.other.app"), "")

    def test_an_empty_page(self):
        self.assertIn("empty", open_app.as_installed(FakePhone(raw=screen()))[0])
        for words in ((), ("from", "ROKCT")):
            self.assertIn(
                "opening picture", open_app.as_installed(FakePhone(words=words))[0]
            )

    def test_an_app_that_hangs(self):
        self.logs["windows"] = "Window{1 u0 Application Not Responding: com.app.demo}"
        self.assertIn("hangs", open_app.as_installed(FakePhone())[0])
        # The phone's own home screen hangs on a slow emulator: its message goes, and the app is not blamed.
        self.logs["windows"] = (
            "Window{1 u0 Application Not Responding: com.google.android.apps.nexuslauncher}"
        )
        self.assertEqual(open_app.as_installed(FakePhone()), [])

    def test_steps(self):
        say = "12-23 06:00:00.000  1  1 I APPTEST : "
        good = [
            say + "START app ",
            say + "PAGE first-page 9 words",
            say + "STEP demo_sign_in ",
            say + "PAGE home 30 words",
            say + "DONE 2 ",
        ]
        self.logs["steps"] = "\n".join(good)
        self.assertEqual(open_app.with_steps(FakePhone(), False), ([], 2))
        self.assertEqual(len(open_app.with_steps(FakePhone(raw=screen()), False)[0]), 2)
        self.logs["steps"] = "\n".join(
            [*good[:3], say + "BAD home a part of the page broke (1)", *good[3:]]
        )
        self.assertEqual(
            open_app.with_steps(FakePhone(), False)[0],
            ["home: a part of the page broke (1)"],
        )
        self.logs["steps"] = "\n".join(good[:2])
        with mock.patch.object(open_app, "SILENCE", 0.05):
            self.assertEqual(
                open_app.with_steps(FakePhone(), False)[0],
                ["after first-page: it got stuck"],
            )
        self.assertIn(
            "after first-page: it closed itself",
            open_app.with_steps(FakePhone(pids=("1", "1", "")), False)[0][0],
        )

    def test_widgets(self):
        said = (
            "Providers:\n  [0] provider ProviderId{user:0, app:10190, cmp:ComponentInfo{app.radio.fm/app.radio.fm.RadioWidgetProvider}}\n"
            "  [1] provider ProviderId{user:0, app:10190, cmp:ComponentInfo{app.radio.fm/.Second}}\n"
            "  [2] provider ProviderId{user:0, app:10101, cmp:ComponentInfo{com.other/com.other.Clock}}\nWidgets:\n"
        )
        self.assertEqual(
            open_app.widgets_of("app.radio.fm", said),
            ["app.radio.fm.RadioWidgetProvider", "app.radio.fm.Second"],
        )
        self.assertEqual(
            open_app.middle_of('<node bounds="[100,200][300,260]">'), ("200", "230")
        )
        for words in (
            "Can't load widget",
            "Can\u2019t show content",
            "Problem loading widget",
        ):
            self.assertTrue(open_app.CANNOT_DRAW.search(words), words)
        self.assertFalse(open_app.CANNOT_DRAW.search("LIVE Musina FM Next favourite"))

    def test_what_would_go_to_the_google_account(self):
        app = "apps/com.app.demo/"
        everything = [
            app + n
            for n in (
                "_manifest",
                "f/sticks_chats/planted.json",
                "f/planted.txt",
                "r/app_flutter/planted.txt",
                "db/planted.db",
                "sp/planted.xml",
                "sp/rokct_restore_credentials.xml",
            )
        ]
        self.assertEqual(
            open_app.goes_along(everything), list(open_app.PLANTED.values())
        )
        self.assertEqual(open_app.goes_along([everything[0], everything[-1]]), [])
        copy = io.BytesIO()
        with tarfile.open(fileobj=copy, mode="w") as tar:
            for name in everything[1:3]:
                tar.addfile(tarfile.TarInfo(name))

        def adb(*args, raw=False, **_):
            if raw:
                return copy.getvalue()
            said = " ".join(args)
            return (
                "0"
                if "id -u" in said
                else "10123"
                if "stat" in said
                else "/data/x/com.app.demo"
                if "find" in said
                else ""
            )

        with mock.patch.object(open_app, "adb", adb):
            wrong = open_app.copied_to_google(FakePhone())
        self.assertEqual(
            [("a chat" in w, "a file" in w) for w in wrong],
            [(True, False), (False, True)],
        )
        with mock.patch.object(open_app, "adb", return_value=""):
            self.assertEqual(open_app.copied_to_google(FakePhone()), [])

    def test_what_is_on_the_page(self):
        self.assertEqual(
            open_app.words_on(
                '<node text="" content-desc="Sign in&#10;now"/><node text=" "/>'
            ),
            ["Sign in now"],
        )
        self.assertEqual(open_app.ink(screen()), 0)
        self.assertGreater(open_app.ink(screen(40)), 0.1)
        self.assertTrue(open_app.png(screen(40)).startswith(b"\x89PNG"))
        self.assertEqual(
            open_app.errors_in(
                "Uncaught Flutter error: a\nUncaught Flutter error: a\nUncaught platform error: b\n"
            ),
            2,
        )

    def test_known_faults_wait_and_mended_ones_are_named(self):
        lines = [
            "steps: 9 pages walked",
            "WRONG steps, home: it is empty",
            "WRONG installed, start: it hangs",
        ]
        self.assertEqual(
            apps.judge(
                lines,
                {
                    "steps, home:": "queue item 1",
                    "steps, chat:": "queue item 2",
                    "steps, list:": "now and then, queue item 3",
                },
            ),
            (
                ["installed, start: it hangs"],
                ["steps, home: it is empty"],
                ["steps, chat:"],
            ),
        )

    def test_no_setting_is_real_and_none_is_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            apps.write(
                "const a = String.fromEnvironment('BASE_URL'); const b = String.fromEnvironment(\n 'PAY_KEY');\n"
                "const c = String.fromEnvironment('LOCALE_CODE', defaultValue: 'en');",
                tmp,
                "lib",
                "a.dart",
            )
            text = apps.made_up_settings(tmp)
        self.assertIn("BASE_URL=https://made-up.invalid\n", text)
        self.assertIn("PAY_KEY=made-up\n", text)
        self.assertNotIn("LOCALE_CODE", text)  # its default is the app's own

    def test_an_app_without_a_tour_signs_in_and_opens_its_home(self):
        composer = {
            "sdks": [
                {"name": n, "enabled": True, "home_sdk": n == "betassist_sdk"}
                for n in ("betassist_sdk", "auth_sdk", "base_sdk")
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = apps.tour_of(tmp, "BetAssist", composer)
            self.assertEqual(
                yaml.safe_load(apps.read(tmp, path))["tour"],
                [{"fragment": "auth"}, {"fragment": "betassist"}],
            )

    def build(self, *logs):
        """Builds with a made-up Gradle that says each of these in turn. An empty one means that it built."""
        logs, waits, said = list(logs), [], []

        def quiet(args, folder):
            apps.run.LOG.append(logs[0])
            return 1 if logs.pop(0) else 0

        with (
            mock.patch.object(apps.run, "quiet", quiet),
            mock.patch.object(apps.run, "say", said.append),
            mock.patch.object(apps.run, "LOG", []),
            mock.patch.object(apps.time, "sleep", waits.append),
        ):
            return apps.build_apk([], ""), waits, said

    def test_a_failed_download_names_the_server_and_nothing_private(self):
        busy = "> Could not GET 'https://repo.maven.apache.org/maven2/a/b.pom'. Received status code 429 from server: Too Many Requests\n"
        why, waits, said = self.build(
            busy, "Could not GET 'https://secret.example/key=1'.\nRead timed out", busy
        )
        self.assertEqual(
            (why, waits),
            (
                "a download failed three times: repo.maven.apache.org answered 429",
                [60, 180],
            ),
        )
        self.assertIn("a download failed (repo.maven.apache.org answered 429)", said[0])
        self.assertIn("a download failed (a server gave no answer)", said[1])
        self.assertEqual(self.build(busy, "")[0], "")

    def test_another_fault_or_a_missing_file_is_not_tried_again(self):
        for log in (
            "Error: Expected ';'",
            "Could not GET 'https://dl.google.com/a.pom'. Received status code 404 from server: Not Found",
        ):
            self.assertEqual(self.build(log)[:2], ("it does not build", []))

    def test_the_workflow_keeps_private_code_private(self):
        with open(
            os.path.join(ROOT, ".github", "workflows", "app-tests.yml"),
            encoding="utf-8",
        ) as f:
            text = f.read()
        steps = yaml.safe_load(text)["jobs"]["open"]["steps"]
        self.assertEqual(
            [s["name"] for s in steps if "MONOREPO_PAT" in str(s)],
            ["Fetch the app and its parts"],
        )
        self.assertNotIn("upload-artifact", text)
        self.assertEqual(
            set(yaml.safe_load(text)[True]), {"workflow_dispatch", "workflow_call"}
        )


if __name__ == "__main__":
    unittest.main()
