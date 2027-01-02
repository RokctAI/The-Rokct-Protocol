# Use a website the way a visitor does

Each website here is built from its repo as its server builds it, opened in a real browser at phone size and at computer
size, and used: signing up on every plan, paying and stopping halfway, the emailed code, signing in and out, wrong answers,
pressing twice, somebody else's pages, every link. PayFast is a page that the test draws, and the platform is made up, so
no live site, account, mail or payment is touched.

```bash
python3 tools/sdk_tests/ask.py --site sticks-web --ref sticks-web=my-branch
python3 tools/sdk_tests/ask.py --site sticks-web --ref agent=my-branch --ref Users=my-branch --pictures
```

- `--site hosting` uses cortexagency.co's forms. Its test stands with its SDK (hardware `hosting/nextjs/tests/site_visits.mjs`),
  brings a stand-in for the mail server and starts the site itself; `OWN` in `sites.py` names such websites. Until the site has
  that SDK version, name it: `--ref hardware=my-branch`.
- The second form builds the site with the SDKs of those branches, to try a change before it is merged. `--pictures` brings
  every page back to `~/.sdk_tests/`; with `--pictures bring` only those with that word in their name. The business visits draw too many
  to send back in one go, so they need a word.
- `--site hosting-chat` (and `sticks-web-chat`, `polaris-web-chat`, `supacharge-web-chat`) uses the chat on that website: opening it,
  the form, answers, a person, the daily stop and somebody who misuses it (`chat.mjs`). The server is the real one, only the
  model is played, so the test can say that opening the chat asks no model. A site without the chat is left alone.
- It runs every night on main (`ask.py --nightly`). A website's own pull requests run it too, once its repo calls
  `site-tests.yml`.

- `--site supacharge-web` uses supacharge.school as it is: "Opening soon", the open pages, every link. `--site
  supacharge-web-open` opens its doors first (`OPENED` in `sites.py`) and signs up a pupil, a parent and somebody of 18 against
  the real server with a made-up school (`school_server.py`), up to the parent's page and a forgotten password. It isn't part
  of the nightly run before opening day.
- A picture with real amounts, which this public repo must not hold: put it in `.rokct/site_pictures/` of the SDK repo's branch
  for that run. Every `*.html` there (an email) is drawn at phone size, and `card.json` is what `/card` then shows. They come
  back sealed as `shown-*.png`. Take the folder out again before the branch is merged.

What is in it:

- `usesticks.mjs`: the visits, for sticks-web. Each check has a name that says what should be true.
- `supacharge.mjs`, `school_server.py`: the visits of supacharge.school, and its school.
- `polaris.mjs`: the visits, for polaris-web: it offers nothing without a registration number. `polaris-web-open` builds it with a made-up one.
- `known.json`: checks that fail today, by the start of their name, with where the mending waits. The nightly run fails when
  one of them passes: take the line out then. Never put a new failure in it without an item on the agent queue.
- `hub.mjs`: the made-up platform. Its answers are shaped as the real server gives them. When a call a website makes changes on
  the server, change it here too, or this test checks yesterday's server.
- `to_hub.mjs`: loaded into the website's server, sends its calls to `hub.mjs` and lets nothing else out.
- `sites.py`, `with_sdks.py`: build, start, run, and print. The visits read in `SITE_SDKS` which SDKs the site is built with: a visit
  to pages that come with a new SDK waits until the site has it (`records` in `business.mjs`). A new part of a page that is there already looks for its own file in
  `SITE_FOLDER`, the built site (`bank` in the same file).

A new website: add its repo to `SITES` in `sites.py` and write its visits next to `usesticks.mjs`.
