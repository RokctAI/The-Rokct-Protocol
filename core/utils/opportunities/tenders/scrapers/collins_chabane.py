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
# Ray 2026-12-08: the MBD bid forms (in the archived years) go on every card.
MBD_FORMS_URL = BASE + "mbd_forms.php"


def parse_mbd_forms(html, page_url=MBD_FORMS_URL):
    """[(title, url)] of the MBD forms, from every year's table."""
    soup = BeautifulSoup(html, "lxml")
    forms = []
    for tr in soup.find_all("tr"):
        a = tr.find("a", href=re.compile(r"\.(pdf|docx?|xlsx?)$", re.I))
        td = tr.find("td")
        if not a or not td:
            continue
        title = re.sub(r"\s+", " ", td.get_text(" ", strip=True)).strip(" .") or "MBD Form"
        url = quote(urljoin(page_url, a["href"]), safe=":/?&=%")
        if url not in [u for _, u in forms]:
            forms.append((title, url))
    return forms


def tender_id(title):
    key = re.sub(r"[^a-z0-9]", "", title.lower())
    return "collinschabane-" + hashlib.sha1(key.encode()).hexdigest()[:10]


def _date(text):
    """YYYY-MM-DD from ISO or written dates ("12 December 2026")."""
    m = DATE_RE.search(text or "")
    if m:
        return m.group(0)
    m = re.search(r"\d{1,2}[ -][A-Za-z]+[ -]\d{2,4}", text or "")
    norm = normalize_date(m.group(0) if m else (text or "").strip()) if text else ""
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


# One advert PDF usually lists several bids in a table (learned from the
# closed 2025/2026 adverts, Ray 2026-12-08): NO | BID NUMBER | PROJECT NAME |
# DOCUMENT AVAILABILITY | PRICE | BRIEFING | GRADING | CLOSING DATE |
# SPECIFIC GOAL | BID ENQUIRIES. Vertically merged cells (closing date, price,
# enquiries) are blank on later rows and carry down from the row above.
# RFQ notices use NOTICE NO | DESCRIPTION | ... | CONTACT PERSON the same way.
_COLS = {
    "number": ("BID NUMBER", "NOTICE NO", "BID NO", "RFQ NO"),
    "name": ("PROJECT NAME", "DESCRIPTION"),
    "available": ("DOCUMENT AVAILABILITY",),
    "price": ("PRICE",),
    "briefing": ("BRIEFING", "COMPULSORY BRIEFING"),
    "grading": ("GRADING",),
    "closing": ("CLOSING DATE",),
    "goal": ("SPECIFIC GOAL",),
    "enquiries": ("BID ENQUIRIES", "CONTACT PERSON", "CONATACT PERSON", "ENQUIRIES"),
}
_CARRY = ("available", "price", "closing", "goal", "enquiries")


def _cell(text):
    return re.sub(r"\s+", " ", (text or "").replace("\n", " ")).strip()


def split_advert(tables):
    """Bids from pdfplumber tables: [{number, name, closing, ...}] or []."""
    bids = []
    for table in tables:
        header, idx = None, {}
        carry = {}
        for row in table:
            cells = [_cell(c) for c in row]
            upper = [c.upper() for c in cells]
            if header is None:
                for key, names in _COLS.items():
                    for i, c in enumerate(upper):
                        if any(c.startswith(n) for n in names):
                            idx.setdefault(key, i)
                if "number" in idx and "name" in idx:
                    header = cells
                else:
                    idx = {}
                continue
            bid = {k: cells[i] if i < len(cells) else "" for k, i in idx.items()}
            if not bid.get("number") or not bid.get("name"):
                continue
            for k in _CARRY:
                if bid.get(k):
                    carry[k] = bid[k]
                elif k in carry:
                    bid[k] = carry[k]
            bids.append(bid)
    return bids


def _advert_bids(session, url):
    """Bids listed inside one advert PDF; [] when it has no text table."""
    import io

    import pdfplumber

    try:
        resp = session.get(url, timeout=60)
        resp.raise_for_status()
        with pdfplumber.open(io.BytesIO(resp.content)) as pdf:
            tables = [t for page in pdf.pages for t in page.extract_tables()]
    except Exception as e:
        print(f"  [Error] Collins Chabane advert {url}: {e}")
        return []
    return split_advert(tables)


def _write(tender_dir, release, flag, source_ref, generate_md_fn):
    fid = release["ocid"]
    card_path = resolve_card_path(tender_dir, fid)
    existing = card_path.read_text(encoding="utf-8") if card_path and card_path.exists() else ""
    if "VERIFIED" in existing:
        return False
    new_c = generate_md_fn(release, flag, source_ref, existing)
    if [l.strip() for l in existing.splitlines() if l.strip()] == [
        l.strip() for l in new_c.splitlines() if l.strip()
    ]:
        return False
    write_path = resolve_write_path(tender_dir, fid)
    tmp = write_path.with_name(write_path.name + f".tmp{os.getpid()}")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fw:
        fw.write(new_c)
    os.replace(tmp, write_path)
    return True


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
    forms = []
    try:
        f_resp = session.get(MBD_FORMS_URL, timeout=60)
        f_resp.raise_for_status()
        forms = parse_mbd_forms(f_resp.text)
    except Exception as e:
        print(f"  [Error] Collins Chabane MBD forms fetch failed: {e}")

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
            bids = _advert_bids(session, item["url"]) or [
                {"number": "", "name": item["title"], "closing": item["close"]}
            ]
            for bid in bids:
                try:
                    closing = _date(bid.get("closing", "")) or item["close"]
                    if closing < date.today().isoformat():
                        continue
                    briefing = bid.get("briefing", "")
                    release = {
                        "ocid": tender_id(bid["number"] or bid["name"]),
                        "date": item["pub"],
                        "tender": {
                            "title": bid["number"] or bid["name"],
                            "procuringEntity": {"name": BUYER},
                            "procurementMethodDetails": kind,
                            "province": "Limpopo",
                            "deliveryLocation": "Collins Chabane",
                            "category": "General Procurement",
                            "description": bid["name"]
                            + (f" (CIDB {bid['grading']})" if bid.get("grading") else ""),
                            "tenderPeriod": {"endDate": closing},
                            "briefingSession": {
                                "isSession": bool(briefing),
                                "compulsory": "COMPULS" in briefing.upper(),
                                "venue": briefing or "N/A",
                            },
                            "contactPerson": {"name": bid.get("enquiries") or "N/A"},
                            "documents": [{"title": "Advert", "url": item["url"]}]
                            + [{"title": t, "url": u} for t, u in forms],
                        },
                    }
                    if _write(tender_dir, release, flag, source_ref, generate_md_fn):
                        updates += 1
                except Exception as e:
                    print(f"  [Error] Collins Chabane {bid.get('number') or bid.get('name')}: {e}")
    print(f"  [+] Collins Chabane: Updated {updates} items.")
