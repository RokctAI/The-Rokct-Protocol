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
"""Uses a website in a real browser as a visitor does, on a GitHub runner of this public repo.

The site is built the way its server builds it, from its public repo, and talks to a made-up platform (hub.mjs), so no
live site, account or payment is touched. With SDK branches in REFS their code replaces the site's copy first
(with_sdks.py); that code is private, so then the details go out sealed like the other tests' (../sdk_tests/run.py).

  sites.py plan  SITES              -> JSON list for the job matrix
  sites.py fetch WORK SITE          -> clones the site, and the SDK repos named in REFS (GH_TOKEN, REFS)
  sites.py test  WORK SITE SIZE     -> builds the site, starts it, runs its test
"""

import json
import os
import re
import secrets
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, os.pardir, "sdk_tests")]
import run  # noqa: E402
import server as server_tests  # noqa: E402
import with_sdks  # noqa: E402

# What can be asked for: the website's repo, its test here, and whether it talks to the real server (of core, with two
# made-up businesses) instead of the made-up platform. That one needs every SDK repo, so a website's own checks leave it out.
SITES = {"sticks-web": ("sticks-web", "usesticks", False), "sticks-web-business": ("sticks-web", "business", True),
         "supacharge-web": ("supacharge-web", "supacharge", True), "supacharge-web-open": ("supacharge-web", "supacharge", True),
         "polaris-web": ("polaris-web", "polaris", False), "polaris-web-open": ("polaris-web", "polaris", False)}
# The real server beside a site, when it isn't core's bakery and cafe; and the address the site knows it by.
SERVERS = {"supacharge-web": "school_server.py", "supacharge-web-open": "school_server.py"}
BASE_URLS = {name: "https://supacharge.usesticks.com" for name in SERVERS}
# Until opening day the site says "Opening soon"; with -open its doors are opened first, to try what comes after that day.
OPENED = {"supacharge-web-open": ("components/custom/landing/lms-opening-soon.ts", "OPENING_SOON: boolean = true", "OPENING_SOON: boolean = false")}
# Built into the site for one of them: Polaris with a made-up lender and registration number, as it is once it may lend.
BUILT_WITH = {"polaris-web-open": {"NEXT_PUBLIC_LENDER_COMPANY": "Made Lender (Pty) Ltd", "NEXT_PUBLIC_LENDER_NCR": "NCRCP00000"}}
# A website whose test stands with its SDK: the file in the site's copy of it. It starts the site itself, with what it needs.
OWN = {"hosting": ".rokct/cache/hosting/tests/site_visits.mjs"}
SITES.update({name: (name, "", False) for name in OWN})
# The chat on each website, against the real server. A site whose copy of the base SDK has no chat yet is left alone.
CHATS = ("sticks-web", "hosting", "polaris-web", "supacharge-web")
CHAT = ".rokct/cache/base/templates/app/site-chat/route.ts"
SITES.update({f"{name}-chat": (name, "chat", True) for name in CHATS})
run.REPOS = sorted({*run.REPOS, "control"})  # the app tests don't use it; a website's platform pages come from it
SIZES = ("phone", "computer")
SITE, HUB = "http://localhost:3000", "http://127.0.0.1:8899"


def refs():
    return json.loads(os.environ.get("REFS") or "{}")


def plan(wanted):
    # What comes after a site's opening day is asked for by name.
    names = [n for n in SITES if n not in OPENED] if wanted.strip() == "all" else wanted.replace(",", " ").split()
    if not names or set(names) - set(SITES):
        sys.exit("Unknown website. Known: " + " ".join(SITES))
    return [{"site": n, "size": s} for n in names for s in SIZES]


def fetch(work, asked):
    site, _, real = SITES[asked]
    known = set(run.REPOS) | set(server_tests.REPOS)
    others = sorted((set(refs()) | (set(server_tests.REPOS) if real else set())) - {site})
    if set(others) - known:
        sys.exit("refs names a repo no website uses. Known: " + " ".join(sorted(known)))
    run.REPOS = [site] + [r for r in others if r in known]
    os.environ["REFS"] = json.dumps({r: ref for r, ref in refs().items() if r in run.REPOS})
    run.fetch(work)


def wait_for(url, seconds):
    end = time.time() + seconds
    while time.time() < end:
        try:
            return urllib.request.urlopen(url, timeout=5).status
        except OSError:
            time.sleep(0.5)
    return None


def open_doors(asked, folder):
    """Turns the page's own switch, in the throw-away build; a site without one is open already."""
    path, shut, opened = OPENED[asked]
    path = os.path.join(folder, path)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            said = f.read()
        if shut in said:
            with open(path, "w", encoding="utf-8") as f:
                f.write(said.replace(shut, opened))


def server_parts(work, asked, env, log):
    """The real server with two made-up businesses, on the port the made-up platform would have."""
    if run.quiet([sys.executable, os.path.join(HERE, os.pardir, "sdk_tests", "server.py"), "needs", work], work):
        raise SystemExit("the server's own packages didn't install")
    env = dict(env, PULSAR_SDK_ROOT=work, PULSAR_PLUGINS_ROOT=os.path.join(work, "plugins"))
    own = SERVERS.get(asked)
    script = os.path.join(HERE, own) if own else os.path.join(work, "core", "pulsar", "tests", "site_server.py")
    return subprocess.Popen([sys.executable, script, env["HUB_PORT"]],
                            env=env, stdout=log, stderr=log)


def first_paper(work):
    """One page printed the way the server prints a quote, before anybody visits. On a fresh computer the browser that
    prints is read from a cold disk the first time: half a second as a rule, 6 to more than 30 seconds now and then,
    and the site stops waiting after 30. The live server has printed before. Gives the seconds it took."""
    start = time.time()
    subprocess.run([sys.executable, "-c", "from pulsar import print_pdf; print_pdf.get_pdf('<p>made up</p>', timeout=170)"],
                   env=dict(os.environ, PYTHONPATH=os.path.join(work, "core", "pulsar")), capture_output=True, timeout=180, check=False)
    return time.time() - start


def test(work, asked, size):
    site, visits, real = SITES[asked]
    folder, out = os.path.join(work, site), os.path.join(work, "out")
    os.makedirs(out, exist_ok=True)
    sdks = [r for r in refs() if r in run.REPOS or r in server_tests.REPOS]
    if sdks:
        run.say("From the branches: " + ", ".join(with_sdks.put(folder, work, sdks)))
    if asked in OWN and not os.path.exists(os.path.join(folder, OWN[asked])):
        run.say(f"RESULT {asked}-{size}: the site has no test of its own yet")
        return 0
    if visits == "chat" and not os.path.exists(os.path.join(folder, CHAT)):
        run.say(f"RESULT {asked}-{size}: the site has no chat yet")
        return 0
    os.environ.update(BUILT_WITH.get(asked, {}), LENDER=BUILT_WITH.get(asked, {}).get("NEXT_PUBLIC_LENDER_COMPANY", ""))
    for cmd in (["npm", "ci", "--no-audit", "--no-fund"], ["bash", "scripts/compose.sh"], ["npm", "run", "build"]):
        if run.quiet(cmd, folder):
            run.say(f"RESULT {asked}-{size}: the site doesn't build ({' '.join(cmd[:3])})")
            log = "".join(run.LOG)[-60000:]
            run.seal(log) if sdks or real else run.say(log[-6000:])
            return 1
        if cmd[0] == "bash" and asked in OPENED:
            open_doors(asked, folder)
    env = dict(os.environ, SITE=SITE, HUB=HUB, HUB_PORT=HUB.rsplit(":", 1)[-1], OUT=out, SIZE=size, SITE_FOLDER=folder, SITE_SDKS=" ".join(with_sdks.names(folder)),
               DOORS="open" if asked in OPENED else "")
    env.pop("SEAL_CERT", None)
    shown = [d for d in (os.path.join(work, r, ".rokct", "site_pictures") for r in sdks) if os.path.isdir(d)]
    if shown and os.environ.get("PICTURES"):
        env["SHOW"] = shown[0]
    if asked in OWN:
        open(os.path.join(out, "site.log"), "a", encoding="utf-8").close()
        done = subprocess.run(["node", os.path.join(folder, OWN[asked])], env=dict(env, FOLDER=folder), capture_output=True, text=True, timeout=900)
        return answer(asked, size, done, out, bool(sdks))
    server = dict(env, AUTH_SECRET=secrets.token_hex(32), AUTH_TRUST_HOST="true", AUTH_URL=SITE, TEST_HUB=HUB,
                  ROKCT_ADMIN_API_KEY="k", ROKCT_ADMIN_API_SECRET="s", ROKCT_BASE_URL=BASE_URLS.get(asked, "https://platform.usesticks.com"),
                  NODE_OPTIONS="--import " + os.path.join(HERE, "to_hub.mjs"))
    if visits == "chat":  # as our server starts them: the inside way, on which the server believes who the visitor is
        env["WEBSITE"] = site
        server.update(SITE_CHAT_URL="https://platform.usesticks.com", ROKCT_INNER_ORIGIN=HUB, ROKCT_INNER_HOSTS="platform.usesticks.com", STUDIO_BANK_ACCOUNT="1234567890")
        if site != "sticks-web":
            server.pop("ROKCT_BASE_URL")
    with open(os.path.join(out, "site.log"), "w", encoding="utf-8") as log:
        up = [server_parts(work, asked, env, log) if real else subprocess.Popen(["node", os.path.join(HERE, "hub.mjs")], env=env, stdout=log, stderr=log),
              subprocess.Popen(["node", "node_modules/next/dist/bin/next", "start", "-p", "3000"], cwd=folder, env=server, stdout=log, stderr=log)]
        try:
            if not wait_for(SITE + ("/" if visits == "chat" else "/robots.txt"), 60) or (real and not wait_for(HUB + "/__mails", 120)):
                run.say(f"RESULT {asked}-{size}: the site didn't start")
                log.flush()
                with open(log.name, encoding="utf-8") as said:
                    run.seal(said.read()[-60000:])
                return 1
            if real:
                run.say("The first paper took %.0f seconds to print" % first_paper(work))
            done = subprocess.run(["node", os.path.join(HERE, visits + ".mjs")], env=env, capture_output=True, text=True, timeout=1500)
        finally:
            for p in up:
                p.terminate()
    return answer(asked, size, done, out, bool(sdks or real))


def answer(asked, size, done, out, private):
    """Prints what the test said: all of it when the site was built from its public repo alone, else names and counts."""
    # A line is "word name  what the page showed": the name is ours, the rest is the page's.
    lines = done.stdout.splitlines()
    for line in lines:
        if re.match(r"(FAIL|known|FIXED) ", line):
            run.say(re.match(r"\w+ +.*?(?=  |$)", line)[0] if private else line)
    if private and done.returncode:
        with open(os.path.join(out, "site.log"), encoding="utf-8") as said:
            run.seal(done.stdout + done.stderr + "\n--- the site and the server ---\n" + said.read()[-60000:])
    if done.stderr and not private:
        run.say(done.stderr[-4000:])
    pictures = os.environ.get("PICTURES") or ""  # "1" for all, or a word in their names
    if pictures:
        run.seal_pictures(f"{asked}-{size}", out, "" if pictures == "1" else pictures)
    said = [line for line in lines if line.startswith("RESULT ")]
    run.say(f"RESULT {asked}-{size}: {said[-1][7:] if said else 'the test stopped half way'}")
    return done.returncode


if __name__ == "__main__":
    what, rest = sys.argv[1], sys.argv[2:]
    if what == "plan":
        print(json.dumps(plan(rest[0])))
    elif what == "fetch":
        fetch(*rest)
    else:
        sys.exit(test(*rest))
