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
"""server_child.py TOP ANSWER MODULE...: runs the test modules and writes the counts and failures to ANSWER.

Runs in a process of its own; server.py reads the answer and keeps what this prints for the sealed details."""

import json
import os
import sys
import unittest


class Result(unittest.TextTestResult):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.failing = {}

    def _bad(self, test, err):
        self.failing.setdefault(
            getattr(test, "test_case", test).id(), self._exc_info_to_string(err, test)
        )

    def addError(self, test, err):
        super().addError(test, err)
        self._bad(test, err)

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self._bad(test, err)

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:
            self._bad(subtest, err)

    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test)
        self.failing.setdefault(test.id(), "passed, but is marked as expected to fail")


def main():
    top, answer, *modules = sys.argv[1:]
    sys.path[0] = top  # not this script's folder: a test must see only its own repo
    loader = unittest.TestLoader()
    suite = unittest.TestSuite(loader.loadTestsFromName(m) for m in modules)
    result = unittest.TextTestRunner(verbosity=0, resultclass=Result).run(suite)
    passed = max(result.testsRun - len(result.failing) - len(result.skipped), 0)
    with open(answer, "w", encoding="utf-8") as f:
        json.dump(
            {
                "passed": passed,
                "skipped": len(result.skipped),
                "failures": sorted(result.failing.items()),
            },
            f,
        )
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)  # a test may leave a thread that never ends


if __name__ == "__main__":
    main()
