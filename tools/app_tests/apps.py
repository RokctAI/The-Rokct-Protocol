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
"""Builds our phone apps and opens each one on an emulator, on a GitHub runner of this public repo.

An app is put together as its release build does it, from its public repo and the private SDKs, so like the other tests
here (../sdk_tests/run.py) only names and counts are printed and the rest goes out sealed. The settings are made up: no
live server, key or account is touched.

  apps.py plan  APPS           -> JSON list for the job matrix
  apps.py fetch WORK APP       -> clones the app and the SDK repos (GH_TOKEN, REFS); prints flutter=VERSION
  apps.py build WORK APP HOW   -> HOW is "steps" (made-up data, open_test.dart), "installed" (as people get it), or both
  apps.py open  WORK APP       -> opens what was built (open_app.py) and says RESULT
"""

import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
PROTOCOL = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [HERE, os.path.join(HERE, os.pardir, "sdk_tests")]
import run  # noqa: E402

APPS = run.APPS
TOOLS = "shared-workflows"  # its tour script turns an app's guided tour into the steps of open_test.dart
APK = {"steps": "app-debug.apk", "installed": "app-release.apk"}
SITE = "https://made-up.invalid"
GOOGLE_KEY = "AIza" + "0" * 35  # the shape Google's code asks for
FLUTTER = "3.44.9"  # as universal-flutter-build.yml when an app names none


def plan(wanted):
    names = list(APPS) if wanted.strip() == "all" else wanted.replace(",", " ").split()
    known = {a.lower(): a for a in APPS}
    if not names or any(n.lower() not in known for n in names):
        sys.exit("Unknown app. Known: " + " ".join(APPS))
    return list(dict.fromkeys(known[n.lower()] for n in names))


def read(*path):
    with open(os.path.join(*path), encoding="utf-8-sig") as f:
        return f.read()


def write(text, *path):
    os.makedirs(os.path.dirname(os.path.join(*path)), exist_ok=True)
    with open(os.path.join(*path), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def fetch(work, app):
    refs = json.loads(os.environ.get("REFS") or "{}")
    run.REPOS = [app, TOOLS, *run.REPOS]
    os.environ["REFS"] = json.dumps(
        {r: ref for r, ref in refs.items() if r not in APPS or r == app}
    )
    os.environ.pop("PICTURES", None)  # the drawn pictures' faces are not needed here
    run.fetch(work)
    for config in glob.glob(os.path.join(work, "*", ".git", "config")):
        if "AUTHORIZATION" in read(config) or "x-access-token" in read(config):
            sys.exit("A clone kept the token")
    build = os.path.join(work, app, ".github", "workflows", "build.yml")
    found = (
        re.search(r"^\s*flutter-version:.*?'(\d+\.\d+\.\d+)'", read(build), re.M)
        if os.path.isfile(build)
        else None
    )
    print(f"flutter={found.group(1) if found else FLUTTER}")


# ---- putting the app together ----------------------------------------------------------------------------------------


def made_up_settings(folder):
    """A value for every setting the app reads, so that none is missing and none is real."""
    names = {"GOOGLE_MAPS_API_KEY"}
    for root in ("lib", os.path.join(".rokct", "cache")):
        for path in glob.glob(
            os.path.join(folder, root, "**", "*.dart"), recursive=True
        ):
            names.update(
                re.findall(r"String\.fromEnvironment\(\s*'([A-Z0-9_]+)'", read(path))
            )
    values = {
        "FACEBOOK_APP_ID": "123456789012345",
        "FACEBOOK_CLIENT_TOKEN": "made-up",
        "FB_LOGIN_PROTOCOL_SCHEME": "fb123456789012345",
        "DEEP_LINK_URL": "made-up.invalid",
        "FIREBASE_API_KEY": GOOGLE_KEY,
    }
    for name in names - set(values):
        if name.endswith(("_KEY", "_SECRET", "_TOKEN", "_PASSPHRASE", "_ID")):
            values[name] = "made-up"
        elif name.endswith(("URL", "ROUTING_API")):
            values[name] = SITE.replace("https", "wss") if "WS_" in name else SITE
    return "".join(f"{k}={v}\n" for k, v in sorted(values.items()))


def made_up_google_file(package):
    """A google-services.json that Firebase accepts and that belongs to nobody."""
    return json.dumps(
        {
            "project_info": {
                "project_number": "123456789012",
                "project_id": "made-up",
                "storage_bucket": "made-up.appspot.com",
            },
            "client": [
                {
                    "client_info": {
                        "mobilesdk_app_id": "1:123456789012:android:" + "0" * 16,
                        "android_client_info": {"package_name": package},
                    },
                    "oauth_client": [],
                    "api_key": [{"current_key": GOOGLE_KEY}],
                    "services": {},
                }
            ],
            "configuration_version": "1",
        },
        indent=2,
    )


def namespace(folder):
    for name in ("build.gradle", "build.gradle.kts"):
        path = os.path.join(folder, "android", "app", name)
        if os.path.isfile(path):
            text = read(path)
            ours = re.search(r"^\s*namespace\s*[=(]?\s*['\"]([\w.]+)['\"]", text, re.M)
            app_id = re.search(
                r"^\s*applicationId\s*[=(]?\s*['\"]([\w.]+)['\"]", text, re.M
            )
            if ours:
                return ours.group(1), app_id.group(1) if app_id else ours.group(1)
    raise RuntimeError("no Android package")


def drop_strange_kotlin(folder, package):
    """core's template brings Kotlin files of another package; the release build leaves them out too."""
    base = os.path.join(folder, "android", "app", "src", "main", "kotlin")
    keep = os.path.join(base, *package.split("."))
    if os.path.isdir(keep):
        for path in glob.glob(os.path.join(base, "**", "*.kt"), recursive=True):
            if not path.startswith(keep + os.sep):
                os.unlink(path)


def tour_of(folder, app, composer):
    """The app's guided tour, or for an app without one: sign in, then its home SDK's own steps."""
    path = os.path.join("tour", "app.tour.yaml")
    if not os.path.isfile(os.path.join(folder, path)):
        sdks = [s for s in composer["sdks"] if s.get("enabled")]
        parts = [
            n
            for n in ("auth_sdk", *(s["name"] for s in sdks if s.get("home_sdk")))
            if n in {s["name"] for s in sdks}
        ]
        write(
            f"app:\n  name: {app}\ntour:\n"
            + "".join(f"  - fragment: {p.removesuffix('_sdk')}\n" for p in parts),
            folder,
            path,
        )
    return path


def compose(folder):
    """Makes an app's folder ready to be composed from the SDK copies beside it, and returns the command that does it."""
    kind = read(folder, ".rokct", "config", "app_type").strip()
    composer = os.path.join(
        PROTOCOL, "core", "utils", "flutter", "composer", f"{kind}.json"
    )
    shutil.copyfile(composer, os.path.join(folder, "composer.json"))
    return [
        sys.executable,
        os.path.join(
            PROTOCOL, "core", "skills", ".rok", "flutter", "scripts", "compose.py"
        ),
    ]


def put_together(work, app):
    """Composes the app from the SDK copies beside it. Returns its Dart package name, or None when that fails."""
    folder = os.path.join(work, app)
    if run.quiet(compose(folder), folder):
        run.say(f"RESULT {app}: not opened, its parts don't fit together")
        return None
    package, app_id = namespace(folder)
    drop_strange_kotlin(folder, package)
    write(made_up_settings(folder), folder, ".env", "production.env")
    write(made_up_google_file(app_id), folder, "android", "app", "google-services.json")
    if not run.generate(folder):
        run.say(f"RESULT {app}: not opened, its code does not generate")
        return None
    return re.search(r"^name:\s*(\w+)", read(folder, "pubspec.yaml"), re.M).group(1)


def make_steps(work, app, name):
    folder = os.path.join(work, app)
    composer = json.loads(read(folder, "composer.json"))
    script = os.path.join(work, TOOLS, "scripts", "tour", "merge_fragments.py")
    if run.quiet(
        [
            sys.executable,
            script,
            "--app-manifest",
            tour_of(folder, app, composer),
            "--composer",
            "composer.json",
            "--cache-dir",
            os.path.join(".rokct", "cache"),
            "--out-json",
            os.path.join(work, "steps.json"),
            "--out-dart",
            os.path.join("integration_test", "tour_steps.g.dart"),
        ],
        folder,
    ):
        return False
    write(
        read(HERE, "open_test.dart").replace("APP_PACKAGE", name),
        folder,
        "integration_test",
        "open_test.dart",
    )
    own_checks(folder, app)
    return True


def own_checks(folder, app):
    """What only this app can be asked: its SDKs' test/tour/APP.WHAT.phone.dart, run by open_test.dart (see phone.dart)."""
    found = {}
    for path in sorted(
        glob.glob(
            os.path.join(
                folder, ".rokct", "cache", "**", "test", "tour", f"{app}.*.phone.dart"
            ),
            recursive=True,
        )
    ):
        found[os.path.basename(path).split(".")[1]] = path
    for what, path in found.items():
        write(read(path), folder, "integration_test", f"{what}.phone.dart")
    write(read(HERE, "phone.dart"), folder, "integration_test", "phone.dart")
    write(
        "import 'phone.dart';\n"
        + "".join(f"import '{w}.phone.dart' as {w};\n" for w in found)
        + "\nconst Map<String, PhoneCheck> phoneChecks = <String, PhoneCheck>{"
        + ", ".join(f"'{w}': {w}.check" for w in found)
        + "};\n",
        folder,
        "integration_test",
        "phone_checks.g.dart",
    )


def sign_ourselves(folder):
    """A key made here and now, so that the release build can be installed. It is thrown away with the computer."""
    if run.quiet(
        [
            "keytool",
            "-genkeypair",
            "-keystore",
            "made-up.jks",
            "-storepass",
            "made-up",
            "-keypass",
            "made-up",
            "-alias",
            "upload",
            "-keyalg",
            "RSA",
            "-dname",
            "CN=made-up",
        ],
        os.path.join(folder, "android", "app"),
    ):
        return False
    write(
        "storePassword=made-up\nkeyPassword=made-up\nkeyAlias=upload\nstoreFile=made-up.jks\n",
        folder,
        "android",
        "key.properties",
    )
    return True


# Whoever reads a release that was held back sees this log only, so the server that failed is named. These are public.
SERVERS = (
    "repo.maven.apache.org",
    "repo1.maven.org",
    "dl.google.com",
    "maven.google.com",
    "plugins.gradle.org",
    "plugins-artifacts.gradle.org",
    "services.gradle.org",
    "storage.googleapis.com",
    "jitpack.io",
    "github.com",
    "pub.dev",
)
FAILED = re.compile(
    r"Could not (?:GET|HEAD) '(?P<url>[^']+)'(?:\. Received status code (?P<code>\d+))?|status code (?P<bare>429|5\d\d)"
    r"|Read timed out|Connection reset"
)


def failed_downloads(said):
    """What a build's log says of failed downloads: "" when there was none, else e.g. "repo.maven.apache.org answered 429"."""
    found = []
    for m in FAILED.finditer(said):
        code, host = (
            m["code"] or m["bare"],
            urllib.parse.urlsplit(m["url"] or "").hostname,
        )
        if code == "404":  # a file that isn't there doesn't come by asking again
            continue
        found.append(
            f"{host if host in SERVERS else 'a server'} {f'answered {code}' if code else 'gave no answer'}"
        )
    # A line that names the server says more than one that doesn't.
    named = [f for f in found if not f.startswith("a server")]
    return ", ".join(dict.fromkeys(named or found))


def build_apk(args, folder):
    """Builds, and tries again when only a download failed: Maven turns GitHub's computers away now and then.

    Returns "" when it built, else why not."""
    for wait in (60, 180, 0):
        start = len(run.LOG)
        if not run.quiet(args, folder):
            return ""
        why = failed_downloads("".join(run.LOG[start:]))
        if not why:
            return "it does not build"
        if wait:
            run.say(f"a download failed ({why}), trying again in {wait} seconds")
            time.sleep(wait)
    return f"a download failed three times: {why}"


def build(work, app, how):
    folder, out = os.path.join(work, app), os.path.join(work, "out")
    os.makedirs(out, exist_ok=True)
    run.say(f"{app}: putting it together")
    name = put_together(work, app)
    if not name:
        run.seal("".join(run.LOG))
        return 1
    for kind in how.split():
        run.say(f"{app}: building it ({kind})")
        args = [
            "flutter",
            "build",
            "apk",
            "--dart-define-from-file=.env/production.env",
            "--target-platform",
            "android-x64",
        ]
        if kind == "steps":
            ready = make_steps(work, app, name)
            args += [
                "--debug",
                "-t",
                "integration_test/open_test.dart",
                "--dart-define=TOUR_MODE=true",
            ]
        else:
            ready = sign_ourselves(folder)
            args += ["--release"]
        why = build_apk(args, folder) if ready else "it does not build"
        if why:
            run.say(f"RESULT {app}: not opened, {why} ({kind})")
            run.seal("".join(run.LOG))
            return 1
        shutil.move(
            os.path.join(folder, "build", "app", "outputs", "flutter-apk", APK[kind]),
            os.path.join(work, f"{kind}.apk"),
        )
    # Gradle stays around with gigabytes that the emulator needs.
    subprocess.run(["pkill", "-f", "GradleDaemon|KotlinCompileDaemon"], check=False)
    return 0


# ---- opening it ------------------------------------------------------------------------------------------------------


def known(app):
    """What is wrong today and stands on the queue: the start of a line of open_app.py -> where."""
    return json.loads(read(HERE, "known.json")).get(app, {})


def judge(lines, waits):
    """New faults, faults that wait on the queue, and lines of known.json that are out of date."""
    wrong = [line[6:] for line in lines if line.startswith("WRONG ")]
    new = [w for w in wrong if not any(w.startswith(k) for k in waits)]
    return (
        new,
        [w for w in wrong if w not in new],
        [
            k
            for k, why in waits.items()
            if not why.startswith("now and then")
            and not any(w.startswith(k) for w in wrong)
        ],
    )


def not_yet_allowed(folder):
    """What Android still has to ask the person when the app's own checks run: "// Not yet allowed: android.permission.X" in them."""
    return sorted(
        {
            p
            for path in glob.glob(
                os.path.join(folder, "integration_test", "*.phone.dart")
            )
            for p in re.findall(r"^// Not yet allowed: ([\w.]+)$", read(path), re.M)
        }
    )


def open_all(work, app):
    out, lines, said, broke = os.path.join(work, "out"), [], [], False
    kinds = [k for k in APK if os.path.isfile(os.path.join(work, f"{k}.apk"))]
    for kind in kinds:
        folder = os.path.join(out, kind)
        done = subprocess.run(
            [
                sys.executable,
                os.path.join(HERE, "open_app.py"),
                os.path.join(work, f"{kind}.apk"),
                "--out",
                folder,
                *(
                    [
                        "--steps",
                        *(
                            f"--not-yet={p}"
                            for p in not_yet_allowed(os.path.join(work, app))
                        ),
                    ]
                    if kind == "steps"
                    else []
                ),
            ],
            capture_output=True,
            text=True,
        )
        broke |= done.returncode not in (0, 1)
        for line in done.stdout.splitlines():
            line = (
                line.replace("WRONG ", f"WRONG {kind}, ", 1)
                if line.startswith("WRONG ")
                else f"{kind}: {line}"
            )
            lines.append(line)
            run.say(f"{app} {line}")
        said.append(done.stderr)
    # A release waits for a known fault too: people would meet it.
    new, waiting, gone = judge(
        lines, {} if os.environ.get("STRICT") == "release" else known(app)
    )
    if new or not broke:
        write(
            "", work, "answered"
        )  # the workflow gives an app without an answer a second emulator
    # The pictures and logs are private like the code they come from.
    if os.environ.get("PICTURES") == "1":
        seal_pictures(app, out)
    if new or broke:
        for path in sorted(glob.glob(os.path.join(out, "*", "*.log"))):
            said.append(
                f"\n=== {os.path.basename(path)}\n"
                + "\n".join(what_matters(read(path)))
            )
        run.seal("\n".join(lines + said))
    for line in gone:
        run.say(f"{app}: mended, take it out of known.json: {line}")
    if broke and not new:
        run.say(f"{app}: the emulator broke, this says nothing about the app")
        return 3
    run.say(
        f"RESULT {app}: {'does not open as it should' if new else 'opens'}, {len(new)} wrong, {len(waiting)} waiting on the queue"
    )
    return 1 if new or (gone and os.environ.get("STRICT") == "1") else 0


def what_matters(log):
    """The app's own lines and every crash: the rest of a phone's log is Android talking to itself."""
    lines = log.splitlines()
    crash = (
        lines.index("--- crash log ---") if "--- crash log ---" in lines else len(lines)
    )
    mine = [
        line
        for line in lines[:crash]
        if re.search(
            r"\b(flutter|APPTEST|AndroidRuntime|DEBUG)\s*(\(\s*\d+\))?:| [EF] ", line
        )
    ]
    return mine[-1500:] + lines[crash:]


def seal_pictures(app, out):
    folder = os.path.join(out, "build", "render")
    os.makedirs(folder, exist_ok=True)
    for path in glob.glob(os.path.join(out, "*", "*.png")):
        shutil.copyfile(
            path,
            os.path.join(
                folder,
                f"{os.path.basename(os.path.dirname(path))}-{os.path.basename(path)}",
            ),
        )
    run.seal_pictures(app, out)


def main():
    what, *rest = sys.argv[1:]
    if what == "plan":
        print(json.dumps(plan(rest[0])))
        return 0
    work = os.path.abspath(rest[0])
    if what == "fetch":
        fetch(work, rest[1])
        return 0
    return build(work, rest[1], rest[2]) if what == "build" else open_all(work, rest[1])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        # A traceback could quote a private file; the kind of error can't.
        sys.exit(f"The test run itself broke: {type(e).__name__}")
