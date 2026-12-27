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
  every page back to `~/.sdk_tests/`.
- It runs every night on main (`ask.py --nightly`). A website's own pull requests run it too, once its repo calls
  `site-tests.yml`.

- `--site supacharge-web` uses supacharge.school as it is: "Opening soon", the open pages, every link. `--site
  supacharge-web-open` opens its doors first (`OPENED` in `sites.py`) and signs up a pupil, a parent and somebody of 18 against
  the real server with a made-up school (`school_server.py`), up to the parent's page and a forgotten password. It isn't part
  of the nightly run before opening day.

What is in it:

- `usesticks.mjs`: the visits, for sticks-web. Each check has a name that says what should be true.
- `supacharge.mjs`, `school_server.py`: the visits of supacharge.school, and its school.
- `polaris.mjs`: the visits, for polaris-web: it offers nothing without a registration number. `polaris-web-open` builds it with a made-up one.
- `known.json`: checks that fail today, by the start of their name, with where the mending waits. The nightly run fails when
  one of them passes: take the line out then. Never put a new failure in it without an item on the agent queue.
- `hub.mjs`: the made-up platform. Its answers are shaped as the real server gives them. When a call a website makes changes on
  the server, change it here too, or this test checks yesterday's server.
- `to_hub.mjs`: loaded into the website's server, sends its calls to `hub.mjs` and lets nothing else out.
- `sites.py`, `with_sdks.py`: build, start, run, and print.

A new website: add its repo to `SITES` in `sites.py` and write its visits next to `usesticks.mjs`.
