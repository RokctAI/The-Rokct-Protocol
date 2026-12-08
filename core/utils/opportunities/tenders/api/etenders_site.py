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


# eTenders site API: every OPEN tender in one paged list.
# GET https://www.etenders.gov.za/Home/PaginatedTenderOpportunities
#     ?draw=1&start=N&length=200&status=1
# returns {recordsTotal, data:[...]} (1,929 open on 2026-12-08). Ten requests
# cover the whole open list, where the OCDS walk took hours and timed out.
# The site's `id` is the OCDS release number, so cards keep their
# ocds-9t57fa-<id> names. Ray's field picks (2026-12-08): description,
# conditions, eSubmission, ALL support documents, briefing details, validity,
# category/department/province IDs. No rand value: the API has none, and the
# value will later be estimated from award history in the corpus.

import os
import re
import time

import requests
from requests.adapters import HTTPAdapter
from urllib.parse import quote
from urllib3.util.retry import Retry

from tender_resolver import resolve_card_path, resolve_write_path

PAGE_SIZE = 200
OCID_PREFIX = "ocds-9t57fa"
DOWNLOAD_URL = "https://www.etenders.gov.za/home/Download?blobName={blob}&downloadedFileName={name}"
TEAMS_RE = re.compile(r"https://teams\.(?:microsoft|live)\.com/\S+", re.I)


def _session():
    s = requests.Session()
    s.mount(
        "https://",
        HTTPAdapter(
            max_retries=Retry(
                total=4,
                backoff_factor=2,
                status_forcelist=(429, 500, 502, 503, 504),
                allowed_methods=("GET",),
            )
        ),
    )
    s.headers.update({"User-Agent": "Mozilla/5.0 RokctAI-Sync/1.0"})
    return s


def _config(sources_dir):
    card = sources_dir / "etendersZA.md"
    if not card.exists():
        return None
    text = card.read_text(encoding="utf-8", errors="ignore")
    u = re.search(r"URL\*\*:\s*(https?://\S+)", text)
    f = re.search(r"Flag\*\*:\s*([A-Z]{2})", text)
    if not (u and f):
        return None
    return {
        "url": u.group(1).strip(),
        "flag": f.group(1).strip(),
        "ref": f"sources/{card.name}",
    }


def fetch_open(session, url):
    """Every open tender from the paged site API."""
    rows, start, total = [], 0, None
    while total is None or start < total:
        resp = session.get(
            url,
            params={"draw": 1, "start": start, "length": PAGE_SIZE, "status": 1},
            timeout=120,
        )
        resp.raise_for_status()
        payload = resp.json()
        total = int(payload.get("recordsTotal") or 0)
        page = payload.get("data") or []
        if not page:
            break
        rows.extend(page)
        start += len(page)
        time.sleep(0.5)
    return rows, total


def _clean(text):
    text = re.sub(
        r"\s+", " ", (text or "").replace("\r", " ").replace("\n", " ")
    ).strip()
    return "" if text.upper() in ("N/A", "NA", "NONE") else text


def _documents(row):
    docs = []
    for d in row.get("supportDocument") or []:
        if d.get("active") is False or not d.get("supportDocumentID"):
            continue
        name = d.get("fileName") or "Document"
        blob = f"{d['supportDocumentID']}{d.get('extension') or ''}"
        docs.append(
            {"title": name, "url": DOWNLOAD_URL.format(blob=blob, name=quote(name))}
        )
    return docs


def to_release(row):
    """Site row -> the release shape generate_md renders."""
    num = row.get("id")
    venue = _clean(row.get("briefingVenue"))
    teams = TEAMS_RE.search(row.get("briefingVenue") or "")
    place = ", ".join(
        p
        for p in (_clean(row.get(k)) for k in ("streetname", "surburb", "town", "code"))
        if p
    )
    return {
        "ocid": f"{OCID_PREFIX}-{num}",
        "date": (row.get("date_Published") or "")[:10],
        "tender": {
            "title": _clean(row.get("tender_No")) or f"{OCID_PREFIX}-{num}",
            "description": _clean(row.get("description")) or "No description provided.",
            "procuringEntity": {
                "name": _clean(row.get("department") or row.get("organ_of_State"))
                or "Unknown"
            },
            "procurementMethodDetails": _clean(row.get("type")) or "Tender",
            "province": _clean(row.get("province")) or "National",
            "deliveryLocation": place or "See Documents",
            "category": _clean(row.get("category")) or "General",
            "tenderPeriod": {"endDate": row.get("closing_Date") or ""},
            "briefingSession": {
                "isSession": bool(row.get("briefingSession")),
                "compulsory": bool(row.get("briefingCompulsory")),
                "date": row.get("compulsory_briefing_session") or "",
                "venue": venue or "N/A",
                "teamsLink": teams.group(0).rstrip(").,;") if teams else "",
            },
            "contactPerson": {
                "name": _clean(row.get("contactPerson")) or "N/A",
                "email": _clean(row.get("email")) or "N/A",
                "telephoneNumber": _clean(row.get("telephone")) or "N/A",
            },
            "documents": _documents(row),
            "site": {
                "conditions": _clean(row.get("conditions")),
                "eSubmission": bool(row.get("eSubmission")),
                "twoEnvelopeSubmission": bool(row.get("twoEnvelopeSubmission")),
                "validityDays": row.get("validity"),
                "categoryId": row.get("categoriesID"),
                "departmentId": row.get("departmentsID"),
                "provinceId": row.get("provincesID"),
            },
        },
    }


def _write_card(tender_dir, cfg, release, generate_md_fn):
    ocid = release["ocid"]
    card_path = resolve_card_path(tender_dir, ocid)
    existing = ""
    if card_path and card_path.exists():
        existing = card_path.read_text(encoding="utf-8", errors="ignore")
        if "VERIFIED" in existing:
            return False
    new_c = generate_md_fn(release, cfg["flag"], cfg["ref"], existing)
    if [l.strip() for l in existing.splitlines() if l.strip()] == [
        l.strip() for l in new_c.splitlines() if l.strip()
    ]:
        return False
    write_path = resolve_write_path(tender_dir, ocid)
    tmp_path = write_path.with_name(write_path.name + f".tmp{os.getpid()}")
    with open(tmp_path, "w", encoding="utf-8", newline="\n") as fw:
        fw.write(new_c)
    os.replace(tmp_path, write_path)
    return True


def run_sync(tender_dir, sources_dir, generate_md_fn):
    print("[eTenders] Starting site API sync (open tenders)...")
    cfg = _config(sources_dir)
    if cfg is None:
        print("  [Error] sources/etendersZA.md missing or incomplete.")
        return
    rows, total = fetch_open(_session(), cfg["url"])
    updates = failures = 0
    for row in rows:
        try:
            if _write_card(tender_dir, cfg, to_release(row), generate_md_fn):
                updates += 1
        except Exception as e:
            failures += 1
            print(f"  [Error] eTenders {row.get('id')}: {e}")
    print(
        f"  [+] eTenders: {len(rows)} of {total} open tenders fetched, "
        f"{updates} cards updated" + (f", {failures} failed." if failures else ".")
    )
