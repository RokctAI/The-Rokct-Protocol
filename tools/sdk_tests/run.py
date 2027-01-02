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
"""Runs one SDK's Flutter tests on a GitHub runner of this public repo.

The SDK repos are private and this repo's logs are public, so this script is
the only thing that prints. It prints step names, pass and fail counts, and
nothing any tool wrote. What failed, and why, goes to stdout only as a sealed
block (OpenSSL CMS, AES-256) that only the holder of the private key made by
ask.py can open. Without a certificate in SEAL_CERT the details are dropped.
Pictures that render tests draw (PICTURES=1) go out the same way.

  run.py plan  SDKS            -> JSON list for the job matrix
  run.py fetch WORK            -> clones the SDK repos (GH_TOKEN, REFS)
  run.py test  SDK WORK [ARGS] -> builds the generated code, runs the tests
"""

import base64
import io
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
import zlib

# SDK name -> its folder: the repo, then the path in it.
SDKS = {
    "agent": "agent/agent",
    "fav": "agent/fav",
    "lms": "agent/lms",
    "radio": "agent/radio",
    "replay": "agent/replay",
    "subscriptions": "agent/subscriptions",
    "base": "core/base",
    "comms": "core/comms",
    "launch": "core/launch",
    "telemetry": "core/telemetry",
    "corporate": "corporate/corporate",
    "polaris": "corporate/polaris",
    "revenue": "corporate/revenue",
    "vehicle": "corporate/vehicle",
    "depot": "hardware/depot",
    "hosting": "hardware/hosting",
    "desktop": "hardware/desktop",
    "hardware": "hardware/hardware",
    "hms": "hardware/hms",
    "pitch": "hardware/pitch",
    "telephony": "hardware/telephony",
    "auth": "Users/auth",
    "onboarding": "Users/onboarding",
    "users": "Users/users",
    "betassist": "commerce/betassist",
    "booking": "commerce/booking",
    "forex": "commerce/forex",
    "kitchen": "commerce/kitchen",
    "loyalty": "commerce/loyalty",
    "marketplace": "commerce/marketplace",
    "merchants": "commerce/merchants",
    "orders": "commerce/orders",
    "products": "commerce/products",
    "promotions": "commerce/promotions",
    "erp": "pay/erp",
    "hrms": "pay/hrms",
    "payments": "pay/payments",
    "wallet": "pay/wallet",
    "calc": "productivity/calc",
    "crm": "productivity/crm",
    "processing": "productivity/processing",
    "productivity": "productivity/productivity",
    "projects": "productivity/projects",
    "support": "productivity/support",
    "delivery": "zones/delivery",
    "map": "zones/map",
    "weather": "zones/weather",
    "zones": "zones/zones",
}
REPOS = sorted({folder.split("/")[0] for folder in SDKS.values()})
# The app repos that have a release, then the two that will get one. A new app: add its repo here.
APPS = (
    "sticks",
    "paas_customer",
    "paas_driver",
    "paas_manager",
    "polaris",
    "radio",
    "supacharge",
    "minilauncher",
    "pitchassist",
    "BetAssist",
)
SEALED_MAX = 400_000  # bytes of detail kept, before compression
PICTURES_MAX = 12_000_000  # bytes of pictures sent back
# What the render tests ask for before they draw. The faces are the public ones in RokctAI/sticks.
PICTURE_FLAGS = ("RENDER_BUILT", "RENDER_PROPOSAL")
FACES = ("sticks", "test/render/fonts")
WIDTH = 4000  # characters of sealed text to a log line
LOG = []  # everything the tools wrote; never printed


def say(text):
    print(text, flush=True)


def quiet(cmd, cwd, env=None):
    """Runs cmd, keeps its output for the sealed block, returns the exit code."""
    # On Windows flutter and dart are .bat files, which only their full name starts.
    program = shutil.which(cmd[0]) or cmd[0]
    done = subprocess.run(
        [program, *cmd[1:]],
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    LOG.append(
        f"\n$ {' '.join(cmd)}  (exit {done.returncode})\n"
        + done.stdout.decode("utf-8", "replace")
    )
    return done.returncode


def plan(wanted):
    names = (
        sorted(SDKS) if wanted.strip() == "all" else wanted.replace(",", " ").split()
    )
    unknown = [n for n in names if n not in SDKS]
    if unknown or not names:
        sys.exit("Unknown SDK. Known: " + " ".join(sorted(SDKS)))
    say(json.dumps(list(dict.fromkeys(names))))


def git(folder, env, *steps):
    return all(quiet(["git", *step], folder, env) == 0 for step in steps)


def fetch_merged(folder, url, ref, env):
    """Today's main with a pull request merged in. GitHub keeps such a merge itself, but often one onto an older main."""
    head = ref[: -len("merge")] + "head"
    # The whole history without its files, so that git knows where the two parted. The files come when they are needed.
    return git(
        folder,
        env,
        ["init", "-q"],
        ["remote", "add", "origin", url],
        [
            "fetch",
            "-q",
            "--filter=blob:none",
            "origin",
            "+refs/heads/main:refs/remotes/origin/main",
            f"+{head}:refs/remotes/origin/pr",
        ],
        ["checkout", "-q", "--detach", "origin/main"],
        [
            "-c",
            "user.name=tests",
            "-c",
            "user.email=tests@localhost",
            "merge",
            "-q",
            "--no-edit",
            "origin/pr",
        ],
    )


def fetch(work):
    refs = json.loads(os.environ.get("REFS") or "{}")
    token = os.environ["GH_TOKEN"]
    basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    env = dict(
        os.environ,
        GIT_CONFIG_COUNT="1",
        GIT_TERMINAL_PROMPT="0",
        GIT_CONFIG_KEY_0="http.https://github.com/.extraheader",
        GIT_CONFIG_VALUE_0=f"AUTHORIZATION: basic {basic}",
    )
    unknown = (
        set(refs) - set(REPOS) - set(APPS)
    )  # an app's branch is for the look whether every app fits (server.py)
    if unknown:
        sys.exit("refs names a repo this run does not use. Known: " + " ".join(REPOS))
    if any(
        not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]*", str(ref))
        for ref in refs.values()
    ):
        sys.exit("refs holds a name that is not a branch or a commit")
    for repo in REPOS:
        folder = os.path.join(work, repo)
        os.makedirs(folder)
        url = f"https://github.com/RokctAI/{repo}"
        ref = refs.get(repo, "main")
        if re.fullmatch(r"refs/pull/\d+/merge", ref):
            if not fetch_merged(folder, url, ref, env):
                sys.exit(f"Could not fetch {repo} at {ref}, or it clashes with main")
        elif not git(
            folder,
            env,
            ["init", "-q"],
            ["fetch", "-q", "--depth", "1", url, ref],
            ["checkout", "-q", "FETCH_HEAD"],
        ):
            sys.exit(f"Could not fetch {repo} at {ref}")
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=folder, capture_output=True, text=True
        ).stdout.strip()
        say(f"{repo}: {ref} at {head[:12]}")
    if os.environ.get("PICTURES"):
        folder = os.path.join(work, FACES[0])
        if quiet(
            [
                "git",
                "clone",
                "-q",
                "--depth",
                "1",
                f"https://github.com/RokctAI/{FACES[0]}",
                folder,
            ],
            work,
            env,
        ):
            sys.exit("Could not fetch the faces the pictures use")
    # Some pubspecs write this folder's name in lower case (Windows takes either).
    if not os.path.exists(os.path.join(work, "users")):
        os.symlink("Users", os.path.join(work, "users"))


def pubspec(folder):
    with open(os.path.join(folder, "pubspec.yaml"), encoding="utf-8-sig") as f:
        return f.read()


def needs(folder, seen):
    """The SDKs this one is built on, each after the ones it needs itself."""
    out = []
    for rel in re.findall(r"^\s+path: (\.\./\.\./\.\./\S+)", pubspec(folder), re.M):
        other = os.path.realpath(os.path.join(folder, rel))
        if other not in seen and os.path.isfile(os.path.join(other, "pubspec.yaml")):
            seen.add(other)
            out += needs(other, seen) + [other]
    return out


def generate(folder):
    if quiet(["flutter", "pub", "get"], folder):
        return False
    if not re.search(r"^  build_runner:", pubspec(folder), re.M):
        return True
    build = ["dart", "run", "build_runner", "build", "--delete-conflicting-outputs"]
    # Some packages ship a native build hook, which only the JIT build accepts.
    return quiet(build, folder) == 0 or quiet([*build, "--force-jit"], folder) == 0


def add_words(base, folders):
    """Puts the SDKs' manifest tr_keys into base_sdk's TrKeys, as an app's composer does.

    Without it an SDK that reads its own words through TrKeys does not compile
    on its own. A name base_sdk already has keeps base_sdk's value.
    """
    path = os.path.join(base, "lib", "src", "services", "tr_keys.dart")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    # Added to the block, not in place of it: base_sdk reads some of its lines.
    taken = set(re.findall(r"static const String (\w+)\s*=", text))
    words = {}
    for folder in folders:
        manifest = os.path.join(folder, "manifest.json")
        if not os.path.isfile(manifest):
            continue
        with open(manifest, encoding="utf-8-sig") as f:
            data = json.load(f)
        # A block under app_type is one kind of app's; a test covers them all.
        for part in [data, *(data.get("app_type") or {}).values()]:
            if isinstance(part, dict):
                words.update(part.get("tr_keys") or {})
    lines = []
    for name, value in sorted(words.items()):
        if name not in taken:
            value = value.replace("\\", "\\\\").replace("'", "\\'")
            lines.append(f"  static const String {name} = '{value}';\n")
    start = "// @sdk-tr-keys-start\n"
    text = text.replace(start, start + "".join(lines), 1)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def read_results(path):
    """Counts and failures from flutter's JSON reporter file."""
    names, errors, counts, failures = (
        {},
        {},
        {"passed": 0, "failed": 0, "skipped": 0},
        [],
    )
    finished = False
    if not os.path.isfile(path):
        return counts, failures, finished
    suites = {}
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            kind = e.get("type") if isinstance(e, dict) else None
            if kind == "suite":
                suites[e["suite"]["id"]] = e["suite"].get("path") or ""
            elif kind == "testStart":
                t = e["test"]
                names[t["id"]] = f"{suites.get(t.get('suiteID'), '')}: {t['name']}"
            elif kind in ("error", "print"):
                text = (
                    f"{e.get('error', '')}\n{e.get('stackTrace', '')}"
                    if kind == "error"
                    else e.get("message", "")
                )
                errors.setdefault(e.get("testID"), []).append(text)
            elif kind == "testDone":
                bad = e.get("result") != "success"
                if e.get("hidden") and not bad:
                    continue
                key = "failed" if bad else "skipped" if e.get("skipped") else "passed"
                counts[key] += 1
                if bad:
                    text = "\n".join(errors.get(e["testID"], []))
                    failures.append(
                        f"FAILED {names.get(e['testID'], '?')}\n{text[:6000]}"
                    )
            elif kind == "done":
                finished = e.get("success") is not None
    return counts, failures, finished


def seal(text):
    cert = (os.environ.get("SEAL_CERT") or "").strip()
    if not cert:
        say(
            "No certificate was given, so the details are dropped. Use tools/sdk_tests/ask.py."
        )
        return
    raw = text.encode()
    if len(raw) > SEALED_MAX:
        raw = raw[: SEALED_MAX // 2] + b"\n\n... cut ...\n\n" + raw[-SEALED_MAX // 2 :]
    send(raw, "SEALED")


def seal_pictures(sdk, folder, word=""):
    """Sends back every PNG the tests drew under build/render, or those with word in their name."""
    found = sorted(
        os.path.join(at, name)
        for at, _, names in os.walk(os.path.join(folder, "build", "render"))
        for name in names
        if name.endswith(".png") and word in name
    )
    say(f"{sdk}: {len(found)} pictures drawn")
    if sum(map(os.path.getsize, found)) > PICTURES_MAX:
        say(
            "They are too big to send back. Ask for fewer test files, or for those with a word in their name (--pictures WORD)."
        )
    elif found and (os.environ.get("SEAL_CERT") or "").strip():
        box = io.BytesIO()
        with zipfile.ZipFile(box, "w") as z:
            for path in found:
                z.write(path, os.path.basename(path))
        send(box.getvalue(), "PICTURES")


def send(raw, word):
    """Prints raw sealed for the certificate, each line led by word."""
    cert = os.environ["SEAL_CERT"].strip()
    cert_file = os.path.join(os.environ.get("RUNNER_TEMP", "/tmp"), "seal.pem")
    with open(cert_file, "wb") as f:
        f.write(base64.b64decode(cert))
    done = subprocess.run(
        [
            "openssl",
            "cms",
            "-encrypt",
            "-binary",
            "-aes256",
            "-outform",
            "DER",
            cert_file,
        ],
        input=zlib.compress(raw, 9),
        capture_output=True,
    )
    if done.returncode:
        say("The certificate could not be used, so the details are dropped.")
        return
    body = base64.b64encode(done.stdout).decode()
    say(f"{word}-BEGIN")
    for i in range(0, len(body), WIDTH):
        say(f"{word} " + body[i : i + WIDTH])
    say(f"{word}-END")


def test(sdk, work, args):
    folder = os.path.join(work, SDKS[sdk], "dart")
    say(f"{sdk}: building the generated code")
    others = needs(folder, {os.path.realpath(folder)})
    if sdk != "base":
        add_words(os.path.join(work, "core", "base", "dart"), [folder, *others])
    for other in others:
        name = os.path.basename(os.path.dirname(other))
        if not generate(other):
            say(f"RESULT {sdk}: not run, {name} did not build")
            seal("".join(LOG))
            return 1
        say(f"{sdk}: {name} built")
    manifest = os.path.join(folder, "manifest.json")
    tables = False
    if os.path.isfile(manifest):
        with open(manifest, encoding="utf-8-sig") as f:
            tables = bool((json.load(f).get("database") or {}).get("tables"))
    if tables and sdk != "base":
        # The SDK's own tables go into a copy of base_sdk, as an app does it.
        script = os.path.join(work, "core", "scripts", "sdk_test_database.py")
        if quiet([sys.executable, script, folder], work):
            say(f"RESULT {sdk}: not run, its tables did not build")
            seal("".join(LOG))
            return 1
    if not generate(folder):
        say(f"RESULT {sdk}: not run, it did not build")
        seal("".join(LOG))
        return 1
    if not os.path.isdir(os.path.join(folder, "test")):
        say(f"RESULT {sdk}: builds, and has no tests")
        return 0
    say(f"{sdk}: running the tests")
    results = os.path.join(os.environ.get("RUNNER_TEMP", "/tmp"), "results.json")
    LOG.clear()
    env = dict(os.environ)
    pictures = env.get("PICTURES")  # "1" for all, or a word in their names
    if pictures:
        env.update(
            {flag: "1" for flag in PICTURE_FLAGS},
            RENDER_FONT_DIR=os.path.join(work, *FACES),
        )
    if env.get("ZONE"):  # a phone in this time zone; GitHub's computers keep UTC
        env["TZ"] = env["ZONE"]
    code = quiet(
        ["flutter", "test", "--file-reporter", f"json:{results}", *args], folder, env
    )
    if pictures:
        seal_pictures(sdk, folder, "" if pictures == "1" else pictures)
    counts, failures, finished = read_results(results)
    say(
        f"RESULT {sdk}: {counts['passed']} passed, {counts['failed']} failed, {counts['skipped']} skipped"
    )
    if code == 0 and finished and not counts["failed"]:
        return 0
    seal("\n\n".join(failures) or "".join(LOG)[-60000:])
    return 1


def main():
    what, *rest = sys.argv[1:]
    if what == "plan":
        plan(rest[0])
        return 0
    if what == "fetch":
        fetch(os.path.abspath(rest[0]))
        return 0
    return test(rest[0], os.path.abspath(rest[1]), rest[2:])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        # A traceback could quote a private file; the kind of error can't.
        sys.exit(f"The test run itself broke: {type(e).__name__}")
