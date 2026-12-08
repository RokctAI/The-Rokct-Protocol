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

# compliance-ignore-file: structural-special-dirs

# Thulamela planned projects from the IDP (pilot, Ray 2026-12-08).
# The IDP Review PDF carries the municipality's three-year capital budget
# ("CAPITAL BUDGET ... TOTAL CAPITAL BUDGET"), one project per table row with
# a rand amount per financial year. Those are tenders before they are
# advertised. This module:
#   1. finds the newest "IDP Review" PDF on /pages/idp.php,
#   2. reads the capital budget table (pdfplumber; the PDF has a text layer),
#   3. matches open Thulamela tender cards to a planned project by title,
#      which gives the tender an estimated value (adverts carry none),
#   4. writes 03_tenders/planned/thulamela.json. No UI reads it yet.
#
# Table shape (checked on "IDP Review 2026 27 2028 29.pdf"): each project is
# a row [name, '', year2, year3] followed by a row [None, year1, None, None]
# (the first year's cell is vertically offset). A row with an empty name and
# amounts is a department subtotal; a name row with no amounts at all, right
# after a subtotal or at the start, is a department heading.

import hashlib
import json
import os
import re
from datetime import date
from urllib.parse import quote, urljoin

IDP_PAGE_URL = "https://www.thulamela.gov.za/pages/idp.php"
BUYER = "Thulamela Local Municipality"
YEAR_RE = re.compile(r"(20\d\d)/(20\d\d)")
AMOUNT_RE = re.compile(r"^-?\s*[\d,]+(?:\.\d+)?$")
STOP_WORDS = {
    "THE", "OF", "AND", "TO", "FOR", "IN", "AT", "A", "NEW", "WIP", "SUPPLY", "DELIVERY",
    "APPOINTMENT", "SERVICE", "SERVICES", "PROVIDER", "PROJECT", "MUNICIPALITY",
    "THULAMELA", "LOCAL", "TENDER", "BID", "PHASE", "OWN", "MIG",
}


def find_latest_idp(html, page_url=IDP_PAGE_URL):
    """(title, url) of the newest adopted "IDP Review" PDF, or None.
    Drafts and process plans are skipped; the newest start year wins."""
    best = None
    for href, text in re.findall(r"href=['\"]([^'\"]+\.pdf)['\"][^>]*>(.*?)</a>", html, re.I | re.S):
        name = href.rsplit("/", 1)[-1]
        if not re.search(r"IDP\s*REVIEW", name, re.I) or re.search(r"DRAFT|PROCESS", name, re.I):
            continue
        years = re.findall(r"20(\d\d)", name)
        if not years:
            continue
        start = int(years[0])
        if best is None or start > best[0]:
            url = quote(urljoin(page_url, href), safe=":/?&=%")
            best = (start, re.sub(r"\.pdf$", "", name, flags=re.I), url)
    return (best[1], best[2]) if best else None


def parse_amount(cell):
    """Rands as int, 0 for '-', None for an empty cell."""
    if cell is None:
        return None
    c = cell.replace(" ", "").strip()
    if not c:
        return None
    if c in ("-", "--"):
        return 0
    if not AMOUNT_RE.match(c):
        return None
    return int(round(float(c.replace(",", "").lstrip("-"))))


def parse_capital_rows(rows, years):
    """Projects from the capital budget table rows (in page order)."""
    projects = []
    dept = ""
    after_subtotal = True
    cur = None
    for row in rows:
        row = list(row) + [None] * (4 - len(row))
        name = row[0]
        if name is None:
            # continuation row: carries the first year's amount
            if cur is not None and cur["_y1"] is None:
                cur["_y1"] = parse_amount(row[1])
            continue
        name = re.sub(r"\s+", " ", name).strip()
        y2, y3 = parse_amount(row[2]), parse_amount(row[3])
        y1_inline = parse_amount(row[1])
        if not name:
            if any(v for v in (y1_inline, y2, y3)):
                after_subtotal = True
            cur = None
            continue
        if name.upper().startswith("TOTAL CAPITAL BUDGET"):
            break  # funding split (GRANTS, OWN REVENUE) follows; not projects
        if YEAR_RE.search(name) or name.upper().startswith(("SEGMENTDESC", "FINAL BUDGET", "TOTAL")):
            cur = None
            continue
        if y2 is None and y3 is None and y1_inline is None and after_subtotal and name.upper() == name:
            dept = name.title()
            cur = None
            continue
        after_subtotal = False
        cur = {"name": name, "department": dept, "_y1": y1_inline, "_y2": y2, "_y3": y3}
        projects.append(cur)

    out = {}
    for p in projects:
        amounts = {}
        for fy, v in zip(years, (p["_y1"], p["_y2"], p["_y3"])):
            if v:
                amounts[fy] = v
        if not amounts:
            continue
        key = re.sub(r"[^a-z0-9]", "", p["name"].lower())
        if key in out:
            for fy, v in amounts.items():
                out[key]["amounts"][fy] = out[key]["amounts"].get(fy, 0) + v
            continue
        out[key] = {
            "id": "thulamela-plan-" + hashlib.sha1(key.encode()).hexdigest()[:10],
            "name": p["name"],
            "department": p["department"],
            "amounts": amounts,
        }
    return list(out.values())


def extract_capital_budget(pdf):
    """(years, projects, stated_total_year1) from an open pdfplumber PDF."""
    start = end = None
    for i, page in enumerate(pdf.pages):
        text = page.extract_text() or ""
        if start is None and "CAPITAL BUDGET" in text and "SegmentDesc" in text:
            start = i
        if start is not None and "TOTAL CAPITAL BUDGET" in text:
            end = i
            break
    if start is None or end is None:
        return [], [], None

    head = pdf.pages[start].extract_text() or ""
    years = []
    for a, b in YEAR_RE.findall(head):
        fy = f"{a}/{b[2:]}"
        if fy not in years:
            years.append(fy)
    years = sorted(years)[:3]

    rows = []
    for i in range(start, end + 1):
        for table in pdf.pages[i].extract_tables():
            if table and len(table[0]) == 4:
                rows.extend(table)

    total = None
    m = re.search(r"TOTAL CAPITAL BUDGET\s+([\d,]+)", pdf.pages[end].extract_text() or "")
    if m:
        total = int(m.group(1).replace(",", ""))
    return years, parse_capital_rows(rows, years), total


def _words(text):
    return {w for w in re.findall(r"[A-Z0-9]+", text.upper()) if len(w) > 2 and w not in STOP_WORDS}


def match_project(title, projects, threshold=0.5):
    """Best planned project for a tender title, or None. Score = share of the
    project's distinctive words found in the title (place names carry it)."""
    tw = _words(title)
    best, best_score = None, 0.0
    for p in projects:
        pw = _words(p["name"])
        if len(pw) < 2:
            continue
        score = len(pw & tw) / len(pw)
        if score > best_score:
            best, best_score = p, score
    return (best, round(best_score, 2)) if best and best_score >= threshold else (None, 0.0)


def _open_tender_titles(tender_dir):
    titles = {}
    for card in tender_dir.glob("**/thulamela-*.md"):
        m = re.search(r"^#\s+(?:Tender Opportunity:\s*)?(.+)$", card.read_text(encoding="utf-8"), re.M)
        if m:
            titles[card.stem] = m.group(1).strip()
    return titles


def run_sync(tender_dir, sources_dir=None, generate_md_fn=None):
    import io

    import pdfplumber
    import requests
    from requests.adapters import HTTPAdapter
    from urllib3.util.retry import Retry

    print("[Thulamela IDP] Reading planned projects...")
    out_dir = tender_dir / "planned"
    out_path = out_dir / "thulamela.json"
    previous = {}
    if out_path.exists():
        previous = json.loads(out_path.read_text(encoding="utf-8"))

    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=Retry(total=5, backoff_factor=2)))
    session.headers.update({"User-Agent": "Mozilla/5.0 RokctAI-Scraper/1.0"})
    resp = session.get(IDP_PAGE_URL, timeout=30)
    resp.raise_for_status()
    found = find_latest_idp(resp.text)
    if not found:
        print("  [Thulamela IDP] No IDP Review PDF found.")
        return
    doc_title, doc_url = found

    if previous.get("source", {}).get("url") == doc_url and previous.get("projects"):
        years, projects, total = previous["years"], previous["projects"], previous.get("stated_total_first_year")
    else:
        pdf_resp = session.get(doc_url, timeout=300)
        pdf_resp.raise_for_status()
        with pdfplumber.open(io.BytesIO(pdf_resp.content)) as pdf:
            years, projects, total = extract_capital_budget(pdf)
        if not projects:
            print("  [Thulamela IDP] Capital budget table not found; keeping the last file.")
            return

    matches = []
    for tid, title in sorted(_open_tender_titles(tender_dir).items()):
        p, score = match_project(title, projects)
        if p:
            matches.append({"tender_id": tid, "tender_title": title, "project_id": p["id"],
                            "project_name": p["name"], "amounts": p["amounts"], "score": score})

    data = {
        "buyer": BUYER,
        "source": {"title": doc_title, "url": doc_url},
        "years": years,
        "stated_total_first_year": total,
        "parsed_total_first_year": sum(p["amounts"].get(years[0], 0) for p in projects) if years else 0,
        "projects": projects,
        "tender_matches": matches,
    }
    unchanged = {k: v for k, v in previous.items() if k != "checked"} == data
    data["checked"] = previous.get("checked") if unchanged else date.today().isoformat()
    if unchanged:
        print("  [Thulamela IDP] No change.")
        return
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_name(out_path.name + f".tmp{os.getpid()}")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, out_path)
    print(f"  [+] Thulamela IDP: {len(projects)} planned projects, {len(matches)} tender matches.")
