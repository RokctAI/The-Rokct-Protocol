# Test an app change before it is merged

The SDK repos (agent, core, pay, corporate, Users, commerce, hardware, productivity, zones) are private,
and their own test jobs do not run. Their Flutter tests run here instead, on this public repo's
runners. No Flutter on your own computer is needed.

```bash
python3 tools/sdk_tests/ask.py comms agent --ref core=my-branch --ref agent=my-branch
```

- Name every SDK the change touches, and the SDKs that use what it changes.
- `--ref REPO=BRANCH` tests a branch. Repos you don't name are tested at main. Push the branch first.
- `--test test/one_press_test.dart` runs one file, for one SDK. That file's name, the SDK names and the
  branch names are the only words of yours the public log shows.
- The answer is one line per SDK: passed, failed, skipped. What failed and why is saved in
  `~/.sdk_tests/` on your computer, and the command prints where.
- `--pictures` also brings back the PNGs that render tests draw (`build/render/**`), to `~/.sdk_tests/`. It turns on
  `RENDER_BUILT` and `RENDER_PROPOSAL` and gives the tests the app's real faces in `RENDER_FONT_DIR`. Name the render
  test with `--test`, then frame each PNG with shared-workflows `scripts/render/render.py frame`.
- `--windows` runs on a real Windows computer (GitHub's) with a screen, a mouse and browsers, not on Linux. For code that
  only Windows runs, such as `agent/dart/test/windows_hands_real_test.dart`; name the test with `--test`.
- `--tool-ref BRANCH` tries a change to this tool from a branch of this repo.
- It waits nine minutes at most. Pick a longer run up again with `ask.py --read RUN_ID`.

When: before any Dart change is merged. Attach the result lines to the PR's Artifacts tab.

How it runs is no news for Ray: tell him what passed, what failed and what was fixed, and don't
raise GitHub's minutes or billing with him.

## Keeping private code private

This repo's logs are public. So:

- `run.py` is the only thing that prints, and it prints step names, commit ids and counts.
- Failure details can quote code, and pictures show screens not released yet, so both are sealed (OpenSSL CMS, AES-256) for a key that `ask.py`
  makes for that one run and keeps on the computer that asked.
- The code is fetched into the runner's temporary folder. Nothing is uploaded, cached or committed.
- The GitHub token is in the fetch step only; no test can read it.
- The workflow starts by hand only, so nobody outside the organisation can start it.

Don't add an upload, a work-folder cache, a job summary of tool output or a `pull_request` trigger.
