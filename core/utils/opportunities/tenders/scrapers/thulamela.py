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


# Thulamela Local Municipality (Limpopo) tender adverts.
# The site is custom PHP, not WordPress: /pages/tenders.php has an
# "advertsTable" with one row per advert (PDF link, date uploaded, closing
# date). A tender often has two rows (advert + "FULL TENDER DOCUMENT"), so
# rows are grouped by their cleaned title. Notices (extensions of validity,
# errata, addenda, cancellations) and closed adverts are skipped.

import hashlib
import os
import re
from datetime import date
from urllib.parse import quote, urljoin

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from tender_resolver import resolve_card_path, resolve_write_path

BUYER = "Thulamela Local Municipality"
NOTICE_WORDS = (
    "EXTENSION OF VALIDIT",
    "ERRATUM",
    "ADDENDUM",
    "CANCELLATION",
    "WITHDRAWAL",
)
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def clean_title(text):
    """Advert title without the 'full tender document' tag or upload codes."""
    t = re.sub(r"\s+", " ", text).strip()
    t = re.sub(r"\bFULL TENDER DOCUMENT\b", "", t, flags=re.I)
    t = re.sub(r"-\d{6,}$", "", t.strip())  # trailing upload code
    return t.strip(" .-")


def tender_id(title):
    key = re.sub(r"[^a-z0-9]", "", title.lower())
    return "thulamela-" + hashlib.sha1(key.encode()).hexdigest()[:10]


def parse_adverts(html, page_url, today=None):
    """Return {id: {title, pub, close, docs[(title, url)]}} of open adverts."""
    today = today or date.today().isoformat()
    soup = BeautifulSoup(html, "lxml")
    table = soup.find("table", id="advertsTable")
    found = {}
    if table is None:
        return found
    for row in table.find_all("tr"):
        cells = row.find_all("td")
        link = row.find("a", href=True)
        if len(cells) < 3 or link is None:
            continue
        raw = link.get_text(" ", strip=True)
        pub = cells[1].get_text(strip=True)
        close = cells[2].get_text(strip=True)
        if any(w in raw.upper() for w in NOTICE_WORDS):
            continue
        if not DATE_RE.fullmatch(close) or close < today:
            continue
        title = clean_title(raw)
        if not title:
            continue
        url = quote(urljoin(page_url, link["href"]), safe=":/?&=%")
        fid = tender_id(title)
        item = found.setdefault(
            fid, {"title": title, "pub": pub, "close": close, "docs": []}
        )
        if DATE_RE.fullmatch(pub) and (
            not DATE_RE.fullmatch(item["pub"]) or pub > item["pub"]
        ):
            item["pub"] = pub
        item["close"] = max(item["close"], close)
        doc_title = (
            "Full Tender Document"
            if "FULL TENDER DOCUMENT" in raw.upper()
            else "Advert"
        )
        if (doc_title, url) not in item["docs"]:
            item["docs"].append((doc_title, url))
    return found


SCM_FORMS_URL = "https://www.thulamela.gov.za/pages/scmforms.php"


def parse_scm_forms(html, page_url=SCM_FORMS_URL):
    """[(title, url)] of the forms on the SCM forms page (e.g. the tender
    application form). Every Thulamela tender card links them (Ray 2026-12-08)."""
    soup = BeautifulSoup(html, "lxml")
    forms = []
    for a in soup.find_all("a", href=True):
        if not re.search(r"\.(pdf|docx?|xlsx?)$", a["href"], re.I):
            continue
        title = (
            re.sub(r"\s+", " ", a.get_text(" ", strip=True)).strip(" .") or "SCM Form"
        )
        url = quote(urljoin(page_url, a["href"]), safe=":/?&=%")
        if (title, url) not in forms:
            forms.append((title, url))
    return forms


def run_sync(tender_dir, sources_dir, generate_md_fn):
    print("[Thulamela] Starting Scraper Sync...")
    source_file = sources_dir / "thulamelaZA.md"
    if not source_file.exists():
        return
    content = source_file.read_text(encoding="utf-8")
    u_match = re.search(r"URL\*\*:\s*(https?://[^\s\n]+)", content)
    f_match = re.search(r"Flag\*\*:\s*([A-Z]{2})", content)
    if not u_match or not f_match:
        return
    page_url = u_match.group(1).strip()
    flag = f_match.group(1).strip()
    source_ref = f"sources/{source_file.name}"

    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=Retry(total=5, backoff_factor=2)))
    session.headers.update({"User-Agent": "Mozilla/5.0 RokctAI-Scraper/1.0"})
    try:
        resp = session.get(page_url, timeout=30)
        resp.raise_for_status()
    except Exception as e:
        print(f"  [Error] Thulamela page fetch failed: {e}")
        return

    forms = []
    try:
        f_resp = session.get(SCM_FORMS_URL, timeout=30)
        f_resp.raise_for_status()
        forms = parse_scm_forms(f_resp.text)
    except Exception as e:
        print(f"  [Error] Thulamela SCM forms fetch failed: {e}")

    updates = 0
    for fid, item in parse_adverts(resp.text, page_url).items():
        try:
            card_path = resolve_card_path(tender_dir, fid)
            existing = ""
            if card_path and card_path.exists():
                existing = card_path.read_text(encoding="utf-8")
                if "VERIFIED" in existing:
                    continue
            release = {
                "ocid": fid,
                "date": item["pub"],
                "tender": {
                    "title": item["title"],
                    "procuringEntity": {"name": BUYER},
                    "procurementMethodDetails": "Request for Bid",
                    "province": "Limpopo",
                    "deliveryLocation": "Thulamela",
                    "category": "General Procurement",
                    "description": item["title"],
                    "tenderPeriod": {"endDate": item["close"]},
                    "documents": [
                        {"title": t, "url": u} for t, u in item["docs"] + forms
                    ],
                },
            }
            new_c = generate_md_fn(release, flag, source_ref, existing)
            if [l.strip() for l in existing.splitlines() if l.strip()] != [
                l.strip() for l in new_c.splitlines() if l.strip()
            ]:
                write_path = resolve_write_path(tender_dir, fid)
                tmp_path = write_path.with_name(write_path.name + f".tmp{os.getpid()}")
                with open(tmp_path, "w", encoding="utf-8", newline="\n") as fw:
                    fw.write(new_c)
                os.replace(tmp_path, write_path)
                updates += 1
        except Exception as e:
            print(f"  [Error] Thulamela {fid}: {e}")
    print(f"  [+] Thulamela: Updated {updates} items.")
