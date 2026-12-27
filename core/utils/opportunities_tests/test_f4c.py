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

"""f4c scraper: articles get no card, countries are named on cards, and the
published feed shows them. Nothing here reaches the network.

Run: python core/utils/opportunities_tests/test_f4c.py
(Not in core/utils/opportunities: every file there is pinned and downloaded.)
"""

import contextlib
import io
import json
import logging
import os
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
PROGRAMS = os.path.join(HERE, "..", "opportunities")
sys.path.insert(0, os.path.join(PROGRAMS, "grants", "scrapers"))
sys.path.insert(0, os.path.join(PROGRAMS, "registry_orchestrator"))

import f4c  # noqa: E402
import updaters  # noqa: E402


def _silence(logger):
    """Drops the file handlers f4c adds at import, so tests write no logs."""
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    logger.addHandler(logging.NullHandler())


_silence(f4c.scraper_logger)
_silence(f4c.failure_logger)

GRANT_URL = "https://site.example/grant/kenya-grant/"
ARTICLE_URL = "https://site.example/questions-and-answers/how-do-i-find-an-investor/"


def card_with(eligibility_line, source=GRANT_URL):
    """A small card with one eligibility line and a source line."""
    return (
        "# Grant Opportunity: Test Grant\n"
        "\n"
        "## Quick Stats\n"
        "- **Organization**: Example Fund\n"
        "- **Focus Area**: General\n"
        "\n"
        "## Eligibility\n"
        f"{eligibility_line}\n"
        "\n"
        "## How to Apply\n"
        f"- **Source**: {source}\n"
    )


MIXED_LINE = (
    "- Eligible Countries: Albania, Latest Grants And Resources In Aruba, "
    "Austria. Eligible applicants include small firms"
)
ARTICLE_CARD = card_with("- Open to all", source=ARTICLE_URL)
KENYA_CARD = card_with(
    "- Eligible Countries: Kenya. Eligible applicants include small firms"
)


class IsArticleTest(unittest.TestCase):
    """Questions-and-answers and sample-proposals pages are articles."""

    def test_questions_and_answers_is_an_article(self):
        """A questions-and-answers address is an article."""
        self.assertTrue(f4c.is_article(ARTICLE_URL))

    def test_sample_proposals_is_an_article(self):
        """A sample-proposals address is an article."""
        self.assertTrue(f4c.is_article("https://site.example/sample-proposals/acme/"))

    def test_grants_and_other_sections_are_not_articles(self):
        """Grant, event and award pages are not articles."""
        for url in (
            "https://site.example/grant/kenya-grant/",
            "https://site.example/events/some-event/",
            "https://site.example/awards-and-prizes/some-prize/",
        ):
            self.assertFalse(f4c.is_article(url), url)

    def test_empty_and_missing_addresses_are_not_articles(self):
        """An empty or missing address is not an article."""
        self.assertFalse(f4c.is_article(""))
        self.assertFalse(f4c.is_article(None))

    def test_words_later_in_the_path_do_not_count(self):
        """questions-and-answers further down the path does not make an article."""
        self.assertFalse(
            f4c.is_article("https://site.example/grant/questions-and-answers/")
        )


class WithCountriesTest(unittest.TestCase):
    """Older cards get their Countries line from the eligibility sentence."""

    def test_names_the_countries_under_focus_area(self):
        """The Countries line goes under Focus Area and nothing else changes."""
        card = card_with(MIXED_LINE)
        named = f4c.with_countries(card)
        expected = card.replace(
            "- **Focus Area**: General\n",
            "- **Focus Area**: General\n- **Countries**: Albania, Aruba, Austria\n",
        )
        self.assertEqual(named, expected)
        without_line = named.replace("- **Countries**: Albania, Aruba, Austria\n", "")
        self.assertEqual(without_line, card)

    def test_brackets_are_left_out(self):
        """Words in brackets are not read as countries."""
        card = card_with(
            "- Eligible Countries: Germany (galleries must be based there). "
            "Eligible applicants include small firms"
        )
        self.assertIn("- **Countries**: Germany\n", f4c.with_countries(card))

    def test_a_second_pass_changes_nothing(self):
        """Running it again on a named card gives the same card."""
        once = f4c.with_countries(card_with(MIXED_LINE))
        self.assertEqual(f4c.with_countries(once), once)

    def test_a_card_without_the_sentence_stays_the_same(self):
        """A card with no eligible-countries sentence is returned as it is."""
        card = card_with("- Open to small firms.")
        self.assertEqual(f4c.with_countries(card), card)


class TidyCardsTest(unittest.TestCase):
    """Article cards move to archived/; grants and other folders stay put."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.grants = Path(self._tmp.name) / "02_grants"
        (self.grants / "sources").mkdir(parents=True)
        (self.grants / "archived").mkdir()

    def test_articles_move_and_grants_are_named(self):
        """The article moves unchanged, the grant gets its Countries line."""
        grant_path = self.grants / "2099-05-01_Kenya_Grant.md"
        article_path = self.grants / "Ongoing_How_Do_I_Find_An_Investor.md"
        grant_path.write_text(KENYA_CARD, encoding="utf-8")
        article_path.write_text(ARTICLE_CARD, encoding="utf-8")

        self.assertEqual(f4c.tidy_cards(self.grants), (1, 1))

        self.assertFalse(article_path.exists())
        archived = self.grants / "archived" / article_path.name
        self.assertEqual(archived.read_text(encoding="utf-8"), ARTICLE_CARD)
        self.assertTrue(grant_path.exists())
        self.assertIn(
            "- **Countries**: Kenya\n", grant_path.read_text(encoding="utf-8")
        )

    def test_sources_and_archived_files_are_not_touched(self):
        """Files under sources/ and archived/ keep their bytes."""
        source_text = (
            "- **Status**: ACTIVE\n"
            "- **URL**: https://site.example\n"
            f"- **Source**: {ARTICLE_URL}\n"
        )
        old_text = KENYA_CARD
        source_file = self.grants / "sources" / "fundsforcompaniesUS.md"
        old_file = self.grants / "archived" / "old.md"
        source_file.write_text(source_text, encoding="utf-8")
        old_file.write_text(old_text, encoding="utf-8")
        (self.grants / "2099-05-01_Kenya_Grant.md").write_text(
            KENYA_CARD, encoding="utf-8"
        )

        f4c.tidy_cards(self.grants)

        self.assertEqual(source_file.read_text(encoding="utf-8"), source_text)
        self.assertEqual(old_file.read_text(encoding="utf-8"), old_text)

    def test_a_second_pass_does_nothing(self):
        """Running tidy again gives (0, 0)."""
        (self.grants / "2099-05-01_Kenya_Grant.md").write_text(
            KENYA_CARD, encoding="utf-8"
        )
        (self.grants / "Ongoing_Article.md").write_text(ARTICLE_CARD, encoding="utf-8")
        f4c.tidy_cards(self.grants)
        self.assertEqual(f4c.tidy_cards(self.grants), (0, 0))


class PublishedFeedTest(unittest.TestCase):
    """After tidying, the published feed leaves out the article and keeps countries."""

    def test_feed_has_the_grant_with_countries_and_no_article(self):
        """The article is absent from the feed and the grant lists its countries."""
        with tempfile.TemporaryDirectory() as tmp:
            grants = Path(tmp) / "02_grants"
            grants.mkdir()
            (grants / "2099-05-01_Kenya_Grant.md").write_text(
                KENYA_CARD, encoding="utf-8"
            )
            (grants / "Ongoing_Article.md").write_text(ARTICLE_CARD, encoding="utf-8")
            f4c.tidy_cards(grants)

            out = Path(tmp) / "published" / "grants.json"
            with contextlib.redirect_stdout(io.StringIO()):
                updaters.update_json_registry(out, grants, "grants")

            items = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(
                [item["slug"] for item in items], ["2099-05-01_Kenya_Grant"]
            )
            self.assertEqual(items[0]["countries"], "Kenya")


class RunTest(unittest.TestCase):
    """run() on a made-up site: one new grant card, no card for the article."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        sources = self.root / "02_grants" / "sources"
        sources.mkdir(parents=True)
        (sources / "fundsforcompaniesUS.md").write_text(
            "- **Status**: ACTIVE\n- **URL**: https://site.example\n", encoding="utf-8"
        )
        for patcher in (
            mock.patch.object(f4c, "BASE_DIR", self.root),
            # Any real connection attempt fails the test.
            mock.patch.object(
                socket.socket, "connect", side_effect=AssertionError("network call")
            ),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_run_writes_one_card_with_countries_and_skips_the_article(self):
        """Only the grant gets a card, with Countries Kenya, Aruba."""
        posts = [
            {
                "id": 101,
                "title": {"rendered": "Kenya Grant"},
                "link": GRANT_URL,
                "date": "2026-12-01T00:00:00",
                "content": {
                    "rendered": "<p>Kenya Grant funds small projects. "
                    "Deadline: May 1, 2099</p>"
                },
                "class_list": [
                    "tag-kenya",
                    "tag-latest-grants-and-resources-in-aruba",
                ],
            },
            {
                "id": 102,
                "title": {"rendered": "How do I find an investor?"},
                "link": ARTICLE_URL,
                "date": "2026-12-02T00:00:00",
                "content": {"rendered": "<p>Ask around.</p>"},
                "class_list": ["tag-kenya"],
            },
        ]
        response = mock.MagicMock()
        response.status_code = 200
        response.json.return_value = posts
        response.headers = {"X-WP-TotalPages": "1"}

        with mock.patch.object(f4c.requests, "Session") as session_cls:
            session = session_cls.return_value
            session.get.return_value = response
            f4c.run()

        session.get.assert_called_once()
        self.assertEqual(
            session.get.call_args.args[0],
            "https://site.example/wp-json/wp/v2/posts",
        )
        cards = sorted((self.root / "02_grants").glob("*.md"))
        self.assertEqual(len(cards), 1)
        text = cards[0].read_text(encoding="utf-8")
        self.assertIn("- **Countries**: Kenya, Aruba", text)
        self.assertIn(f"- **Source**: {GRANT_URL}", text)
        self.assertNotIn(ARTICLE_URL, text)


if __name__ == "__main__":
    unittest.main()
