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


# Collins Chabane Local Municipality (Limpopo) tender adverts.
# Custom PHP site. advertised_tenders.php has an "activeTendersTable" with
# Description | Date Uploaded | Closing Date | Document (PDF under document/).
# rfq.php holds quotation notices in the same kind of table. Rows past their
# closing date are skipped.

import hashlib
import os
import re
from datetime import date
from urllib.parse import quote, urljoin

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from musina import normalize_date
from tender_resolver import resolve_card_path, resolve_write_path

BUYER = "Collins Chabane Local Municipality"
BASE = "https://www.collinschabane.gov.za/"
# Ray 2026-12-08: multi-year tenders and 7-day notices are tender sections too.
PAGES = (
    ("advertised_tenders.php", "Request for Bid"),
    ("multi_year_tenders.php", "Request for Bid (Multi-Year)"),
    ("sevendays_notices.php", "7-Day Notice"),
    ("rfq.php", "Request for Quotation"),
)
NOTICE_WORDS = ("ERRATUM", "EXTENSION OF VALIDIT", "ADDENDUM", "CANCELLATION", "WITHDRAWAL")
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def tender_id(title):
    key = re.sub(r"[^a-z0-9]", "", title.lower())
    return "collinschabane-" + hashlib.sha1(key.encode()).hexdigest()[:10]


def _date(text):
    """YYYY-MM-DD from ISO or written dates ("12 December 2026")."""
    m = DATE_RE.search(text or "")
    if m:
        return m.group(0)
    norm = normalize_date((text or "").strip()) if text else ""
    return norm if norm and DATE_RE.fullmatch(norm) else ""


def parse_rows(html, page_url, today=None):
    """[{title, pub, close, url}] for open rows of every table on the page."""
    today = today or date.today().isoformat()
    soup = BeautifulSoup(html, "lxml")
    out = []
    for table in soup.find_all("table"):
        heads = [th.get_text(" ", strip=True).lower() for th in table.find_all("th")]
        if not heads or "description" not in heads[0]:
            continue
        for row in table.find_all("tr"):
            cells = row.find_all("td")
            link = row.find("a", href=True)
            if not cells or link is None:
                continue
            title = re.sub(r"\s+", " ", cells[0].get_text(" ", strip=True)).strip(" .")
            texts = [c.get_text(" ", strip=True) for c in cells]
            pub = _date(texts[1]) if len(texts) > 2 else ""
            close = _date(texts[2]) if len(texts) > 3 else ""
            if not title or (close and close < today):
                continue
            if any(w in title.upper() for w in NOTICE_WORDS):
                continue
            url = quote(urljoin(page_url, link["href"]), safe=":/?&=%")
            out.append({"title": title, "pub": pub, "close": close, "url": url})
    return out


def run_sync(tender_dir, sources_dir, generate_md_fn):
    print("[Collins Chabane] Starting Scraper Sync...")
    source_file = sources_dir / "collinschabaneZA.md"
    if not source_file.exists():
        return
    content = source_file.read_text(encoding="utf-8")
    f_match = re.search(r"Flag\*\*:\s*([A-Z]{2})", content)
    if not f_match:
        return
    flag, source_ref = f_match.group(1).strip(), f"sources/{source_file.name}"

    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=Retry(total=4, backoff_factor=2)))
    session.headers.update({"User-Agent": "Mozilla/5.0 RokctAI-Scraper/1.0"})
    updates = 0
    for page, kind in PAGES:
        url = BASE + page
        try:
            resp = session.get(url, timeout=60)
            resp.raise_for_status()
        except Exception as e:
            print(f"  [Error] Collins Chabane {page}: {e}")
            continue
        for item in parse_rows(resp.text, url):
            # Rows without a closing date are old notices, not open tenders.
            if not item["close"]:
                continue
            try:
                fid = tender_id(item["title"])
                card_path = resolve_card_path(tender_dir, fid)
                existing = card_path.read_text(encoding="utf-8") if card_path and card_path.exists() else ""
                if "VERIFIED" in existing:
                    continue
                release = {
                    "ocid": fid,
                    "date": item["pub"],
                    "tender": {
                        "title": item["title"],
                        "procuringEntity": {"name": BUYER},
                        "procurementMethodDetails": kind,
                        "province": "Limpopo",
                        "deliveryLocation": "Collins Chabane",
                        "category": "General Procurement",
                        "description": item["title"],
                        "tenderPeriod": {"endDate": item["close"]},
                        "documents": [{"title": "Advert", "url": item["url"]}],
                    },
                }
                new_c = generate_md_fn(release, flag, source_ref, existing)
                if [l.strip() for l in existing.splitlines() if l.strip()] != [
                    l.strip() for l in new_c.splitlines() if l.strip()
                ]:
                    write_path = resolve_write_path(tender_dir, fid)
                    tmp = write_path.with_name(write_path.name + f".tmp{os.getpid()}")
                    with open(tmp, "w", encoding="utf-8", newline="\n") as fw:
                        fw.write(new_c)
                    os.replace(tmp, write_path)
                    updates += 1
            except Exception as e:
                print(f"  [Error] Collins Chabane {item['title']}: {e}")
    print(f"  [+] Collins Chabane: Updated {updates} items.")
