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


# Vhembe District Municipality (Limpopo) tender adverts.
# WordPress + WP File Download: the "Advertised Tenders" page lists one file
# category per month (data-idcat), and each category's files come from
#   admin-ajax.php?action=wpfd&task=files.display&view=files&id=<cat>
# Each file is one advert PDF (title = tender description). The listing has
# no closing date, so it is read from the PDF (same parser as Musina).

import hashlib
from html import unescape
import os
import re
from datetime import date, datetime

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from musina import extract_text_from_pdf, find_closing_date
from tender_resolver import resolve_card_path, resolve_write_path

BUYER = "Vhembe District Municipality"
AJAX = "https://vhembe.gov.za/wp-admin/admin-ajax.php"
# Ray 2026-12-08: quotations live on their own page, same WP File Download layout.
RFQ_URL = "https://vhembe.gov.za/request-for-quotation/"
MONTHS = (
    "january february march april may june july august september "
    "october november december"
).split()


def recent_month_categories(html, today=None):
    """{cat_id: name} for 'Month YYYY' categories of this or last month."""
    today = today or date.today()
    keep = {(today.year, today.month)}
    keep.add(
        (today.year - 1, 12) if today.month == 1 else (today.year, today.month - 1)
    )
    cats = {}
    for m_cat in re.finditer(
        r'data-idcat="(\d+)"[^>]*>(.*?)<a class="catlink"', html, re.S
    ):
        cid = m_cat.group(1)
        name = re.sub(
            r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", m_cat.group(2)))
        ).strip()
        m = re.fullmatch(r"([A-Za-z]+)\s+(\d{4})", name)
        if m and m.group(1).lower() in MONTHS:
            if (int(m.group(2)), MONTHS.index(m.group(1).lower()) + 1) in keep:
                cats[cid] = name.strip()
    return cats


def tender_id(title):
    key = re.sub(r"[^a-z0-9]", "", title.lower())
    return "vhembe-" + hashlib.sha1(key.encode()).hexdigest()[:10]


def clean_title(text):
    t = re.sub(r"\s+", " ", text or "").strip()
    return re.sub(r"\s*\(\d+\)$", "", t).strip(" .-")  # "(1)" re-upload suffix


def run_sync(tender_dir, sources_dir, generate_md_fn):
    print("[Vhembe] Starting Scraper Sync...")
    source_file = sources_dir / "vhembeZA.md"
    if not source_file.exists():
        return
    content = source_file.read_text(encoding="utf-8")
    u_match = re.search(r"URL\*\*:\s*(https?://\S+)", content)
    f_match = re.search(r"Flag\*\*:\s*([A-Z]{2})", content)
    if not (u_match and f_match):
        return
    page_url, flag = u_match.group(1).strip(), f_match.group(1).strip()
    source_ref = f"sources/{source_file.name}"

    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=Retry(total=4, backoff_factor=2)))
    session.headers.update({"User-Agent": "Mozilla/5.0 RokctAI-Scraper/1.0"})
    today = date.today().isoformat()
    updates = 0
    cats = []
    for url, kind in (
        (page_url, "Request for Bid"),
        (RFQ_URL, "Request for Quotation"),
    ):
        try:
            page = session.get(url, timeout=60)
            page.raise_for_status()
        except Exception as e:
            print(f"  [Error] Vhembe page fetch failed ({url}): {e}")
            continue
        cats += [
            (cid, cname, kind)
            for cid, cname in recent_month_categories(page.text).items()
        ]
    for cid, cname, kind in cats:
        try:
            files = (
                session.get(
                    AJAX,
                    params={
                        "juwpfisadmin": "false",
                        "action": "wpfd",
                        "task": "files.display",
                        "view": "files",
                        "id": cid,
                        "rootcat": cid,
                        "page": 1,
                    },
                    timeout=60,
                )
                .json()
                .get("files", [])
            )
        except Exception as e:
            print(f"  [Error] Vhembe category {cname}: {e}")
            continue
        for f in files:
            try:
                title = clean_title(f.get("post_title"))
                url = f.get("linkdownload") or ""
                if not title or not url:
                    continue
                fid = tender_id(title)
                card_path = resolve_card_path(tender_dir, fid)
                existing = (
                    card_path.read_text(encoding="utf-8")
                    if card_path and card_path.exists()
                    else ""
                )
                if "VERIFIED" in existing:
                    continue
                pub = (
                    datetime.strptime(f.get("created", ""), "%d-%m-%Y")
                    .date()
                    .isoformat()
                )
                m = re.search(r"Closing Date\*\*: (\d{4}-\d{2}-\d{2})", existing)
                closing = (
                    m.group(1) if m else find_closing_date(extract_text_from_pdf(url))
                )
                if closing and closing < today:
                    continue
                release = {
                    "ocid": fid,
                    "date": pub,
                    "tender": {
                        "title": title,
                        "procuringEntity": {"name": BUYER},
                        "procurementMethodDetails": kind,
                        "province": "Limpopo",
                        "deliveryLocation": "Vhembe",
                        "category": "General Procurement",
                        "description": title,
                        "tenderPeriod": {"endDate": closing or "See Documents"},
                        "documents": [{"title": "Advert", "url": url}],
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
                print(f"  [Error] Vhembe file {f.get('post_title')}: {e}")
    print(f"  [+] Vhembe: Updated {updates} items.")
