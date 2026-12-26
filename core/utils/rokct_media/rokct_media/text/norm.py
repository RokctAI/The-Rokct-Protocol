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


"""Text handling shared by the renderer and the QC gate.

Lifted from factory voice_batch/textnorm.py (2026-11-20) and ahead of it since
2026-12-23: model_text, and numbers, units and spelled letters in norm_words.

* split_sentences: a line is rendered one sentence at a time. A countdown
  ("in 3... 2... 1...") stays in one sentence: rendered alone, a bare "2..."
  never came back word-exact from the ASR.
* render_sentences: the sentences as rendered. A sentence of three words or
  fewer ("Listen.", "Yes!", "q, q, quack.") joins its neighbour: rendered
  alone, the model mostly gave dead air or babble the ASR heard as "Thanks
  for watching!" (606 of the 778 sentences without a word-exact take in
  Kavitha's Grade R failures; 576 of them three words or fewer).
* speak_text: punctuation-only changes for the TTS prompt (a spaced hyphen
  or dash is a pause, never "minus"; a colon is a comma). Words never change.
* model_text: speak_text plus what the model can't read off the page: a
  number ("0,08", "3; 7; 11", "120 000") is written out, a sum's signs are
  words and a shouted word ("MINUS") is lower case.
* tts_prompt: what the model is actually given for one sentence - the
  sentence plus TAIL_PAD, so the model does not stop on the last phoneme;
  a closing countdown's "1..." becomes "1.".
* norm_words / word_errors: the word-exact ASR check. Numbers, units,
  spelled letters, a few spelling variants and ASR homophones are
  normalised; everything else must match exactly.
* numbers_match: both texts say the same digits in the same order.
* maths_match: and the same minus, plus, times, not, sine and so on.
"""

from __future__ import annotations

import difflib
import re
from pathlib import Path

_SENT_RE = re.compile(r"(?<=[.!?])(?<!\d\.\.\.)\s+|(?<=\d\.\.\.)\s+(?!\d)")


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENT_RE.split(" ".join(text.split())) if s.strip()]


SHORT_WORDS = 3


def render_sentences(text: str) -> list[str]:
    """split_sentences, with each short sentence joined to the one before
    it (the first one to the one after it). One that starts with "Minus"
    joins the one before it too: as the first word, the model babbled it."""
    out: list[str] = []
    for s in split_sentences(text):
        if out and (
            len(s.split()) <= SHORT_WORDS
            or len(out[-1].split()) <= SHORT_WORDS
            or s.lower().startswith("minus ")
        ):
            out[-1] = f"{out[-1]} {s}"
        else:
            out.append(s)
    return out


def speak_text(sentence: str) -> str:
    s = sentence.replace("’", "'")
    s = s.replace(" — ", ", ").replace("—", ", ").replace(" – ", ", ")
    s = s.replace(" - ", ", ")
    s = re.sub(r":\s+", ", ", s)
    s = join_thousands(s)
    return " ".join(s.split())


def join_thousands(s: str) -> str:
    """'R1 200' and '1 753 m' (SA style, a space between digit groups) as
    one number. The model skips a split number entirely (heard 'a deposit
    of R' for 'R1 200'), and the ASR writes it unsplit."""
    return re.sub(r"(?<=\d)[ \u00a0\u202f](?=\d{3}(?!\d))", "", s)


# Ordinary words the lesson scripts print in capitals for weight ("a cubed
# MINUS b cubed"). The model turns them into babble on every seed. A list, so
# that acronyms (SARS, HDPE, SOH CAH TOA) stay as they are.
_EMPHASIS = frozenset(
    Path(__file__).with_name("emphasis.txt").read_text(encoding="utf-8").split()
)
# A decimal comma ("0,45"), not money ("R12,50") and not a list without spaces.
_DECIMAL_RE = re.compile(r"(?<![\w,.])(\d+),(\d+)(?!\d|[,.]\d)")


# A whole number on its own: not part of a decimal, a fraction, a time, money
# ("R120"), a code ("COVID-19", "2x") or a countdown ("3... 2...").
_WHOLE_RE = re.compile(r"(?<![\w,.\-/:$])(\d{1,12})(?![\w/:\u2060]|[,.]\d|\.\.\.)")
# "T1", "S 10" is one letter and a number; the letter keeps its place.
_INDEX_RE = re.compile(r"(?<![\w-])([A-QS-Za-z])(\d{1,4})(?![\w/:]|[,.]\d)")
_SIGNS = (
    ("=", "equals"),
    ("+", "plus"),
    ("\u2212", "minus"),
    ("\u00d7", "times"),
    ("\u00f7", "divided by"),
)
_UNIT_AFTER_RE = re.compile(r"(?<=\d) ?(mm|cm|km|kg|ml|kl|kL)\b")
_KWH_RE = re.compile(r"(?<=\d) ?kwh\b", re.I)
# Money: "R247", "R18,50", "R2,1 million", with the thousands joined already.
_RAND_BIG_RE = re.compile(r"(?<![\w-])R ?(\d+)(?:,(\d+))? (million|billion)\b")
_RAND_RE = re.compile(r"(?<![\w-])R ?(\d+)(?:,(\d\d))?(?![\w/]|[,.]?\d)")


def _say_rand(m: re.Match) -> str:
    said = _n2w(int(m.group(1))) + " rand"
    cents = m.group(2)
    if not cents or cents == "00":
        return said
    if cents[0] == "0":
        return f"{said} and {_n2w(int(cents))} cents"
    return f"{said} {_n2w(int(cents))}"


def _say_rand_big(m: re.Match) -> str:
    said = _n2w(int(m.group(1)))
    if m.group(2):
        said += " comma " + " ".join(_ONES[int(d)] for d in m.group(2))
    return f"{said} {m.group(3)} rand"


def _say_whole(m: re.Match) -> str:
    """The number in words. A bare four-digit number from 1500 to 2099 may be
    a year, which the model reads well as it stands (thousands are printed
    with a space, "1 652", and joined before this)."""
    d = m.group(1)
    if d != "0" and d.startswith("0"):
        return d
    return _n2w(int(d))


def say_numbers(sentence: str) -> str:
    """Numbers and signs in words. Given digits, above all a list ("3; 7; 11;
    15"), the model babbled on every seed: 53 of the 71 sentences that kept
    Maths pieces from passing in December 2026 had one. Money too ("R247" came
    out as "R two fations")."""
    s = _INDEX_RE.sub(r"\1 \2", sentence)
    s = _KWH_RE.sub(" kilowatt hours", s)
    s = _UNIT_AFTER_RE.sub(lambda m: " " + _UNITS[m.group(1).lower()], s)
    s = re.sub(r"(?<=\d) ?%", " percent", s)
    s = re.sub(r"(?<=\d) ?\u00b0", " degrees", s)
    s = _WHOLE_RE.sub(_say_whole, s)
    for sign, word in _SIGNS:
        s = re.sub(rf"(?<=\s){re.escape(sign)}(?=\s)", word, s)
    return re.sub(r";(?=\s)", ",", s)


def _say_decimal(m: re.Match) -> str:
    digits = " ".join(_ONES[int(d)] for d in m.group(2))
    return f"{_n2w(int(m.group(1)))} comma {digits}"


_YEAR_MARK = "\u2060"


def _keep_years(sentence: str) -> str:
    """speak_text, with each number that may be a year marked so that
    say_numbers leaves it: 1500 to 2099 printed without a space."""
    marked = re.sub(
        r"(?<![\w,.\-/:$])(?<!\d[ \u00a0\u202f])(1[5-9]\d\d|20\d\d)(?![\w/:]|[,.]\d|[ \u00a0\u202f]\d{3}(?!\d))",
        rf"\1{_YEAR_MARK}",
        sentence,
    )
    return speak_text(marked)


def model_text(sentence: str) -> str:
    """What the voice model is given for one display sentence. Only the
    model's copy changes: the display text, the ASR reference and the hash
    that says a clip is already done stay on speak_text."""
    s = _RAND_BIG_RE.sub(_say_rand_big, _keep_years(sentence))
    s = _RAND_RE.sub(_say_rand, s)
    s = say_numbers(_DECIMAL_RE.sub(_say_decimal, s))
    s = s.replace(_YEAR_MARK, "")
    # The letter y came out as "e", "v" or "your" ("the rule e equals 2 x").
    s = re.sub(r"(?<![\w'-])[yY](?![\w'-])", "why", s)
    if s[:1].islower() and not sentence[:1].islower():
        s = s[0].upper() + s[1:]  # "247 rounded" starts with a word now
    return re.sub(
        # Never part of a respelling ("mah-hee-KENG").
        r"(?<![\w-])[A-Z]{3,}(?![\w-])",
        lambda m: m.group().lower() if m.group().lower() in _EMPHASIS else m.group(),
        s,
    )


# The model often stops generating on the final phoneme of its prompt, so a
# take lost the end of its last word (12 of 25 sentences in tutor_001's
# first Voice A lines). A trailing " ..." gives it
# something after that word: it comes out as a short silence, which the
# stitch trim then removes. Not a word, so the ASR check is unaffected.
TAIL_PAD = " ..."


# A sentence ending in a countdown ("takes over in 3... 2... 1...") gave the
# model "1... ..." to finish on: it dropped the "one" or ran on into seconds
# of babble (assistant_005's intro and handover lines, every seed). The
# last count ends the sentence with a full stop instead.
_END_COUNT_RE = re.compile(r"(\d)\.\.\.$")


def tts_prompt(sentence: str) -> str:
    s = _END_COUNT_RE.sub(r"\1.", sentence.rstrip())
    if s and s[-1] not in ".!?":
        s += "."
    return s + TAIL_PAD


_ONES = (
    "zero one two three four five six seven eight nine ten eleven twelve "
    "thirteen fourteen fifteen sixteen seventeen eighteen nineteen"
).split()
_TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def _n2w(n: int) -> str:
    if n < 20:
        return _ONES[n]
    if n < 100:
        return _TENS[n // 10] + ("" if n % 10 == 0 else " " + _ONES[n % 10])
    if n < 1000:
        rest = n % 100
        return (
            _ONES[n // 100] + " hundred" + ("" if rest == 0 else " and " + _n2w(rest))
        )
    for size, name in ((10**9, "billion"), (10**6, "million"), (1000, "thousand")):
        if n >= size and n < size * 1000:
            rest = n % size
            return (
                _n2w(n // size)
                + " "
                + name
                + ("" if rest == 0 else (" and " if rest < 100 else " ") + _n2w(rest))
            )
    return str(n)


# British/American spelling pairs the ASR model may pick either way.
_SPELLING = {
    "practice": "practise",
    "factorize": "factorise",
    "factorizing": "factorising",
    "factorized": "factorised",
    "recognize": "recognise",
    "organize": "organise",
    "okay": "ok",
    "meter": "metre",
    "meters": "metres",
    "centimeter": "centimetre",
    "centimeters": "centimetres",
    "millimeter": "millimetre",
    "millimeters": "millimetres",
    "kilometer": "kilometre",
    "kilometers": "kilometres",
    "liter": "litre",
    "liters": "litres",
    "kiloliter": "kilolitre",
    "kiloliters": "kilolitres",
    "milliliter": "millilitre",
    "milliliters": "millilitres",
    "color": "colour",
    "colors": "colours",
    "center": "centre",
    "centers": "centres",
    "neighbor": "neighbour",
    "neighbors": "neighbours",
    "modeling": "modelling",
    "modeled": "modelled",
    "labeled": "labelled",
    "labeling": "labelling",
    "favorite": "favourite",
    "flavor": "flavour",
    "flavors": "flavours",
    "defense": "defence",
    "honor": "honour",
    "behavior": "behaviour",
}

# Homophones the ASR model writes for a correctly spoken word (a sentence-
# final "guessed" comes back as "guest", "sine thirty" as "sign 30" or "sin
# 30"). Applied to both sides, so either spelling matches the other; keep this
# to true sound-alikes.
_HOMOPHONES = {
    "guest": "guessed",
    "sign": "sine",
    "signs": "sines",
    "sin": "sine",
    "arcsin": "arcsine",
    "cos": "cosine",
    "nought": "zero",
    "naught": "zero",
    "plane": "plain",
    "planes": "plains",
    "route": "root",
    "routes": "roots",
    "site": "sight",
    "sites": "sights",
    "wear": "where",
    "desserts": "deserts",
    "too": "to",
}

# What the ASR writes for a word it doesn't know, said right. Only counts where
# the script has that word (heard_as): on its own "cert" is not "surd".
_HEARD_AS = {
    ("surd",): (("cert",), ("serd",), ("sird",), ("sert",)),
    ("surds",): (("certs",), ("serds",), ("sirds",), ("serts",)),
    ("tan",): (("1", "0"), ("ten",)),
    ("4",): (("for",),),
    ("2",): (("to",),),
    ("to",): (("2",),),
    ("cosines",): (("cozines",),),
    ("vat",): (("vet",), ("viet",), ("v", "8")),
    ("a", "count"): (("account",),),
    ("b",): (("be",),),
    ("c",): (("see",), ("sea",)),
    ("n",): (("in",), ("an",), ("and",)),
    ("r",): (("are",), ("our",)),
    ("t",): (("tea",),),
    ("x",): (("ex",),),
    ("y",): (("why",),),
}

# Ordinals and plural numbers, as a number and its ending: the ASR writes
# "4th", "25th", "2s" and "8-fold" for "fourth", "twenty-fifth", "twos" and
# "eightfold".
_ORDINALS = {
    "first": "one",
    "second": "two",
    "third": "three",
    "fifth": "five",
    "eighth": "eight",
    "ninth": "nine",
    "twelfth": "twelve",
    "hundredth": "hundred",
    "thousandth": "thousand",
    **{w + "th": w for w in _ONES[4:] if w not in ("five", "eight", "nine", "twelve")},
    **{w[:-1] + "ieth": w for w in _TENS[2:]},
}
_ORDINAL_VALUE = {
    w: {"hundred": 100, "thousand": 1000}.get(c)
    or (_ONES.index(c) if c in _ONES else _TENS.index(c) * 10)
    for w, c in _ORDINALS.items()
}
_TENS_ORDINAL_RE = re.compile(
    rf"\b({'|'.join(_TENS[2:])})-(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth)\b"
)
_PLURALS = {
    **{w + ("es" if w == "six" else "s"): w for w in _ONES[2:]},
    **{w[:-1] + "ies": w for w in _TENS[2:]},
}
_FOLD = {w + "fold": w for w in _ONES[2:]}
_BIG = ("hundred", "thousand", "million", "billion")


def _endings(t: list[str]) -> list[str]:
    out: list[str] = []
    for w in t:
        if w in _ORDINALS:
            # Its number in digits, so that "... minus sixty. Second quadrant"
            # doesn't run on into sixty-two (_TENS_ORDINAL_RE has the real ones).
            out += [str(_ORDINAL_VALUE[w]), "th"]
        elif w in _PLURALS:
            out += [_PLURALS[w], "s"]
        elif w in _FOLD:
            out += [_FOLD[w], "fold"]
        elif w in ("st", "nd", "rd") and out and _is_number(out[-1]):
            out.append("th")
        else:
            out.append(w)
    # "her hundred and twenty rand", "a thousand": the ASR writes 120, 1000.
    full: list[str] = []
    for w in out:
        if w in _BIG and (not full or not (_is_number(full[-1]) or full[-1] in _BIG)):
            if full and full[-1] == "a":
                full.pop()
            full.append("one")
        full.append(w)
    return full


# Units the ASR shortens after a number ("16 cm"). One letter only counts as a
# unit straight after a digit; both sides fold, so "2m" in algebra still
# matches itself.
_UNITS = {
    "mm": "millimetres",
    "cm": "centimetres",
    "m": "metres",
    "km": "kilometres",
    "g": "grams",
    "kg": "kilograms",
    "ml": "millilitres",
    "kl": "kilolitres",
    "l": "litres",
}
_UNITS.update({v[:-1]: v for v in list(_UNITS.values())})

_UNIT_WORDS = {w: i for i, w in enumerate(_ONES)}
_TEN_WORDS = {w: i * 10 for i, w in enumerate(_TENS) if i > 1}
_SIZE_WORDS = {"thousand": 1000, "million": 10**6, "billion": 10**9}


def _spoken_number(t: list[str], i: int) -> tuple[int, int]:
    """(value, index after it) of the one spoken number that starts at t[i]:
    "one hundred and four" is 104; "five six" is 5, then 6."""
    total, cur, last = 0, 0, ""
    j = i
    while j < len(t):
        w = t[j]
        fresh = last in ("", "hundred", "size", "and")
        if w in _UNIT_WORDS and (fresh or (last == "tens" and 0 < _UNIT_WORDS[w] < 10)):
            cur, last = cur + _UNIT_WORDS[w], "unit"
        elif w in _TEN_WORDS and fresh:
            cur, last = cur + _TEN_WORDS[w], "tens"
        elif w == "hundred" and last == "unit" and 0 < cur < 100:
            cur, last = cur * 100, "hundred"
        elif w in _SIZE_WORDS and last in ("unit", "tens", "hundred"):
            total, cur, last = total + cur * _SIZE_WORDS[w], 0, "size"
        elif (
            w == "and"
            and last in ("hundred", "size")
            and j + 1 < len(t)
            and (t[j + 1] in _UNIT_WORDS or t[j + 1] in _TEN_WORDS)
        ):
            last = "and"
        else:
            break
        j += 1
    return total + cur, j


def _is_number(w: str) -> bool:
    return w.isdigit() or w in _UNIT_WORDS or w in _TEN_WORDS


def _digits(t: list[str]) -> list[str]:
    """Every number as its single digits, however it was written: the ASR
    writes a spoken "zero comma six four" as "0,64", "0, 6, 4" or "0.64". The
    comma or point inside a decimal goes; a digit too many or too few stays
    an error ("5,06" is not "5,6")."""
    out: list[str] = []
    i = 0
    while i < len(t):
        if t[i].isdigit():
            out += t[i]
            i += 1
        elif _is_number(t[i]):
            n, i = _spoken_number(t, i)
            out += str(n)
        elif (
            t[i] in ("comma", "point")
            and out
            and out[-1].isdigit()
            and i + 1 < len(t)
            and _is_number(t[i + 1])
        ):
            i += 1
        else:
            out.append(t[i])
            i += 1
    return out


def _units_and_letters(t: list[str]) -> list[str]:
    """Units in full, and letters said one by one as one word ("A, B, C, D"
    for "ABCD")."""
    out: list[str] = []
    for k, w in enumerate(t):
        before = t[k - 1] if k else ""
        if w == "why" and len(before) == 1 and before.isalpha():
            w = "y"  # "b why" is the letters b y, joined below
        if w in _UNITS and (len(w) > 2 or before.isdigit()):
            out.append(_UNITS[w])
        elif len(w) == 1 and w.isalpha() and len(before) == 1 and before.isalpha():
            out[-1] += w
        else:
            out.append(w)
    return out


_STOP = "|"


def norm_words(text: str) -> list[str]:
    s = join_thousands(text.lower().replace("’", "'").replace("'", ""))
    s = (
        s.replace("×", " times ")
        .replace("²", " squared ")
        .replace("−", "-")
        .replace("%", " percent ")
        .replace("\u00b0", " degrees ")
        .replace("+", " plus ")
        .replace("=", " equals ")
        .replace("\u03b1", " alpha ")
        .replace("\u03b2", " beta ")
        .replace("\u03b8", " theta ")
        .replace("\u00f7", " divided by ")
    )
    # Money as it is said, whichever way it was written ("R18,50", "$18.50",
    # "18 rand 50"): the number, "rand", the cents.
    s = re.sub(
        r"(?<![a-z])[r$] ?\d{1,3}(?:,\d{3})+(?!\d)",
        lambda m: m.group().replace(",", ""),
        s,
    )
    s = re.sub(
        r"(?<![a-z])[r$] ?(\d+)(?:[,.](\d+))? (million|billion)\b", r"\1,\2 \3 rand", s
    )
    s = re.sub(r"(?<![a-z])[r$] ?(\d+)(?:[,.]00)?(?![\d,.]*\d)", r"\1 rand", s)
    s = re.sub(r"(?<![a-z])[r$] ?(\d+)[,.](\d\d)(?!\d)", r"\1 rand \2", s)
    s = re.sub(r"\brands\b", "rand", s)
    s = re.sub(r"(?<=\d) ?kwh\b", " kilowatt hours", s)
    s = re.sub(r"(?<=\d)\s*x\s*(?=\d)", " times ", s)
    s = re.sub(r"(?<=\d)\s-\s(?=\d)", " minus ", s)
    s = re.sub(r"(^|[\s(=,])-\s*(?=\d)", r"\1 minus ", s)
    s = re.sub(r"(?<=\d)(?=[a-z])|(?<=[a-z])(?=\d)", " ", s)
    s = _TENS_ORDINAL_RE.sub(
        lambda m: f"{_TENS.index(m[1]) * 10 + _ORDINAL_VALUE[m[2]]} th", s
    )
    # A new sentence starts a new number: "sine of thirty. Two solutions".
    s = re.sub(r"[.!?;:\u2014](?=\s)", f" {_STOP} ", s)
    s = re.sub(rf"[^a-z0-9 {_STOP}]", " ", s)
    t = [_HOMOPHONES.get(w, w) for w in (_ise(_SPELLING.get(w, w)) for w in s.split())]
    return _units_and_letters([w for w in _digits(_endings(t)) if w != _STOP])


def heard_as(a: list[str], b: list[str]) -> list[str]:
    """b (the ASR's words) with each _HEARD_AS spelling put back to the
    script's word, only where the script has that word."""
    if a == b:
        return b
    out: list[str] = []
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        said, heard = tuple(a[i1:i2]), tuple(b[j1:j2])
        same = op == "replace" and heard in _HEARD_AS.get(said, ())
        if same and said[0].isdigit():
            # "28 for 5" is not 28; 45: a digit of a longer number stays.
            same = not any(w.isdigit() for w in a[max(0, i1 - 1) : i1] + a[i2 : i2 + 1])
        out += said if same else heard
    return out


def _only(reference: str, hypothesis: str, keep) -> bool:
    a = norm_words(reference)
    b = heard_as(a, norm_words(hypothesis))
    return [w for w in a if keep(w)] == [w for w in b if keep(w)]


def numbers_match(reference: str, hypothesis: str) -> bool:
    """The same digits in the same order. A near miss may be a misheard
    subject word; it may not be another number."""
    return _only(reference, hypothesis, str.isdigit)


# One of these changed or lost makes a sum wrong.
_MATHS_WORDS = frozenset(
    "minus plus times over divided equals squared cubed root negative positive "
    "not no never greater less sine cosine tan tangent cosecant secant cotangent".split()
)


def _sign_or_letter(w: str) -> bool:
    return w in _MATHS_WORDS or (len(w) == 1 and w.isalpha() and w not in "ais")


def maths_match(reference: str, hypothesis: str) -> bool:
    """The same numbers, signs, functions, letters ("n", "x") and "not"s, and
    nothing said after the end (the model runs on: "is 3 point")."""
    a = norm_words(reference)
    b = heard_as(a, norm_words(hypothesis))
    ops = difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    return (
        numbers_match(reference, hypothesis)
        and _only(reference, hypothesis, _sign_or_letter)
        and not (ops and ops[-1][0] == "insert")
    )


# -ize/-ise (organizing, summarize, organization): the ASR writes American,
# the scripts British. Both sides fold to -is-.
_IZE_RE = re.compile(r"(?<=\w\w)iz(e|es|ed|ing|ation|ations|er|ers)$")


def _ise(w: str) -> str:
    return _IZE_RE.sub(r"is\1", w)


def _compounds(a: list[str], b: list[str]) -> list[str]:
    """b with each word that is two adjacent words of a run together
    ("markup" for "mark-up", "crosscast" for "cross-cast") split back into
    those two words."""
    pairs = {x + y: (x, y) for x, y in zip(a, a[1:])}
    out: list[str] = []
    for w in b:
        out.extend(pairs[w] if w in pairs and w not in a else (w,))
    return out


def word_errors(reference: str, hypothesis: str) -> int:
    a = norm_words(reference)
    b = heard_as(a, norm_words(hypothesis))
    b = _compounds(a, b)
    a = _compounds(b, a)
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return sum(
        max(i2 - i1, j2 - j1)
        for op, i1, i2, j1, j2 in sm.get_opcodes()
        if op != "equal"
    )
