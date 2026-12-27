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

# Copyright 2024 ROKCT INTELLIGENCE (PTY) LTD
# compliance-ignore-file: structural-special-dirs
# These scripts live under .rokct/ ONLY at runtime: initiate.py fetches
# this canonical copy from The-Rokct-Protocol into .rokct/skills/ at the
# start of a workflow run, and end_protocol.py deletes it at the end.
# Nothing here is committed under .rokct/ in this repo (that path is
# gitignored) - this IS the checked-in source, at its permanent,
# allowed location.

import os
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from bs4 import BeautifulSoup
from datetime import datetime
from pathlib import Path
import sys
import re
import time
import logging

# Identify project root
BASE_DIR = Path(__file__).resolve()
while not (BASE_DIR / ".rokct").exists():
    if BASE_DIR.parent == BASE_DIR:
        # No .rokct anywhere up the tree (misconfigured checkout) - fall
        # back to CWD, which CI sets to the repo root, instead of spinning
        # forever at the filesystem root.
        BASE_DIR = Path.cwd()
        break
    BASE_DIR = BASE_DIR.parent

# Setup Logging
LOG_DIR = BASE_DIR / ".rokct" / "agent" / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)

scraper_logger = logging.getLogger("f4c_scraper")
scraper_logger.setLevel(logging.INFO)
fh = logging.FileHandler(LOG_DIR / "f4c_scraper.log")
fh.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))
scraper_logger.addHandler(fh)

failure_logger = logging.getLogger("f4c_failures")
failure_logger.setLevel(logging.ERROR)
ffh = logging.FileHandler(LOG_DIR / "f4c_failures.log")
ffh.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))
failure_logger.addHandler(ffh)


# Old cards re-read per run to fill a missing deadline or apply link.
MAX_REPAIRS = 400


# The site's posts also hold articles: answers to questions ("How do I find an
# investor?") and sample proposals. They are no grants, so they get no card
# (agent queue item 1096).
ARTICLE_PAGE = re.compile(
    r"^https?://[^/]+/(?:questions-and-answers|sample-proposals)/", re.I
)
# What the site puts in front of some of its country tags.
_TAG_WORDS = re.compile(r"^Latest Grants And Resources (?:In|For) ", re.I)


def is_article(source_url):
    return ARTICLE_PAGE.match(source_url or "") is not None


def countries_of(names):
    """Country names as the card and the published feed show them: without the
    site's own words, each once, in the order given."""
    found = []
    for name in names:
        name = _TAG_WORDS.sub("", name.strip())
        if name and name not in found:
            found.append(name)
    return found


def with_countries(card):
    """An older card names its countries only in a sentence ("Eligible
    Countries: India."), which the published feed leaves out. This gives it the
    "Countries" line that new cards have. The rest of the card stays as it is."""
    if re.search(r"^- \*\*Countries\*\*:", card, re.M):
        return card
    said = re.search(r"^- Eligible Countries: (.+)$", card, re.M)
    if not said:
        return card
    words = re.sub(r"\([^)]*\)", "", said.group(1))
    words = re.split(r"\.(?:\s|$)|;", words)[0]
    countries = countries_of(words.split(","))
    if not countries:
        return card
    return re.sub(
        r"^(- \*\*Focus Area\*\*:.*)$",
        lambda m: f"{m.group(1)}\n- **Countries**: {', '.join(countries)}",
        card,
        count=1,
        flags=re.M,
    )


def write_card(path, content):
    """Atomic replace: write a sibling temp file and rename so a crash
    mid-write never leaves a truncated card."""
    tmp_path = path.with_name(path.name + f".tmp{os.getpid()}")
    tmp_path.write_text(content, encoding="utf-8")
    os.replace(tmp_path, path)


def tidy_cards(grants_dir):
    """Puts the cards of articles in archived/, which the feed doesn't publish
    (nothing is deleted), and gives older cards their "Countries" line."""
    moved = named = 0
    for path in sorted(grants_dir.glob("*.md")):
        try:
            card = path.read_text(encoding="utf-8")
            source = re.search(r"\*\*Source\*\*:\s*(\S+)", card)
            if source and is_article(source.group(1)):
                archive = grants_dir / "archived"
                archive.mkdir(exist_ok=True)
                os.replace(path, archive / path.name)
                moved += 1
                continue
            better = with_countries(card)
            if better != card:
                write_card(path, better)
                named += 1
        except Exception as e:
            failure_logger.error(f"Could not tidy {path.name}: {e}")
    scraper_logger.info(
        f"Archived {moved} articles; named the countries on {named} cards."
    )
    return moved, named


def normalize_date(date_str):
    if not date_str:
        return None
    date_str = re.sub(r"[\s-]+", " ", date_str.strip().replace(",", ""))
    for fmt in ("%B %d, %Y", "%B %d %Y", "%d %B %Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(date_str, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def get_existing_cards():
    """Source URL -> (card path, needs_repair) for every grant card.

    A card needs repair (Ray 2026-12-10) when its deadline fell back to
    "Ongoing" or its Applying Link is the source page itself: every grant
    has a closing date, and the source must never be shown as the place to
    apply. Repair re-reads the post and rewrites (or retires) the card."""
    cards = {}
    grants_dir = BASE_DIR / "02_grants"
    if not grants_dir.exists():
        return cards
    for f in grants_dir.glob("*.md"):
        if f.name == "template.md" or f.name == "registry_audit_log.md":
            continue
        try:
            content = f.read_text(encoding="utf-8")
            match = re.search(r"\*\*Source\*\*:\s*(https?://[^\s\n\)]+)", content)
            if match:
                url = match.group(1).strip()
                link = re.search(r"\*\*Applying Link\*\*:\s*(\S+)", content)
                verified = re.search(r"Verification Status\*\*:\s*VERIFIED", content)
                needs_repair = not verified and (
                    re.search(r"\*\*Deadline\*\*:\s*Ongoing", content) is not None
                    or (link is not None and link.group(1).strip() == url)
                )
                cards[url] = (f, needs_repair)
        except:
            continue
    return cards


def get_active_source():
    sources_dir = BASE_DIR / "02_grants" / "sources"
    if not sources_dir.exists():
        scraper_logger.error("02_grants/sources directory not found.")
        return None, None
    for f in sources_dir.glob("*.md"):
        if "fundsforcompanies" in f.name.lower():
            try:
                content = f.read_text(encoding="utf-8", errors="ignore")
            except OSError as e:
                scraper_logger.error(f"Unreadable source card {f.name}: {e}")
                continue
            status_match = re.search(r"Status\*\*:\s*(ACTIVE)", content, re.I)
            url_match = re.search(r"URL\*\*:\s*(https?://[^\s\n]+)", content)
            if status_match and url_match:
                return url_match.group(1).strip(), f.name
    return None, None


def run():
    tidy_cards(BASE_DIR / "02_grants")
    base_url, source_card = get_active_source()
    if not base_url:
        scraper_logger.error("No ACTIVE Funds for Companies source found.")
        return

    api_url = f"{base_url.rstrip('/')}/wp-json/wp/v2/posts"
    existing_cards = get_existing_cards()
    scraper_logger.info(
        f"Loaded {len(existing_cards)} existing cards for deduplication "
        f"({sum(1 for _, r in existing_cards.values() if r)} need a deadline or apply-link repair)."
    )

    session = requests.Session()
    # Retries with backoff on every API call: a transient upstream error
    # (connection reset, 5xx, 429) must not end the whole grants sync.
    session.mount(
        "https://",
        HTTPAdapter(
            max_retries=Retry(
                total=5, backoff_factor=2, status_forcelist=(429, 500, 502, 503, 504)
            )
        ),
    )
    session.headers.update(
        {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }
    )

    new_opportunities = []
    page = 1
    today = datetime.now().strftime("%Y-%m-%d")

    scraper_logger.info(f"Starting WP API scrape of {api_url}")

    fields = "id,title,link,date,content,tags,area,grant-size,grant-duration,class_list"
    # Cards to repair are fetched by slug first (old posts sit deep in the
    # paging), 50 per request; then the newest pages for new cards.
    repair_slugs = [
        u.rstrip("/").rsplit("/", 1)[-1]
        for u, (_, needs) in existing_cards.items()
        if needs
    ][:MAX_REPAIRS]
    repair_batches = [repair_slugs[i : i + 50] for i in range(0, len(repair_slugs), 50)]

    while repair_batches or len(new_opportunities) < 100:
        repairing = bool(repair_batches)
        if repairing:
            params = {
                "slug": ",".join(repair_batches.pop(0)),
                "per_page": 100,
                "_fields": fields,
            }
        else:
            params = {"per_page": 100, "page": page, "_fields": fields}
        try:
            resp = session.get(api_url, params=params, timeout=30)
            if resp.status_code != 200:
                scraper_logger.warning(
                    f"API returned {resp.status_code} for page {page}. Stopping."
                )
                break

            posts = resp.json()
            if not posts:
                if repairing:
                    continue
                break
            if not isinstance(posts, list):
                # WP error payloads are dicts ({"code": ..., "message": ...});
                # schema drift must stop cleanly, not crash mid-parse.
                failure_logger.error(
                    f"Unexpected (non-list) API payload on page {page}: "
                    f"{str(posts)[:200]}"
                )
                break

            total_pages = int(resp.headers.get("X-WP-TotalPages", 1))

            for post in posts:
                try:
                    source_url = post["link"]
                    if is_article(source_url):
                        continue
                    old_card = None
                    if (
                        source_url not in existing_cards
                        and len(new_opportunities) >= 100
                    ):
                        continue
                    if source_url in existing_cards:
                        path, needs_repair = existing_cards[source_url]
                        if not needs_repair:
                            continue
                        # Repair once per run.
                        existing_cards[source_url] = (path, False)
                        old_card = path

                    title = post["title"]["rendered"]
                    raw_content = post["content"]["rendered"]
                    soup = BeautifulSoup(raw_content, "lxml")
                    text_content = soup.get_text(" ", strip=True)

                    # Deadline
                    # Both "Deadline Date: May 1, 2026" and "Deadline: May 1, 2026".
                    deadline_match = re.search(
                        r"Deadline(?: Date)?\s*:\s*(\d{1,2}[\s-]+[A-Z][a-z]+,?[\s-]+\d{4}|[A-Z][a-z]+\s+\d{1,2},?\s+\d{4})",
                        text_content,
                    )
                    deadline = (
                        normalize_date(deadline_match.group(1))
                        if deadline_match
                        else None
                    )
                    if deadline and deadline < today:
                        if old_card is not None and old_card.exists():
                            old_card.unlink()
                            scraper_logger.info(f"Retired closed card: {old_card.name}")
                        continue

                    # Funding - FIXED: escaped $ sign
                    funding = "Unspecified"
                    funding_patterns = [
                        r"(?:grant funding from|funding from|funding available for this topic is|grants of|up to|maximum of|investment of up to|budget of|allocated|prizes range from|award is|contribution is|prize of|receive funding of|funding of up to|funding of|receive a grant of|funding support of up to)\s*(?:€|\$|£|EUR|USD|CAD|AUD|PLN|SEK|NOK|DKK)\s?[\d,.]+\s?(?:million|billion|m|b)?\s?(?:to|-)?\s?(?:€|\$|£|EUR|USD|CAD|AUD|PLN|SEK|NOK|DKK)?\s?[\d,.]+\s?(?:million|billion|m|b)?",
                        r"(?:€|\$|£|EUR|USD|CAD|AUD|PLN|SEK|NOK|DKK)\s?[\d,.]+\s?(?:million|billion|m|b)?",
                        r"[\d,.]+\s?(?:million|billion|m|b)?\s?(?:€|\$|£|EUR|USD|CAD|AUD|PLN|SEK|NOK|DKK)",
                    ]
                    for pattern in funding_patterns:
                        match = re.search(pattern, text_content, re.I)
                        if match:
                            funding = match.group(0).strip()
                            funding = re.sub(r"[.\s]+$", "", funding)
                            break

                    # Applying Link
                    applying_link = source_url
                    applying_org_candidate = "Unspecified"
                    blacklist = [
                        "fundsforngos",
                        "statcounter",
                        "cookiedatabase",
                        "facebook",
                        "twitter",
                        "linkedin",
                        "instagram",
                        "youtube",
                        "quora",
                        # Trackers and widgets only: a funder's own site
                        # (startup.google.com) is the real apply link.
                        "googletagmanager",
                        "google-analytics",
                        "googleapis",
                        "googlesyndication",
                        "apps.apple.com",
                        "eepurl.com",
                        "wordpress.org",
                        "cookieconsent",
                        "managed-consent",
                        "mailchimp",
                    ]

                    # Check .OP_content specifically
                    op_content = soup.find(class_="OP_content")
                    if op_content:
                        all_op_links = op_content.find_all("a", href=True)
                        valid_op_links = [
                            l
                            for l in all_op_links
                            if not any(b in l["href"].lower() for b in blacklist)
                        ]
                        if valid_op_links:
                            # Official link is usually the last one in .OP_content
                            applying_link = valid_op_links[-1]["href"]
                            applying_org_candidate = (
                                valid_op_links[-1].get_text().strip()
                            )

                    # Fallback vicinity search near info markers
                    if applying_link == source_url:
                        official_marker = soup.find(
                            string=re.compile(
                                r"For more information|visit|official website|Apply Here",
                                re.I,
                            )
                        )
                        if official_marker:
                            parent = official_marker.parent
                            links = parent.find_all(
                                "a", href=True
                            ) or parent.parent.find_all("a", href=True)
                            for l in links:
                                if not any(b in l["href"].lower() for b in blacklist):
                                    applying_link = l["href"]
                                    applying_org_candidate = l.get_text().strip()
                                    break

                    # Never point applicants at the source page: no official
                    # link found means no apply link on the card.
                    if applying_link == source_url:
                        applying_link = "N/A"

                    # Organization detection
                    org = "Unspecified"
                    known_orgs = [
                        "European Commission",
                        "Innovate UK",
                        "United Nations",
                        "UNDP",
                        "World Bank",
                        "Global Environment Facility",
                        "African Development Bank",
                        "Asian Development Bank",
                        "UNESCO",
                        "USAID",
                        "UK Research and Innovation",
                        "Foundations",
                        "National Geographic",
                        "Google",
                        "Microsoft",
                        "Monttu Ventures",
                        "Łódź Special Economic Zone",
                        "Portuguese Foundation for Science and Technology",
                        "FCT",
                        "Lundbeck Foundation",
                        "Barclays Eagle Labs",
                        "MG Motor",
                        "Nasscom",
                        "HKEX",
                        "EIT Food",
                        "EIT Manufacturing",
                        "European Space Agency",
                        "ESA",
                        "Department for Energy Security and Net Zero",
                        "Innovate UK",
                        "Horizon Europe",
                        "Startup Spark",
                    ]
                    for known in known_orgs:
                        if known.lower() in text_content.lower():
                            org = known
                            break

                    if org == "Unspecified":
                        # Look for specific phrases anywhere
                        # "X leads this initiative", "X manages the call", "X announced by"
                        lead_match = re.search(
                            r"([^.]{5,100}?)\s+(?:leads this initiative|leads the initiative|manages the program|administers|announced the|launched the|has launched)",
                            text_content,
                            re.I,
                        )
                        if lead_match:
                            cand = lead_match.group(1).strip()
                            if not any(
                                kw in cand.lower()
                                for kw in [
                                    "this",
                                    "programme",
                                    "program",
                                    "initiative",
                                    "call",
                                ]
                            ):
                                org = cand

                    if org == "Unspecified" or org == "FCT":
                        if (
                            applying_org_candidate != "Unspecified"
                            and len(applying_org_candidate) > 2
                            and len(applying_org_candidate) < 100
                        ):
                            if not any(
                                kw in applying_org_candidate.lower()
                                for kw in [
                                    "click here",
                                    "apply",
                                    "website",
                                    "link",
                                    "portal",
                                    "page",
                                    "here",
                                    "visit",
                                    "read more",
                                    "GOV.UK",
                                ]
                            ):
                                # Favor existing full name over abbreviation
                                if (
                                    org == "FCT"
                                    and "Portuguese Foundation"
                                    in applying_org_candidate
                                ):
                                    org = applying_org_candidate
                                elif org == "Unspecified":
                                    org = applying_org_candidate

                    if org == "Unspecified":
                        # Try sentence parsing
                        cleaned_text = re.sub(
                            r"Deadline Date:\s*[A-Z][a-z]+\s+\d{1,2},?\s+\d{4}",
                            "",
                            text_content,
                        ).strip()
                        cleaned_text = re.sub(
                            r"^(The|In collaboration with|Under the|Through the)\s+",
                            "",
                            cleaned_text,
                            flags=re.I,
                        )
                        # Broad look for subjects preceding actions
                        org_match = re.search(
                            r"^([^.]{5,150}?)\s+(?:is|has|invites|announces|seeking|accepting|launched|announced|leads|offers|provides)",
                            cleaned_text,
                        )
                        if org_match:
                            cand = org_match.group(1).strip()
                            cand = re.split(
                                r"\s+(is|has|invites|leads|offers|provides)\s+",
                                cand,
                                flags=re.I,
                            )[0].strip()
                            if len(cand) > 100:
                                cand = cand.split(",")[0].strip()
                            # If cand looks like a grant name, don't use it yet if we have other options
                            if not any(
                                kw in cand.lower()
                                for kw in [
                                    "call for",
                                    "apply now",
                                    "grant opportunity",
                                    "opportunity to",
                                ]
                            ):
                                org = cand

                    if org == "Unspecified" and ":" in title:
                        potential = title.split(":")[0].strip()
                        potential = re.sub(
                            r"^(Open Call|Apply Now|Applications open|CFPs|RFAs|CFAs|RFPs|Nominations open|Entries Open)\s*:?\s*",
                            "",
                            potential,
                            flags=re.I,
                        ).strip()
                        if len(potential) > 3 and len(potential) < 60:
                            org = potential

                    # Eligibility
                    countries = [
                        c.replace("tag-", "").replace("-", " ").title()
                        for c in post.get("class_list", [])
                        if c.startswith("tag-")
                    ]
                    countries = countries_of(countries)
                    country_str = ", ".join(countries)
                    countries_line = (
                        f"\n- **Countries**: {country_str}" if country_str else ""
                    )
                    eligibility = (
                        f"Eligible Countries: {country_str}. " if country_str else ""
                    )
                    elig_patterns = [
                        r"Any legal entity[^.]+\.",
                        r"Eligibility\s*[:\s]\s*([^.]+)",
                        r"Eligible applicants include\s*([^.]+)",
                        r"Open to\s*([^.]+)",
                        r"Applications are invited from\s*([^.]+)",
                    ]
                    for pattern in elig_patterns:
                        match = re.search(pattern, text_content, re.I)
                        if match:
                            eligibility += match.group(0).strip()
                            break
                    if not eligibility:
                        eligibility = "See source for details."

                    safe_title = (
                        re.sub(r"[^\w\s-]", "", title).strip().replace(" ", "_")
                    )
                    date_prefix = deadline if deadline else "Ongoing"
                    filename = f"{date_prefix}_{safe_title}.md"
                    if len(filename) > 100:
                        filename = filename[:97] + ".md"

                    # Data completeness: a card whose extraction fell back to
                    # defaults must say so on the card itself, not only in a log —
                    # otherwise it reads identically to a fully-extracted one.
                    missing = []
                    if not title.strip():
                        missing.append("title")
                    if not deadline:
                        missing.append(
                            "deadline ('Ongoing' is an extraction fallback, not verified)"
                        )
                    if funding == "Unspecified":
                        missing.append("funding amount")
                    if org == "Unspecified":
                        missing.append("organization")
                    completeness = (
                        f"INCOMPLETE — missing: {', '.join(missing)}"
                        if missing
                        else "COMPLETE"
                    )

                    card_content = f"""# Grant Opportunity: {title}

## Quick Stats
- **Organization**: {org}
- **Deadline**: {deadline if deadline else "Ongoing"}
- **Funding Amount**: {funding}
- **Focus Area**: General{countries_line}

## Eligibility
- {eligibility}

## Description
{title} - Refer to source for full description.

## How to Apply
- **Applying Link**: {applying_link}
- **Source**: {source_url}
- **Source Card**: sources/{source_card}

## Audit & Status
- **Verification Status**: UNVERIFIED
- **Data Completeness**: {completeness}
- **Last Verified**: {today}
"""
                    filepath = BASE_DIR / "02_grants" / filename

                    # Verified-status guard: dedup above is by Source URL, so a
                    # filename collision here means an existing card (possibly
                    # re-sourced or manually verified). Never overwrite a card a
                    # human has marked VERIFIED with a fresh UNVERIFIED scrape —
                    # un-verifying is an explicit manual action only.
                    if filepath.exists():
                        try:
                            existing_card = filepath.read_text(encoding="utf-8")
                        except Exception:
                            existing_card = ""
                        if re.search(
                            r"Verification Status\*\*:\s*VERIFIED", existing_card
                        ):
                            scraper_logger.info(
                                f"Skipped overwrite of VERIFIED card: {filename}"
                            )
                            continue

                    write_card(filepath, card_content)
                    if (
                        old_card is not None
                        and old_card != filepath
                        and old_card.exists()
                    ):
                        old_card.unlink()
                    scraper_logger.info(f"Created card: {filename}")
                    if old_card is None:
                        new_opportunities.append(source_url)
                    if org == "Unspecified" or funding == "Unspecified":
                        scraper_logger.warning(
                            f"Card {filename} has unspecified fields (Org: {org}, Funding: {funding})."
                        )
                except Exception as e:
                    # Per-item isolation: one malformed post (schema
                    # drift, unwritable card) logs and skips - it must
                    # never abort the rest of the page or the run.
                    failure_logger.error(
                        f"Skipping post {post.get('id', '?') if isinstance(post, dict) else '?'}: {e}"
                    )
                    continue

            if repairing:
                continue
            if page >= total_pages:
                break
            page += 1
        except Exception as e:
            failure_logger.error(f"Error on API page {page}: {e}")
            break
    scraper_logger.info(
        f"Scrape completed. Created {len(new_opportunities)} new cards."
    )


if __name__ == "__main__":
    run()
