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
"""The real server with a made-up school on it, for using supacharge.school against it in a real browser (supacharge.mjs).
Not a test itself, and never for a real site.

    PULSAR_SDK_ROOT=<folder with every repo> python3 tools/site_tests/school_server.py PORT

The school is the one of the lessons' own tests (agent lms/pulsar/cmds_tests/school_calls.py): two pupils of Grade 10 with a
parent each, a teacher, a stranger, and Mathematics with three lessons. Everybody's password is PW there. Whatever address
a call was meant for, it goes to this school. /__mails answers with the mails that would have gone out. /__pays?parent=&pupil=
puts money in that parent's wallet and pays a month for the pupil, as the app does. /__tickets puts the holiday ticket on
sale beside the lesson ticket. /__help has two pupils ask for help in a lesson's chat, as the engine tells it. The owner is
OWNER."""

import hashlib
import json
import os
import sys
from datetime import date, timedelta
from urllib.parse import parse_qs
from wsgiref.simple_server import WSGIRequestHandler, make_server

ROOT = os.environ["PULSAR_SDK_ROOT"]
os.environ["PULSAR_CORE"] = os.path.join(ROOT, "core", "pulsar")
os.environ["PULSAR_ROLE"] = ""
sys.path[:0] = [os.environ["PULSAR_CORE"], os.path.join(ROOT, "agent", "lms", "pulsar")]

from cmds_tests.school_calls import SchoolCalls  # noqa: E402
from pulsar import engine_socket, request_guards, tenancy  # noqa: E402
from tests.business_calls import BASE  # noqa: E402


class School(SchoolCalls):
    def runTest(self):
        """Only its setUp is used: the school as its tests have it."""


class Quiet(WSGIRequestHandler):
    def log_message(self, *args):
        pass


def main(port):
    school = School()
    school.setUp()
    school.role(school.account("owner@acme.io", "The Owner"), "Business Admin")
    school.role("owner@acme.io", "Sticks Owner")

    def asks_for_help():
        from pulsar import sdk_fx_v16 as fx
        for airing, topic, ago in (("maths", "Quadratic equations", 12), ("physics", "Newton's second law", 50)):
            school.put("acme", "Replay Session", airing, session_id=airing, topic=topic, published=1, host_state="started",
                       scheduled_at=str(fx.now_datetime() + timedelta(hours=2, minutes=-ago)).split(".")[0])
        key = lambda who: hashlib.sha256(who.encode()).hexdigest()[:32]  # noqa: E731
        answers = []
        for airing, who, kind, said in (("physics", "zoe@acme.io", "person", "Can I speak to a real person please?"),
                                        ("maths", "thabo@acme.io", "danger", "I don't want to go home after this, my uncle hits me"),
                                        ("maths", "thabo@acme.io", "danger", "please don't tell him I said it")):
            with tenancy.use("acme"):
                answers.append(engine_socket.handle(school.reg, "/lessons/help", {"lesson_run_id": "acme:" + airing, "student": key(who), "kind": kind, "said": said}))
        return answers

    def pays(parent, pupil):
        school.sign_in(parent)
        school.wallet(parent, 1000)
        return school.lms("sponsor_checkout", parent, students=[pupil], plan="standard-monthly")

    def wsgi(env, start):
        if env["PATH_INFO"] == "/__mails":
            start("200 OK", [("Content-Type", "application/json")])
            return [json.dumps([{"to": m.get("recipients"), "subject": m.get("subject"), "message": m.get("message")} for m in school.mail]).encode()]
        if env["PATH_INFO"] == "/__pays":
            who = parse_qs(env["QUERY_STRING"])
            paid = pays(who["parent"][0], who["pupil"][0])
            start("200 OK", [("Content-Type", "application/json")])
            return [json.dumps(paid, default=str).encode()]
        if env["PATH_INFO"] == "/__help":
            start("200 OK", [("Content-Type", "application/json")])
            return [json.dumps(asks_for_help(), default=str).encode()]
        if env["PATH_INFO"] == "/__tickets":
            school.lms("plans", school.account("ticket@acme.io", "Ticket"))  # the first call makes the plans
            today = date.today()
            for row in school.rows("acme", "LMS Plan"):
                if row["plan_key"] == "holiday-programme":
                    school.change("acme", "LMS Plan", row["name"], window_start=str(today + timedelta(days=30)), window_end=str(today + timedelta(days=45)))
            start("200 OK", [("Content-Type", "application/json")])
            return [b"{}"]
        env["HTTP_HOST"] = "acme." + BASE
        request_guards._counter = request_guards.Counter()  # many visits a minute, from one place
        return school.app(env, start)
    print("ready", flush=True)
    make_server("127.0.0.1", port, wsgi, handler_class=Quiet).serve_forever()


if __name__ == "__main__":
    main(int(sys.argv[1]))
