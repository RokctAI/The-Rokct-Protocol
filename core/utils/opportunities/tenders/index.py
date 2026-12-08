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

import sys
import re
import shutil
from pathlib import Path
from datetime import datetime

# Add internal paths to sys.path
current_dir = Path(__file__).parent
sys.path.append(str(current_dir / "api"))
sys.path.append(str(current_dir / "scrapers"))

import etenders_site
import musina
import thulamela
import vhembe
import collins_chabane
import thulamela_idp

# Walk up to the real repo root instead of a fixed parent-count: this script
# is invoked from more than one on-disk depth (the canonical
# .rokct/skills/.rok/opportunities_registry/scripts/ path, and the
# self-relocated .rokct/tmp/opportunities/ cache path used by
# registry_orchestrator/index.py's wrapper), and a fixed .parent chain
# silently lands one level short (inside .rokct/) for the latter.
BASE_DIR = Path(__file__).resolve()
while not (BASE_DIR / ".rokct").exists():
    BASE_DIR = BASE_DIR.parent
TENDER_DIR = BASE_DIR / "03_tenders"
SOURCES_DIR = TENDER_DIR / "sources"


def generate_md(release, flag, source_ref, existing_content=""):
    """Universal Markdown Generator with AI Preservation."""
    tender = release.get("tender", {})
    ocid = release.get("ocid")

    # --- BASIC DATA GENERATION ---
    title = tender.get("title", "Untitled Opportunity")
    institution = tender.get("procuringEntity", {}).get("name", "Unknown")
    t_type = tender.get(
        "procurementMethodDetails", tender.get("mainProcurementCategory", "Tender")
    )
    province = tender.get("province", "National")
    published = release.get("date", "")[:10]
    closing = (tender.get("tenderPeriod", {}).get("endDate", "") or "").replace(
        "T", " "
    )[:16]
    location = tender.get("deliveryLocation", "See Documents")
    category = tender.get("category", "General")
    description = tender.get("description", "No description provided.")

    # Briefing
    briefing = tender.get("briefingSession", {})
    has_briefing = "Yes" if briefing.get("isSession") else "No"
    compulsory = "Yes" if briefing.get("compulsory") else "No"
    b_date = (
        briefing.get("date", "N/A").replace("T", " ")[:16]
        if briefing.get("date")
        else "N/A"
    )
    b_venue = briefing.get("venue", "N/A")
    b_teams = briefing.get("teamsLink") or "N/A"

    # eTenders site extras (Ray 2026-12-08). Absent for scraped sources.
    site = tender.get("site") or {}

    def _yn(v):
        return "Yes" if v else "No"

    site_stats = ""
    if site:
        site_stats = (
            f"- **eSubmission**: {_yn(site.get('eSubmission'))}\n"
            f"- **Two Envelope Submission**: {_yn(site.get('twoEnvelopeSubmission'))}\n"
            f"- **Validity Days**: {site.get('validityDays') or 'N/A'}\n"
            f"- **Category ID**: {site.get('categoryId') or 'N/A'}\n"
            f"- **Department ID**: {site.get('departmentId') or 'N/A'}\n"
            f"- **Province ID**: {site.get('provinceId') or 'N/A'}\n"
        )
    conditions_md = (
        f"\n## Conditions\n{site.get('conditions')}\n" if site.get("conditions") else ""
    )

    # Documents
    raw_docs = tender.get("documents", [])
    processed_docs = sorted(
        [(doc.get("title", "Document"), doc.get("url", "#")) for doc in raw_docs],
        key=lambda x: (x[0], x[1]),
    )
    docs_md = (
        "".join([f"    - [{t}]({u})\n" for t, u in processed_docs])
        or "    - No documents listed.\n"
    )
    direct_link = (
        processed_docs[0][1]
        if processed_docs
        else "https://www.etenders.gov.za/Home/opportunities?id=1"
    )

    # --- DATA COMPLETENESS ---
    # A scraped card missing required fields must say so visibly instead of
    # reading identically to a complete one ('Untitled Opportunity' with the
    # generic etenders link looked like a real card).
    missing = []
    if not tender.get("title"):
        missing.append("title")
    if not closing or closing.startswith("See Documents"):
        missing.append("closing date")
    if not re.match(r"\d{4}-\d{2}-\d{2}", published):
        missing.append("publication date")
    if not processed_docs:
        missing.append("source link")
    completeness = (
        f"INCOMPLETE — missing: {', '.join(missing)}" if missing else "COMPLETE"
    )

    # --- AI SECTION PRESERVATION ---
    # Default Checklist
    ai_section = """## AI Checklist
<!-- This section is populated during enrichment. -->
- [ ] Review Tender Documents | 1
- [ ] Prepare Initial Response | 3
"""
    # If the card exists and has an AI section, preserve the enriched tasks.
    if "## AI Checklist" in existing_content:
        # Extract everything from the checklist header to the end
        match = re.search(r"(## AI Checklist[\s\S]*)$", existing_content)
        if match:
            ai_section = match.group(1).strip() + "\n"

    # --- FINAL ASSEMBLY ---
    return f"""# Tender Opportunity: {title}

## Quick Stats
- **Tender Number**: {ocid}
- **Institution**: {institution}
- **Source Card**: {source_ref}
- **Flag**: {flag}
- **Tender Type**: {t_type}
- **Province**: {province}
- **Date Published**: {published}
- **Closing Date**: {closing}
- **Place Required**: {location}
{site_stats}
## Detailed Description
### Category
{category}

### Tender Description
{description}

## Briefing Session
- **Is there a briefing session?**: {has_briefing}
- **Is it compulsory?**: {compulsory}
- **Briefing Date and Time**: {b_date}
- **Briefing Venue**: {b_venue}
- **Briefing Teams Link**: {b_teams}
{conditions_md}
## Enquiries
- **Contact Person**: {tender.get("contactPerson", {}).get("name", "N/A")}
- **Email**: {tender.get("contactPerson", {}).get("email", "N/A")}
- **Telephone**: {tender.get("contactPerson", {}).get("telephoneNumber", "N/A")}

## Documents & Links
- **Direct Link**: {direct_link}
- **Tender Documents**:
{docs_md}

## Audit & Status
- **Status**: ACTIVE
- **Data Completeness**: {completeness}
- **Last Verified**: {datetime.now().strftime("%Y-%m-%d")}

{ai_section}"""


# --- CROSS-SOURCE DEDUPE ---
# One tender, one card (Ray 2026-12-08). eTenders is the trusted source (buyer
# profile and more), so when a scraped card (any source other than eTenders)
# has the same buyer and tender number as an eTenders card, the scraped card
# is removed. Numbers must match exactly after dropping case and punctuation,
# so "RFQ25" never matches "25-2026/27".
def _norm(value):
    return re.sub(r"[^a-z0-9]", "", (value or "").lower())


def _card_keys(text):
    """(is_etenders, {match keys}) for a card's text, or None.

    Keys are (buyer, "no:" + tender number) and (buyer, "desc:" + description).
    The description key catches sites like Thulamela whose adverts carry no
    bid number but the same wording as the eTenders listing.
    """
    title = re.search(r"^# Tender Opportunity: (.+)$", text, re.M)
    buyer = re.search(r"^- \*\*Institution\*\*: (.+)$", text, re.M)
    source = re.search(r"^- \*\*Source Card\*\*: (.+)$", text, re.M)
    desc = re.search(r"^### Tender Description\n(.+)$", text, re.M)
    if not (title and buyer and source):
        return None
    is_etenders = "etenders" in source.group(1).lower()
    b = _norm(buyer.group(1))
    if not b:
        return None
    keys = set()
    # eTenders titles are the bid number; scraped titles start with it.
    number = title.group(1).strip()
    if not is_etenders:
        number = number.split()[0] if number.split() else ""
    n = _norm(number)
    if n and re.search(r"\d", n):
        keys.add((b, "no:" + n))
    d = _norm(desc.group(1)) if desc else ""
    if len(d) >= 20:
        keys.add((b, "desc:" + d))
    return is_etenders, keys


def dedupe_cards(tender_dir):
    """Remove scraped cards that duplicate an eTenders card. Returns count."""
    tender_dir = Path(tender_dir)
    cards = [
        c
        for c in tender_dir.glob("**/*.md")
        if c.parent == tender_dir or c.stem == c.parent.name
    ]
    etenders_keys, scraped = set(), []
    for card in cards:
        try:
            parsed = _card_keys(card.read_text(encoding="utf-8"))
        except OSError:
            continue
        if parsed is None:
            continue
        is_etenders, keys = parsed
        if is_etenders:
            etenders_keys |= keys
        else:
            scraped.append((card, keys))
    removed = 0
    for card, keys in scraped:
        if not keys & etenders_keys:
            continue
        target = card.parent if card.parent != tender_dir else card
        print(f"  [Dedupe] {target.name} is on eTenders already; removed.")
        if target.is_dir():
            shutil.rmtree(target)
        else:
            target.unlink()
        removed += 1
    return removed


if __name__ == "__main__":
    print(f"[{datetime.now().strftime('%H:%M:%S')}] --- Tender Engine (AI-Aware) ---")

    # Each sub-sync is isolated: an unexpected crash in one source must not
    # abort the other, nor fail the workflow step (the sync-engine step runs
    # the grants and equity fetchers after this script under bash -e, so an
    # uncaught exception here used to cancel those syncs entirely).
    # Run API Sync (eTenders site API, all open tenders)
    try:
        etenders_site.run_sync(TENDER_DIR, SOURCES_DIR, generate_md)
    except Exception as e:
        print(f"  [Error] eTenders sync crashed: {e}")

    # Run Scrapers (Musina)
    try:
        musina.run_sync(TENDER_DIR, SOURCES_DIR, generate_md)
    except Exception as e:
        print(f"  [Error] Musina sync crashed: {e}")

    # Run Scrapers (Thulamela)
    try:
        thulamela.run_sync(TENDER_DIR, SOURCES_DIR, generate_md)
    except Exception as e:
        print(f"  [Error] Thulamela sync crashed: {e}")

    # Run Scrapers (Vhembe, Collins Chabane)
    for scraper in (vhembe, collins_chabane):
        try:
            scraper.run_sync(TENDER_DIR, SOURCES_DIR, generate_md)
        except Exception as e:
            print(f"  [Error] {scraper.__name__} sync crashed: {e}")

    # Planned projects from Thulamela's IDP capital budget (pilot), matched
    # to open Thulamela tenders for an estimated value. Runs after the
    # scrapers so today's cards are matched.
    try:
        thulamela_idp.run_sync(TENDER_DIR)
    except Exception as e:
        print(f"  [Error] Thulamela IDP sync crashed: {e}")

    try:
        dedupe_cards(TENDER_DIR)
    except Exception as e:
        print(f"  [Error] Dedupe crashed: {e}")

    print(f"[{datetime.now().strftime('%H:%M:%S')}] Sync Complete.")
