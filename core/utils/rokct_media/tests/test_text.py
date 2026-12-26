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

"""Text normalisation and pronunciations. Model-free; lifted from factory
voice_batch/tests (test_voice_batch.TextNorm, test_pronunciations)."""

import hashlib
import json
import unittest

from rokct_media.speech.plan import (
    PlanError,
    pronounced_fields,
    sentence_item,
    whole_take_line,
    render_parts,
)
from rokct_media.text import pronounce as P
from rokct_media.text.norm import (
    TAIL_PAD,
    model_text,
    maths_match,
    norm_words,
    numbers_match,
    speak_text,
    split_sentences,
    tts_prompt,
    word_errors,
)

PRON = P.validate(
    {
        "words": {"Mahikeng": "mah-hee-KENG", "Nkosi": "n-KOH-see"},
        "ambiguous": {"Thendo": ["TEN-doh", "TEN-dooh"]},
    }
)


class TextNorm(unittest.TestCase):
    def test_split(self):
        self.assertEqual(
            split_sentences("Right. Go on! Why?  Yes."),
            ["Right.", "Go on!", "Why?", "Yes."],
        )

    def test_speak_text_punctuation_only(self):
        self.assertEqual(
            speak_text("Method: a by c - two, three — done."),
            "Method, a by c, two, three, done.",
        )
        self.assertEqual(
            norm_words(speak_text("Stay — with me.")), norm_words("Stay — with me.")
        )

    def test_numbers_and_symbols(self):
        self.assertEqual(
            word_errors("two x squared minus five x minus one", "2x² - 5x - 1"), 0
        )
        self.assertEqual(word_errors("minus twelve", "-12"), 0)
        self.assertEqual(word_errors("forty minutes", "40 minutes."), 0)

    def test_spelling_and_punctuation(self):
        self.assertEqual(
            word_errors("Practise tomorrow's drill.", "Practice tomorrows drill"), 0
        )
        self.assertEqual(word_errors("Top-level work", "top level work"), 0)

    def test_asr_homophones(self):
        ref = "We move quickly and we move correctly — nothing in this session is guessed."
        self.assertEqual(
            word_errors(
                ref,
                "We move quickly and we move correctly, nothing in this session is guest.",
            ),
            0,
        )
        self.assertEqual(word_errors("Our guest.", "Our guessed."), 0)
        self.assertEqual(
            word_errors(
                ref,
                "We move quickly and we move correctly, nothing in this session is best.",
            ),
            1,
        )

    def test_tts_prompt_pads_the_end(self):
        self.assertEqual(TAIL_PAD, " ...")
        self.assertEqual(tts_prompt("Let us begin."), "Let us begin. ...")
        self.assertEqual(tts_prompt("Ready?"), "Ready? ...")
        self.assertEqual(tts_prompt("Not you, not today "), "Not you, not today. ...")
        self.assertEqual(
            norm_words(tts_prompt("Two x minus 3.")), norm_words("Two x minus 3.")
        )

    def test_a_decimal_however_the_asr_writes_it(self):
        said = "zero comma eight squared is zero comma six four"
        for heard in (
            "0, 8 squared is 0, 6, 4",
            "0,8 squared is 0,64",
            "0.8 squared is 0.64.",
            "Nought comma 8 squared is 0 comma 6 4",
        ):
            self.assertEqual(word_errors(said, heard), 0, heard)
        self.assertEqual(word_errors("The product 0,08.", "The product 0, 0, 8."), 0)

    def test_another_number_is_an_error(self):
        for said, heard in (
            ("five comma zero six metres", "5, 6 meters"),
            ("thirty-five", "45"),
            ("zero comma six", "6, 0"),
            ("one hundred and four percent", "1 to 4%"),
            ("minus five", "5"),
        ):
            self.assertGreater(word_errors(said, heard), 0, heard)

    def test_whole_numbers_and_lists(self):
        for said, heard in (
            ("one thousand two hundred and forty rand", "1 240 rand"),
            ("one hundred and four percent", "104%"),
            ("R5 000 is five thousand", "R5,000 is 5000"),
            ("5, 15, 25, 35 and 45", "five, fifteen, 25, 35, and 45."),
            ("twenty-five and six", "25 and 6"),
            ("two thousand and eight", "2008"),
        ):
            self.assertEqual(word_errors(said, heard), 0, heard)

    def test_units_and_spelled_letters(self):
        for said, heard in (
            ("PQ is sixteen centimetres", "PQ is 16 cm"),
            ("add one comma six metres", "add 1,6m"),
            ("parallelogram ABCD is", "parallelogram A, B, C, D is"),
            ("two a plus m", "2a plus m"),
            ("sine thirty-five", "sign 35"),
        ):
            self.assertEqual(word_errors(said, heard), 0, heard)
        self.assertGreater(word_errors("side PQ", "side P"), 0)

    def test_numbers_match(self):
        self.assertTrue(
            numbers_match("formulae with 0,45", "formality with zero comma 4, 5")
        )
        self.assertFalse(numbers_match("it is 0,45", "it is 0,55"))
        self.assertFalse(numbers_match("it is 0,45", "it is"))

    def test_model_text(self):
        self.assertEqual(
            model_text("8 percent is 0,08, never 8."),
            "Eight percent is zero comma zero eight, never eight.",
        )
        self.assertEqual(model_text("Pi is 3,142."), "Pi is three comma one four two.")
        for same in ("Use SOH CAH TOA.", "SARS and VAT"):
            self.assertEqual(model_text(same), same)
        self.assertEqual(model_text("a cubed MINUS b cubed"), "a cubed minus b cubed")

    def test_numbers_are_given_to_the_model_in_words(self):
        for shown, said in (
            ("Take 3; 7; 11; 15.", "Take three, seven, eleven, fifteen."),
            (
                "T1 is 120 000 and S 10 is 8 000.",
                "T one is one hundred and twenty thousand and S ten is eight thousand.",
            ),
            (
                "5000 + 150 = 5150",
                "Five thousand plus one hundred and fifty equals five thousand one hundred and fifty",
            ),
            ("36 \u2212 72 is it", "Thirty six minus seventy two is it"),
            ("25% at 90\u00b0", "Twenty five percent at ninety degrees"),
        ):
            self.assertEqual(model_text(shown), said)
            self.assertEqual(word_errors(shown, said), 0, shown)
        for same in (
            "In 1994 and 2010 it rained.",
            "at 12:30",
            "COVID-19",
            "the 25th, 3/4 and 2x",
            "takes over in 3... 2... 1...",
        ):
            self.assertEqual(model_text(same), same)

    def test_ordinals_plurals_and_round_numbers(self):
        for said, heard in (
            ("sixteen x to the eighth", "16x to the 8th"),
            ("the twenty-fifth term", "the 25th term"),
            ("two to the tenth", "2 to the 10th"),
            ("three twos make 6", "3 2s make 6"),
            ("three threes are 9", "3 3's are 9"),
            ("grew eightfold", "grew 8-fold"),
            ("her hundred and twenty rand", "her 120 rand"),
            ("Twenty times 127", "20 x 127"),
            ("sine 60 degrees", "sine 60\u00b0"),
            ("a surd is not a third", "a cert is not a 3rd"),
            ("times tan 25", "times 10 25"),
        ):
            self.assertEqual(word_errors(said, heard), 0, heard)
        for said, heard in (
            ("to the eighth", "to the 6th"),
            ("the twenty-fifth", "the 24th"),
            ("surd form", "third form"),
            ("15; 28; 45", "15, 28 for 5"),
            ("times ten", "times tan"),
        ):
            self.assertGreater(word_errors(said, heard), 0, heard)

    def test_a_number_ends_with_its_sentence(self):
        for said, heard in (
            ("minus sixty. Second quadrant", "minus 60, 2nd quadrant"),
            ("is sine of thirty. Two solutions", "is sine of 30. Two solutions"),
            ("three hundred and sixty: first family", "360, first family"),
            ("the twenty-second term", "the 22nd term"),
            ("zero comma eight. It is", "0, 8. It is"),
        ):
            self.assertEqual(word_errors(said, heard), 0, heard)
        self.assertGreater(word_errors("the twenty-second", "the 20th, second"), 0)

    def test_letters_of_a_sum(self):
        said = "So y equals 2 x, and a x plus b y stays."
        self.assertEqual(
            model_text(said), "So why equals two x, and a x plus b why stays."
        )
        self.assertEqual(word_errors(said, model_text(said)), 0)
        self.assertEqual(word_errors("sine alpha plus beta", "sine \u03b1 + \u03b2"), 0)
        self.assertEqual(model_text("Say it by day."), "Say it by day.")

    def test_money(self):
        for shown, said, heard in (
            (
                "38 times R247.",
                "Thirty eight times two hundred and forty seven rand.",
                "38 times $247",
            ),
            ("It costs R12,50.", "It costs twelve rand fifty.", "It costs R12.50."),
            ("It costs R12,50.", "It costs twelve rand fifty.", "It costs 12 rand 50."),
            ("R5 000 a month", "Five thousand rand a month", "$5,000 a month"),
            ("R2,1 million", "Two comma one million rand", "2.1 million rand"),
            ("R9,05 off", "Nine rand and five cents off", "R9.05 off"),
            ("6 kl at R20", "Six kilolitres at twenty rand", "6 kiloliters at R20"),
            ("minus 15% VAT", "minus fifteen percent VAT", "minus 15% vet"),
        ):
            self.assertEqual(model_text(shown), said)
            self.assertEqual(word_errors(shown, heard), 0, heard)
        self.assertGreater(word_errors("R247", "R257"), 0)
        self.assertGreater(word_errors("R12,50", "R12"), 0)
        self.assertGreater(word_errors("R247", "247"), 0)

    def test_maths_match(self):
        self.assertTrue(maths_match("two faces, x plus 3", "two phases, X plus 3"))
        for said, heard in (
            ("the answer is x plus 3", "the answer is x minus 3"),
            ("it is not a term", "it is a term"),
            ("so n is 7", "so m is 7"),
            ("use the sine rule", "use the cosine rule"),
            ("Eighteen over six is 3.", "18 over 6 is 3 point"),
        ):
            self.assertFalse(maths_match(said, heard), heard)

    def test_real_errors_count(self):
        self.assertEqual(word_errors("Let us start.", "Let's start."), 2)
        self.assertEqual(word_errors("Done.", ""), 1)


class ModelTextOnly(unittest.TestCase):
    def test_the_hash_of_a_clip_that_is_done_stays(self):
        """A piece that passed is never made again because the model's copy of
        its text changed."""
        f = pronounced_fields("x", "The product 0,08 times 3, MINUS one.", P.empty())
        self.assertEqual(
            f["render_sha256"],
            hashlib.sha256(b"The product 0,08 times 3, MINUS one.").hexdigest(),
        )
        self.assertEqual(f["sentences"], ["The product 0,08 times 3, MINUS one."])
        self.assertEqual(
            f["render_text"],
            ["The product zero comma zero eight times three, minus one."],
        )


class ShippedFile(unittest.TestCase):
    def test_empty_and_valid(self):
        raw = json.loads(P.PRONUNCIATIONS.read_text(encoding="utf-8"))
        self.assertEqual((raw["words"], raw["ambiguous"]), ({}, {}))
        self.assertIn("{{", raw["_comment"])
        self.assertEqual(P.load(), P.empty())


class Validate(unittest.TestCase):
    def test_rejects(self):
        for bad in (
            {"words": {"x": ""}},
            {"words": {"x": "a.b"}},
            {"words": {"x": "a|b"}},
            {"words": {"1x": "y"}},
            {"words": []},
            {"ambiguous": {"Thendo": ["TEN-doh"]}},
            {"ambiguous": {"Thendo": "TEN-doh"}},
            {"other": {}},
            {"words": {"Thendo": "x"}, "ambiguous": {"thendo": ["a", "b"]}},
        ):
            with self.assertRaises(P.PronunciationError, msg=str(bad)):
                P.validate(bad)

    def test_multiword_and_comment(self):
        p = P.validate({"_comment": "x", "words": {"Mr Zulu": "mister ZOO-loo"}})
        self.assertEqual(P.apply("Hi, Mr Zulu.", p)[1], "Hi, mister ZOO-loo.")


class Merge(unittest.TestCase):
    def test_job_map_over_global(self):
        m = P.merge(
            PRON,
            {
                "words": {"mahikeng": "MAH-ee-keng", "Rokct": "Rocket"},
                "ambiguous": {"Nkosi": ["n-KOH-see", "NKO-see"]},
            },
        )
        self.assertEqual(m["words"], {"mahikeng": "MAH-ee-keng", "Rokct": "Rocket"})
        self.assertEqual(set(m["ambiguous"]), {"Thendo", "Nkosi"})
        self.assertIs(P.merge(PRON, None), PRON)
        with self.assertRaises(P.PronunciationError):
            P.merge(PRON, {"words": {"x": "a|b"}})


class Inline(unittest.TestCase):
    def test_with_punctuation(self):
        d, t, w = P.apply("Well done, {{Thendo|TEN-doh}}!")
        self.assertEqual(
            (d, t, w),
            ("Well done, Thendo!", "Well done, TEN-doh!", [["Thendo", "TEN-doh"]]),
        )
        d, t, _ = P.apply("({{Thendo|TEN-dooh}}'s turn.)")
        self.assertEqual((d, t), ("(Thendo's turn.)", "(TEN-dooh's turn.)"))

    def test_several_per_line(self):
        d, t, w = P.apply(
            "{{Thendo|TEN-doh}} and {{Thendo|TEN-dooh}} met {{Lerato|leh-RAH-toh}}."
        )
        self.assertEqual(d, "Thendo and Thendo met Lerato.")
        self.assertEqual(t, "TEN-doh and TEN-dooh met leh-RAH-toh.")
        self.assertEqual([x[1] for x in w], ["TEN-doh", "TEN-dooh", "leh-RAH-toh"])

    def test_malformed_rejected(self):
        for bad in (
            "Hi {{Thendo}}.",
            "Hi {{Thendo|}}.",
            "Hi {{|TEN-doh}}.",
            "Hi {{Thendo|TEN-doh}.",
            "Hi {Thendo|TEN-doh}}.",
            "Hi {{Thendo|TEN|doh}}.",
            "Hi }} there.",
        ):
            with self.assertRaises(P.PronunciationError, msg=bad):
                P.apply(bad, PRON)

    def test_inline_wins_over_global(self):
        d, t, w = P.apply("From {{Mahikeng|MAH-ee-keng}} to Mahikeng.", PRON)
        self.assertEqual(d, "From Mahikeng to Mahikeng.")
        self.assertEqual(t, "From MAH-ee-keng to mah-hee-KENG.")
        self.assertEqual(w, [["Mahikeng", "MAH-ee-keng"], ["Mahikeng", "mah-hee-KENG"]])


class Global(unittest.TestCase):
    def test_whole_words_any_case(self):
        d, t, w = P.apply("Nkosi's class, nkosi, Nkosinathi.", PRON)
        self.assertEqual(t, "n-KOH-see's class, n-KOH-see, Nkosinathi.")
        self.assertEqual(len(w), 2)

    def test_never_touches_ambiguous(self):
        self.assertEqual(P.apply("Thendo.", PRON)[1], "Thendo.")

    def test_ambiguous_case_and_possessive(self):
        self.assertEqual(
            P.ambiguous_uses("THENDO's book, {{Thendo|x}}", PRON), ["Thendo"]
        )
        self.assertEqual(P.ambiguous_uses("Thendos", PRON), [])


class Wildcard(unittest.TestCase):
    def test_respelled_word_matches_one_to_n(self):
        w = [["Thendo", "TEN-doh"]]
        for hyp in ("Hi Thendo.", "Hi Tendo.", "Hi, ten doe.", "Hi ten though so."):
            self.assertEqual(P.word_errors_wild("Hi Thendo.", hyp, w), 0, hyp)
        self.assertEqual(P.word_errors_wild("Hi Thendo.", "Hi.", w), 1)
        self.assertEqual(P.word_errors_wild("Hi Thendo.", "Hi ten doe so much.", w), 1)

    def test_other_words_stay_exact(self):
        w = [["Thendo", "TEN-doh"]]
        self.assertEqual(
            P.word_errors_wild("Well done Thendo.", "Well gone Tendo.", w), 1
        )
        self.assertEqual(P.word_errors_wild("Thendo said two.", "Tendo said 2.", w), 0)

    def test_no_wild_is_word_errors(self):
        for ref, hyp in (
            ("Let us start.", "Let's start."),
            ("Done.", ""),
            ("a b c", "a x c"),
        ):
            self.assertEqual(P.word_errors_wild(ref, hyp, []), word_errors(ref, hyp))
            self.assertEqual(P.word_errors_wild(ref, hyp, None), word_errors(ref, hyp))


class Plans(unittest.TestCase):
    def test_sentence_item(self):
        a = sentence_item(
            {
                "id": "s01",
                "text": "Hi there, {{Thendo|TEN-doh}} and friends. Welcome to Mahikeng today.\n",
            },
            PRON,
        )
        self.assertEqual(
            a["text"], "Hi there, Thendo and friends. Welcome to Mahikeng today."
        )
        self.assertEqual(
            a["sentences"],
            ["Hi there, Thendo and friends.", "Welcome to Mahikeng today."],
        )
        self.assertEqual(
            a["render_text"],
            ["Hi there, TEN-doh and friends.", "Welcome to mah-hee-KENG today."],
        )
        self.assertEqual(
            a["sentence_wild"],
            [[["Thendo", "TEN-doh"]], [["Mahikeng", "mah-hee-KENG"]]],
        )
        self.assertEqual(
            a["tts_text"],
            "Hi there, TEN-doh and friends. Welcome to mah-hee-KENG today.",
        )

    def test_short_sentences_join_their_neighbour(self):
        # voice_batch 18 Oct: rendered alone, a sentence of three words or
        # fewer mostly came back as dead air or babble.
        a = sentence_item(
            {"id": "s03", "text": "Hi {{Thendo|TEN-doh}}. Welcome to Mahikeng."}, PRON
        )
        self.assertEqual(a["sentences"], ["Hi Thendo. Welcome to Mahikeng."])
        self.assertEqual(a["render_text"], ["Hi TEN-doh. Welcome to mah-hee-KENG."])
        self.assertEqual(
            a["sentence_wild"],
            [[["Thendo", "TEN-doh"], ["Mahikeng", "mah-hee-KENG"]]],
        )
        # The render key is still per split sentence, so clips that passed
        # before the join are not rendered again.
        b = sentence_item(
            {"id": "s03", "text": "Hi {{Thendo|TEN-doh}}.  Welcome to Mahikeng."}, PRON
        )
        self.assertEqual(a["render_sha256"], b["render_sha256"])

    def test_names_are_wildcards(self):
        pron = P.merge(P.empty(), {"names": ["Thendo"]})
        a = sentence_item(
            {"id": "s04", "text": "Well done today, Thendo's class."}, pron
        )
        self.assertEqual(a["sentence_wild"], [[["Thendo", "Thendo"]]])
        self.assertEqual(
            P.word_errors_wild(
                a["text"], "Well done today, Tendo's class.", a["asr_wild"]
            ),
            0,
        )

        plain = sentence_item(
            {"id": "s02", "text": "Plain line - with a dash."}, P.empty()
        )
        self.assertNotIn("tts_text", plain)
        self.assertEqual(plain["render_text"], ["Plain line, with a dash."])

    def test_ambiguous_fails_without_quoting_the_line(self):
        with self.assertRaises(PlanError) as cm:
            sentence_item({"id": "s01", "text": "Hello Thendo."}, PRON)
        self.assertIn(
            "s01 uses 'Thendo': write {{Thendo|TEN-doh}} or {{Thendo|TEN-dooh}}",
            str(cm.exception),
        )
        self.assertNotIn("Hello", str(cm.exception))

    def test_render_parts_join_short(self):
        self.assertEqual(
            render_parts("Begin. Here is the plan for today."),
            ["Begin. Here is the plan for today."],
        )
        self.assertEqual(
            render_parts(
                "Looking for funding? Here's one you can apply for, right now."
            ),
            ["Looking for funding?", "Here's one you can apply for, right now."],
        )
        self.assertEqual(
            render_parts("This one is long enough. Go now."),
            ["This one is long enough. Go now."],
        )

    def test_whole_take_line(self):
        ln = whole_take_line(
            {
                "id": "open",
                "text": "Looking for funding? Here's one you can apply for, right now.",
                "prefer_seeds": [44],
            },
            P.empty(),
        )
        self.assertEqual(ln["rounds"], [[44], [11, 22, 33], [55]])
        self.assertEqual(ln["tts_parts"], ln["parts"])
        self.assertEqual(ln["takes"], 1)
        with self.assertRaises(PlanError):
            whole_take_line(
                {"id": "x", "text": "Hi there.", "prefer_seeds": [99]}, P.empty()
            )
        with self.assertRaises(PlanError):
            whole_take_line(
                {"id": "x", "text": "Hi there.", "keep_through": "Rocket"}, P.empty()
            )
        ln = whole_take_line(
            {
                "id": "brand",
                "text": "{{Rokct|Rocket}} tutors.",
                "keep_through": "Rokct",
            },
            P.empty(),
        )
        self.assertEqual(
            (ln["text"], ln["tts_parts"]), ("Rokct tutors.", ["Rocket tutors."])
        )


if __name__ == "__main__":
    unittest.main()
