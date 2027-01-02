# Test a change before it is merged

The SDK repos (agent, core, pay, corporate, Users, commerce, hardware, productivity, zones) are private,
and their own test jobs do not run. Their Flutter tests run here instead, on this public repo's
runners. No Flutter on your own computer is needed.

```bash
python3 tools/sdk_tests/ask.py comms agent --ref core=my-branch --ref agent=my-branch
```

- Name every SDK the change touches, and the SDKs that use what it changes.
- `--ref REPO=BRANCH` tests a branch. Repos you don't name are tested at main. Push the branch first.
- `--ref REPO=refs/pull/NUMBER/merge` tests a pull request as it will be: today's main with it merged in.
- `--test test/one_press_test.dart` runs one file, for one SDK. That file's name, the SDK names and the
  branch names are the only words of yours the public log shows.
- The answer is one line per SDK: passed, failed, skipped. What failed and why is saved in
  `~/.sdk_tests/` on your computer, and the command prints where.
- `--pictures` also brings back the PNGs that render tests draw (`build/render/**`), to `~/.sdk_tests/` (`--pictures WORD`: only those with that
  word in their name, when there are too many for one go). It turns on
  `RENDER_BUILT` and `RENDER_PROPOSAL` and gives the tests the app's real faces in `RENDER_FONT_DIR`. Name the render
  test with `--test`, then frame each PNG with shared-workflows `scripts/render/render.py frame`.
- `--windows` runs on a real Windows computer (GitHub's) with a screen, a mouse and browsers, not on Linux. For code that
  only Windows runs, such as `agent/dart/test/windows_hands_real_test.dart`; name the test with `--test`.
- `--native agent` builds the Android code an SDK gives the apps (`<sdk>/dart/templates/android`) with the tests in
  `<sdk>/dart/test/native/android`, and runs them on three emulators, Android 11, 14 and 16 (`--pictures` brings back what a test puts in `/data/local/tmp/pictures`). For what only a phone does: sound,
  services, the web view, speech to text. Name no other SDK with it. What the tests note down comes back in the details.
- `--zone Africa/Johannesburg` runs the tests as a phone in that time zone. GitHub's computers keep UTC, the server's clock,
  so a time read in the wrong zone passes there and is two hours out in Musina. Use it when a change shows, sorts or enters
  a time, and once more with a zone that has summer time (`America/New_York`).
  The nightly run uses `Africa/Johannesburg`.
- `--tool-ref BRANCH` tries a change to this tool from a branch of this repo.
- It waits nine minutes at most. Pick a longer run up again with `ask.py --read RUN_ID`.

When: before any Dart change is merged. Attach the result lines to the PR's Artifacts tab.

## The server and the websites

```bash
python3 tools/sdk_tests/ask.py --server pay core --ref pay=my-branch
```

- Name whole repos: agent, commerce, control, core, corporate, designer, hardware, pay, plugins, productivity, Users, zones,
  or `all`. It runs every `<sdk>/pulsar/*tests` and every `<sdk>/nextjs/tests` in them, each in processes of its own.
- `--test wallet` runs only the test files whose path holds that word.
- `--pictures` also brings back the PNGs that the tests write into the folder `RENDER_DIR` names, such as an invoice as a picture
  (pay `erp/pulsar/ported_tests/test_print_picture.py`).
- The old `frappe/` trees are left out: their tests check code that is no longer in use.
- A folder with test files in which no test runs counts as a failure.

When: before a change to `pulsar/` or `nextjs/` is merged, for its repo and the repos that use what it changes (a change in
core `pulsar/` is used by all of them).

## Does the server know every call?

Every run above also looks whether the server has each call that an app or website names (`calls` in the answer): a button
without an answer does nothing, and its page stays empty. `verify_pr.sh` in RokctAI/shared-workflows asks the same before
every merge. To ask only that:

```bash
python3 tools/sdk_tests/ask.py --calls --ref pay=my-branch
```

When GitHub's line is long the command stops after nine minutes with "Still running". Ask the same again, on the same
computer, and it goes on with the run it already started (`verify_pr.sh` too: "Run again" costs nothing). A push asks anew.

The tool is `.rokct/tools/missing_calls.py` in the agent repo. Beside it stands the list of old misses, each under its queue
item. That list only gets shorter. When it fails: merge the server part first, or take the button out.

## Do two SDKs of one app use the same name?

The same look answers `names` too. An app's main.dart sees all its SDKs at once, so when two of them make, say, a `PolicyPage`,
the app stops building while the tests of both SDKs pass (21 December 2026, Polaris and Minilauncher). `same_names.py` reads the
code of every app's SDKs and names such a pair before the merge. When it fails: give the newer one another name.

## Can every app still be put together?

The same look answers `apps`. Each app repo keeps its own copies of some of the SDKs' native files, and the composer stops when
one of them is older than the SDK's, so a new line in core's `MainActivity.kt` can keep six apps from being released
(24 December 2026). `../app_tests/fits.py` composes every app with the branches you named, without building it. When it fails,
the details say per app which file and what to do: make a branch in each app, ask again with it, and merge the apps' branches
right after the SDK's:

```bash
python3 tools/sdk_tests/ask.py --calls --ref core=my-branch --ref polaris=my-branch --ref radio=my-branch
```

## A website in a real browser

```bash
python3 tools/sdk_tests/ask.py --site sticks-web --ref agent=my-branch --pictures
```

Signs up, pays, signs in and out and follows every link, on a phone and on a computer, against a made-up platform. When: before
a change to a page of usesticks.com, its sign-in or its sign-up is merged. More: `tools/site_tests/README.md`.

## A phone app, opened

```bash
python3 tools/sdk_tests/ask.py --app paas_driver --ref zones=my-branch --pictures
```

Builds the app, opens it on an emulator, signs in with made-up data and walks its first pages. When: before an app is released,
and after a change to how an app starts. More: `tools/app_tests/README.md`.

## Every night

`nightly-tests.yml` runs all of it on main. Read what the last night said with `python3 tools/sdk_tests/ask.py --nightly`: one
line for each part that failed. Run that part again with `ask.py` to read why, fix it, and don't leave it red: a test that
fails for weeks guards nothing.

How it runs is no news for Ray: tell him what passed, what failed and what was fixed, and don't
raise GitHub's minutes or billing with him.

## Keeping private code private

This repo's logs are public. So:

- `run.py`, `server.py` and `../site_tests/sites.py` are the only things that print, and they print step names, commit ids and
  counts. `sites.py` also prints what a page showed, but only when it was built from the website's public repo alone.
- Failure details can quote code, and pictures show screens not released yet, so both are sealed (OpenSSL CMS, AES-256) for a key that `ask.py`
  makes for that one run and keeps on the computer that asked.
- The code is fetched into the runner's temporary folder. Nothing is uploaded, cached or committed.
- The GitHub token is in the fetch step only; no test can read it.
- The workflows start by hand and by the clock only, so nobody outside the organisation can start them.

Don't add an upload, a work-folder cache, a job summary of tool output or a `pull_request` trigger.
