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

"""A finished clip that the ASR misheard as a whole is heard again one
sentence at a time, cut at its own joins (gate.heard_by_sentence)."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

from rokct_media.qc.gate import heard_by_sentence

try:
    import librosa  # noqa: F401
    import soundfile  # noqa: F401

    HAVE_AUDIO = True
except ImportError:
    HAVE_AUDIO = False

SR = 24000
HZ = (110, 220, 440)
TEXTS = [
    "A surd is a root.",
    "Sine squared x is a half.",
    "So x is forty five degrees.",
]


def tone(s, hz):
    return 0.3 * np.sin(np.arange(int(s * SR)) * 2 * np.pi * hz / SR)


def hz_of(x):
    return float(np.argmax(np.abs(np.fft.rfft(x))) * SR / len(x))


class Rule(unittest.TestCase):
    def test_rule(self):
        right = {"err": 0, "numbers_ok": True}
        near = {"err": 1, "numbers_ok": True}
        wrong_number = {"err": 1, "numbers_ok": False}
        self.assertTrue(heard_by_sentence([right] * 9, 2))
        self.assertTrue(heard_by_sentence([near, near, right], 2))
        self.assertFalse(heard_by_sentence([near] * 3, 2))
        self.assertFalse(heard_by_sentence([right] * 9 + [wrong_number], 2))
        self.assertFalse(heard_by_sentence([], 2))


class FakeMeter:
    """Every take is right; the finished clip comes back 9 words off."""

    wrong = None  # the sentence that is really wrong in the finished clip

    def __init__(self, *_):
        self.ref_hiss = None
        self.heard = []
        FakeMeter.last = self

    def measure(self, p, text, wild=None):
        final = "final" in Path(p).parts
        return {
            "dur": 1.0, "res": 0.95, "err": 9 if final else 0, "numbers_ok": not final,
            "f0": 102.0, "swings": 0, "transcript": "", "tail_db": -60.0, "span": 1.0,
            "n_words": 5, "hiss": None, "words": [],
        }  # fmt: skip

    def hear(self, x, sr, text, wild=None):
        self.heard.append((text, hz_of(x), len(x) / sr))
        bad = text == FakeMeter.wrong
        return {"err": int(bad), "numbers_ok": not bad, "transcript": ""}


@unittest.skipUnless(HAVE_AUDIO, "librosa or soundfile not installed")
class Worker(unittest.TestCase):
    def gate(self, near_miss, wrong=None):
        import soundfile as sf

        from rokct_media.qc import worker

        FakeMeter.wrong = wrong
        with tempfile.TemporaryDirectory() as d:
            work = Path(d)
            index = {}
            pad = np.zeros(SR // 2)
            for k, hz in enumerate(HZ, 1):
                p = work / f"t{k}.wav"
                sf.write(str(p), np.concatenate([pad, tone(1 + k / 10, hz), pad]), SR)
                index[str(p)] = {"key": f"a#{k}", "seed": 11}
            line = {"id": "a", "text": " ".join(TEXTS), "sentences": TEXTS, "final_wav": "a.wav"}  # fmt: skip
            (work / "lines.json").write_text(json.dumps([line]))
            (work / "takes_index.json").write_text(json.dumps(index))
            args = SimpleNamespace(
                work=d, ref="r.wav", asr_model="x", language="en", f0_target=102.0, f0_tolerance=8.0,
                sim_short=0.83, sim_long=0.88, pace_wpm=149, pace_tolerance=15, near_miss_words=near_miss,
            )  # fmt: skip
            with mock.patch.object(worker, "Meter", FakeMeter):
                worker.gate_sentences(args)
            return json.loads((work / "results.json").read_text())[0]

    def test_right_sentences_pass_and_are_flagged(self):
        r = self.gate(2)
        self.assertTrue(r["gate"]["asr"])
        self.assertEqual(r["asr_sentence_errors"], [0, 0, 0])
        self.assertTrue(r["asr_lowered"])  # a person should still listen
        heard = FakeMeter.last.heard
        self.assertEqual([h[0] for h in heard], TEXTS)
        for k, ((_t, hz, dur), want) in enumerate(zip(heard, HZ), 1):
            self.assertAlmostEqual(hz, want, delta=3)  # its own sentence, no other
            self.assertAlmostEqual(dur, 1 + k / 10 + 2 * (0.04 + 0.1), delta=0.12)

    def test_a_wrong_number_still_fails(self):
        r = self.gate(2, wrong=TEXTS[1])
        self.assertFalse(r["gate"]["asr"])
        self.assertEqual(r["status"], "fail")

    def test_only_where_near_misses_are_allowed(self):
        r = self.gate(0)
        self.assertFalse(r["gate"]["asr"])
        self.assertNotIn("asr_sentence_errors", r)
        self.assertEqual(FakeMeter.last.heard, [])


if __name__ == "__main__":
    unittest.main()
