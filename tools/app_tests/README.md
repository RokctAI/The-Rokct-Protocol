# Open every phone app before people do

Each app here is put together as its release build does it, installed on an Android emulator and opened, two ways:

- **steps**: with made-up data. It walks the app's guided tour: the welcome, signing in, home and the pages after it. Then it
  installs the app over itself, as an update is, opens it a second time, signed in, and puts the app's home screen widgets on the phone to see whether they draw.
- **installed**: the release build, with nothing behind it, as on a phone without a connection.

It fails when the app can speak or turn speech into words and doesn't say so in its manifest (Sticks up to 1.2.53). Both plugins ask for
that line: since Android 11 a phone may otherwise hide its voice or its speech to text from the app. The test phone's own voice works without it.

It fails when the app closes itself, starts again by itself, hangs, gets stuck, or shows a page that is empty, broken or has
nothing to read on it. It also fails when Google Play Protect would refuse the file on people's phones: that happens to a
downloaded app that can see notifications, read text messages or use accessibility (Minilauncher 1.2.25). And it fails when
Android would copy what the app keeps on the phone (a chat, a document, a setting) to the person's Google account, and when a part of Google is in it that tells Google who opens the app (Analytics, In-App
Messaging, Crashlytics, adverts), also one that a library brought along, or when Facebook's part starts with the app. The settings, the Google file and the signing key are made up: no live server or account is touched.

```bash
python3 tools/sdk_tests/ask.py --app paas_driver --ref zones=my-branch --pictures
python3 tools/sdk_tests/ask.py --app all
```

- Name an app by its repo. `--ref REPO=BRANCH` takes a branch of an SDK, or of the app itself, in place of main.
- `--how steps` or `--how installed` does one of the two. `--pictures` brings every page back to `~/.sdk_tests/`.
- What went wrong is in the answer, in our own words. The app's own log quotes code, so it comes back sealed.
- An app takes about half an hour, most of it building.

When: before an app is released, and after a change to how an app starts (`main.dart`, a boot hook, sign-in, the home page).
Every app is also opened each night on main (`ask.py --nightly` says what came out).

What is in it:

- `apps.py`: puts an app together, builds it, prints the answer. A new app: add its repo to `APPS` in `../sdk_tests/run.py`.
- `open_app.py`: opens one APK on an emulator and judges it. Needs only Python and adb, so a release can use it on its own file.
- `open_test.dart`: goes into the app for "steps" and looks at each page from the inside. The steps themselves are the tour's
  (`tour/app.tour.yaml` in the app, `templates/tour/` in the SDKs), so a new page in the tour is tested too.
- `phone.dart`: what an app's own check works with, for what the steps can't ask: the phone's real buttons, its voice, what Android itself asks
  the person (`allow`), what stays when
  the app is closed. The check stands with the app's code, in its SDK as `test/tour/<app>.<what>.phone.dart`, and runs after the
  steps and again when the app, updated by then, is opened a second time. Everything the app may ask for is allowed beforehand, but for what the check
  names in a line `// Not yet allowed: android.permission.RECORD_AUDIO`. Sticks has one for blind mode and one that looks whether a sign-in outlasts an update. Its words are printed, so write them as your own.
- `open_windows.py`: the same look at a Windows app: installs what people download, opens it, looks whether it stays open and
  draws something, and takes it off again. `windows-app.yml` runs it on GitHub's Windows computer: by hand for the newest
  published app, and when the tool changes. No release waits for it yet (agent queue item 741).
- `known.json`: what is wrong today, by the start of its line, with the queue item that mends it. The nightly run fails when one
  is mended: take the line out then. A fault that
  doesn't show every time says "now and then" before its item. Never put a new fault in it without an item on the agent queue. A release
  doesn't look at it: a known fault stops a release as well.
