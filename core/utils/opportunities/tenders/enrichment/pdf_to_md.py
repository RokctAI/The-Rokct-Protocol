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

import io
import os
import re
import sys
import json
import time
import zipfile
import requests
import pdfplumber
import shutil
import multiprocessing as mp
import resource
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from datetime import datetime

# Add utils to path
sys.path.append(str(Path(__file__).parent.parent / "utils"))
from tender_resolver import resolve_card_path

# Scanned PDFs (no text layer) are read by pulsar-ocr, our PaddleOCR service
# (RokctAI/core pulsar/services/ocr; POST /ocr with image bytes -> {text}).
# The sync job runs it beside the scripts. Unset PULSAR_OCR_URL = no OCR.
OCR_URL = os.environ.get("PULSAR_OCR_URL", "").rstrip("/")
# Tender notices put what matters (scope, briefing, closing date, returnable
# documents) in the first pages; OCR of all 40 pages of a scanned bid pack
# took longer than a tender's whole time budget.
OCR_MAX_PAGES = int(os.environ.get("OCR_MAX_PAGES", "20"))

# How the batch runs (see main()). Every tender runs in its own process so a
# hung parse or OCR can be killed: the old single worker thread could not be
# stopped, so one stuck PDF held up every tender after it until the step
# timed out (2026-12-14: 60 minutes, only part of the list reached).
WORKERS = max(1, int(os.environ.get("PDF_WORKERS", "6")))
PER_TENDER_TIMEOUT_SECONDS = int(os.environ.get("PDF_TENDER_TIMEOUT", "300"))
# Most memory one tender's process may take (MB, 0 = no limit). A huge or
# broken document then fails on its own (MemoryError, logged) instead of
# using up the machine: 2026-12-18 the CI runner was shut down 11 minutes
# into a run with 6 tenders reading at once, and nothing it read was saved.
CHILD_MEMORY_MB = int(os.environ.get("PDF_CHILD_MEMORY_MB", "2048"))
# Stop starting new tenders after this many seconds (0 = no limit), so the
# step ends by itself and its output is committed instead of being cut off.
TIME_BUDGET_SECONDS = int(os.environ.get("PDF_TIME_BUDGET_SECONDS", "0"))
# Largest file we download or unpack (bytes).
MAX_DOC_BYTES = int(os.environ.get("PDF_MAX_DOC_BYTES", str(80 * 1024 * 1024)))
MAX_ZIP_MEMBERS = 10

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def ocr_image_bytes(data):
    r = requests.post(f"{OCR_URL}/ocr", data=data, timeout=120)
    r.raise_for_status()
    return (r.json() or {}).get("text") or ""


def ocr_pdf(pdf):
    """Text of a scanned PDF via pulsar-ocr, first OCR_MAX_PAGES pages."""
    out = []
    for page in pdf.pages[:OCR_MAX_PAGES]:
        buf = io.BytesIO()
        page.to_image(resolution=200).original.save(buf, format="PNG")
        text = ocr_image_bytes(buf.getvalue())
        if text.strip():
            out.append(text)
    return "\n\n".join(out)


def pdf_text(data):
    """Text layer of a PDF; falls back to OCR for scanned PDFs."""
    md = ""
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            text = page.extract_text()
            if text:
                md += text + "\n\n"
        if not md.strip() and OCR_URL:
            md = ocr_pdf(pdf)
    return md


def docx_text(zf):
    """Paragraph text of a .docx (stdlib only: the XML inside the zip)."""
    root = ET.fromstring(zf.read("word/document.xml"))
    paras = []
    for p in root.iter(f"{_W}p"):
        parts = []
        for node in p.iter():
            if node.tag == f"{_W}t" and node.text:
                parts.append(node.text)
            elif node.tag == f"{_W}tab":
                parts.append("    ")
        line = "".join(parts).strip()
        if line:
            paras.append(line)
    return "\n\n".join(paras)


def xlsx_text(zf):
    """Cell values of every sheet of an .xlsx, one row per line."""
    shared = []
    if "xl/sharedStrings.xml" in zf.namelist():
        for si in ET.fromstring(zf.read("xl/sharedStrings.xml")).iter(f"{_S}si"):
            shared.append("".join(t.text or "" for t in si.iter(f"{_S}t")))
    out = []
    sheets = sorted(
        n for n in zf.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n)
    )
    for name in sheets:
        for row in ET.fromstring(zf.read(name)).iter(f"{_S}row"):
            cells = []
            for c in row.iter(f"{_S}c"):
                v = c.find(f"{_S}v")
                if c.get("t") == "s" and v is not None and v.text:
                    try:
                        cells.append(shared[int(v.text)])
                    except (ValueError, IndexError):
                        pass
                elif c.get("t") == "inlineStr":
                    cells.append("".join(t.text or "" for t in c.iter(f"{_S}t")))
                elif v is not None and v.text:
                    cells.append(v.text)
            cells = [x.strip() for x in cells if x and x.strip()]
            if cells:
                out.append(" | ".join(cells))
    return "\n".join(out)


def pptx_text(zf):
    out = []
    slides = sorted(
        (n for n in zf.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)),
        key=lambda n: int(re.search(r"(\d+)", n.rsplit("/", 1)[1]).group(1)),
    )
    for name in slides:
        texts = [t.text for t in ET.fromstring(zf.read(name)).iter(f"{_A}t") if t.text]
        if texts:
            out.append(" ".join(texts))
    return "\n\n".join(out)


def document_text(data, name="", depth=0):
    """Text of a downloaded tender document, by what its bytes are.

    PDF (text layer, or OCR when scanned), Word .docx, Excel .xlsx,
    PowerPoint .pptx, a picture (OCR), or a .zip holding any of these.
    Returns (text, kind); kind names what was read, or why nothing was.
    """
    if data.startswith(b"%PDF"):
        return pdf_text(data), "pdf"
    if data[:3] == b"\xff\xd8\xff" or data.startswith(b"\x89PNG"):
        if not OCR_URL:
            return "", "image (OCR off)"
        return ocr_image_bytes(data), "image"
    if not data.startswith(b"PK"):
        if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
            return "", "old Office format (.doc/.xls), not read"
        head = data[:200].lower()
        if b"<html" in head or b"<!doctype" in head:
            return "", "link gives a web page, not a document"
        return "", f"unknown file type {name!r}"
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        return "", "broken zip"
    names = zf.namelist()
    if "word/document.xml" in names:
        return docx_text(zf), "docx"
    if "xl/workbook.xml" in names:
        return xlsx_text(zf), "xlsx"
    if "ppt/presentation.xml" in names:
        return pptx_text(zf), "pptx"
    if depth > 0:
        return "", "zip inside zip, not read"
    # A plain .zip of bid documents: read each document inside, in name order.
    parts, kinds = [], []
    members = [
        i
        for i in zf.infolist()
        if not i.is_dir() and not i.filename.startswith("__MACOSX/")
    ]
    for info in sorted(members, key=lambda i: i.filename)[:MAX_ZIP_MEMBERS]:
        if info.file_size > MAX_DOC_BYTES:
            continue
        try:
            text, kind = document_text(zf.read(info), info.filename, depth + 1)
        except Exception:
            continue
        if text.strip():
            parts.append(f"## {Path(info.filename).name}\n\n{text}")
            kinds.append(kind)
    if not parts:
        return "", "zip with no readable documents"
    return "\n\n".join(parts), "zip(" + ",".join(sorted(set(kinds))) + ")"


BASE_DIR = Path(__file__).resolve()
while not (BASE_DIR / ".rokct").exists():
    if BASE_DIR.parent == BASE_DIR:
        # No .rokct anywhere up the tree (misconfigured checkout) - fall
        # back to CWD, which CI sets to the repo root, instead of spinning
        # forever at the filesystem root.
        BASE_DIR = Path.cwd()
        break
    BASE_DIR = BASE_DIR.parent
TENDER_DIR = BASE_DIR / "03_tenders"
TODO_JSON = BASE_DIR / ".rokct" / "agent" / "todo.json"
LOG_FILE = BASE_DIR / ".rokct" / "agent" / "logs" / "pdf_extraction_failures.log"


def log_failure(tender_id, reason):
    """Logs failures to the specified log file."""
    timestamp = datetime.now().isoformat()
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"[{timestamp}] Tender ID: {tender_id} | Reason: {reason}\n")


def extract_direct_link(card_path):
    """Extracts the Direct Link URL from the tender card."""
    with open(card_path, "r", encoding="utf-8") as f:
        content = f.read()
        match = re.search(r"-\s+\*\*Direct Link\*\*:\s*(https?://[^\s\n]+)", content)
        if match:
            return match.group(1).strip()
    return None


def get_last_verified_date(card_path):
    """Extracts the Last Verified date from the tender card."""
    with open(card_path, "r", encoding="utf-8") as f:
        content = f.read()
        match = re.search(r"-\s+\*\*Last Verified\*\*:\s*(\d{4}-\d{2}-\d{2})", content)
        if match:
            try:
                return datetime.strptime(match.group(1), "%Y-%m-%d")
            except ValueError:
                return None
    return None


def clean_markdown(text):
    """Cleans extracted PDF text to resolve common markdownlint errors."""
    if not text:
        return text

    lines = text.splitlines()
    cleaned_lines = []

    list_counter = 0
    in_list = False

    for line in lines:
        # Fix MD010: Hard tabs
        line = line.replace("\t", "    ")

        # MD029: Ordered list item prefix
        # Detect if line starts with a digit followed by . or )
        list_match = re.match(r"^(\s*)(\d+)[.)]\s+(.*)", line)
        if list_match:
            in_list = True
            indent, _, content = list_match.groups()
            list_counter += 1
            line = f"{indent}{list_counter}. {content}"
        else:
            # If it's not a list item, but has indent, it might be part of the list
            if not (line.strip() == "" or re.match(r"^\s{2,}", line)):
                in_list = False
                list_counter = 0

        # Fix MD035: Horizontal rule style
        stripped = line.strip()
        if stripped and all(c in " _-*" for c in stripped) and len(stripped) >= 3:
            line = "---"

        cleaned_lines.append(line)

    # Join with a real newline. This used to be the two-character literal
    # "\n" (an escaped backslash), which flattened every extracted
    # *_content.md into a single line of visible '\n' sequences — visible
    # in the whole committed corpus.
    result = "\n".join(cleaned_lines)

    # Fix MD037: Spaces inside emphasis markers
    result = re.sub(r"_\s+(.*?)\s+_", r"_\1_", result)

    return result


def process_tender(tender_id):
    try:
        # Normalize tender_id in case it's a full path
        tender_id = Path(tender_id).stem

        card_path = resolve_card_path(TENDER_DIR, tender_id)
        if not card_path:
            return "no card"

        direct_link = extract_direct_link(card_path)
        if not direct_link:
            log_failure(tender_id, "No Direct Link found in card")
            return "no link"

        # Folder Migration Logic
        if card_path.parent == TENDER_DIR:
            # Flat file, need to migrate
            tender_folder = TENDER_DIR / tender_id
            tender_folder.mkdir(parents=True, exist_ok=True)
            new_card_path = tender_folder / f"{tender_id}.md"
            shutil.move(str(card_path), str(new_card_path))
            card_path = new_card_path
        else:
            tender_folder = card_path.parent

        content_file = tender_folder / f"{tender_id}_content.md"

        # Check if we should overwrite
        if content_file.exists() and content_file.stat().st_size > 0:
            last_verified = get_last_verified_date(card_path)
            content_mtime = datetime.fromtimestamp(content_file.stat().st_mtime)
            if last_verified and last_verified <= content_mtime:
                # Content is up to date
                return "up to date"

        # Fetch the document (bounded retries with backoff: a transient
        # network error must not cost the tender its extraction pass)
        try:
            resp = None
            last_err = None
            for attempt in range(3):
                try:
                    resp = requests.get(
                        direct_link, headers={"X-Trace-Id": "pdf-to-md"}, timeout=60
                    )
                    break
                except requests.RequestException as e:
                    last_err = e
                    if attempt < 2:
                        time.sleep(2 * (attempt + 1))
            if resp is None:
                raise last_err
            resp.raise_for_status()
        except Exception as e:
            log_failure(tender_id, f"Fetch failed: {str(e)}")
            return "fetch failed"
        if len(resp.content) > MAX_DOC_BYTES:
            log_failure(tender_id, f"Document too large ({len(resp.content)} bytes)")
            return "too large"

        # Convert to Markdown
        try:
            md_content, kind = document_text(resp.content, direct_link)
        except Exception as e:
            log_failure(tender_id, f"Document read error: {str(e)}")
            return "read error"

        if not md_content.strip():
            if kind == "pdf":
                kind = "PDF has no extractable text (scanned; OCR off or found nothing)"
            log_failure(tender_id, f"No text: {kind} ({direct_link})")
            return "no text: " + kind.split(" (")[0]

        md_content = clean_markdown(md_content)

        # Atomic replace: a crash or timeout mid-write must never
        # leave a truncated content file behind.
        tmp_file = content_file.with_name(content_file.name + f".tmp{os.getpid()}")
        with open(tmp_file, "w", encoding="utf-8") as f:
            f.write(md_content)
        os.replace(tmp_file, content_file)
        return "written " + kind.split("(")[0]

    except Exception as e:
        log_failure(tender_id, f"Unexpected error: {str(e)}")
        return "error"


def main():
    # Also check 03_tenders/todo.json as fallback per task description
    todo_path = TODO_JSON
    if not todo_path.exists():
        todo_path = TENDER_DIR / "todo.json"

    if not todo_path.exists():
        print(f"Todo file not found. Skipping.")
        return

    try:
        with open(todo_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        print(f"Error reading {todo_path}: {e}")
        return

    todo_list = []
    if isinstance(data, list):
        todo_list = data
    elif isinstance(data, dict) and "files" in data:
        todo_list = data["files"]
    else:
        print(f"Invalid format in {todo_path}")
        return

    ids = [Path(str(item).replace(".md", "")).stem for item in todo_list]
    # Tenders are date sensitive: read the ones closing soonest first, and
    # skip the ones already closed (the purge removes those). Tenders with
    # no closing date on the card ("See Documents") go last.
    today = datetime.now().strftime("%Y-%m-%d")
    closing = {t: _closing_date(t) for t in ids}
    closed = {t for t in ids if closing[t] and closing[t] < today}
    ids = [t for t in ids if t not in closed]
    ids.sort(key=lambda t: (_has_content(t), closing[t] is None, closing[t] or "", t))
    print(
        f"{len(ids)} tenders, {sum(1 for t in ids if not _has_content(t))} "
        f"without text, closing soonest first ({len(closed)} already closed, skipped). "
        f"{WORKERS} at a time, {PER_TENDER_TIMEOUT_SECONDS}s each"
        + (
            f", stop starting new ones after {TIME_BUDGET_SECONDS}s"
            if TIME_BUDGET_SECONDS
            else ""
        ),
        flush=True,
    )
    stats = run_batch(ids)
    print("Results:", flush=True)
    for k, v in stats.most_common():
        print(f"  {v:5d}  {k}", flush=True)
    print(
        f"Tenders with text now: {sum(1 for t in ids if _has_content(t))} of {len(ids)}",
        flush=True,
    )
    # The workflow starts another run the same day while tenders are left.
    left = stats.get("left for next run", 0)
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(f"left={left}\n")


def _closing_date(tender_id):
    """The card's closing date as YYYY-MM-DD, or None when it has none."""
    card = resolve_card_path(TENDER_DIR, tender_id)
    if not card:
        return None
    try:
        text = card.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None
    m = re.search(r"-\s+\*\*Closing Date\*\*:\s*(\d{4}-\d{2}-\d{2})", text)
    return m.group(1) if m else None


def _has_content(tender_id):
    card = resolve_card_path(TENDER_DIR, tender_id)
    if not card:
        return False
    f = card.parent / f"{tender_id}_content.md"
    return f.exists() and f.stat().st_size > 0


def _cap_memory():
    if CHILD_MEMORY_MB <= 0:
        return
    limit = CHILD_MEMORY_MB * 1024 * 1024
    try:
        _, hard = resource.getrlimit(resource.RLIMIT_AS)
        if hard != resource.RLIM_INFINITY:
            limit = min(limit, hard)
        resource.setrlimit(resource.RLIMIT_AS, (limit, hard))
    except (ValueError, OSError):
        pass


def _child(tender_id, queue):
    _cap_memory()
    try:
        status = process_tender(tender_id) or "done"
    except MemoryError:
        log_failure(tender_id, f"Needed more than {CHILD_MEMORY_MB} MB - skipped")
        status = "too big"
    except Exception as e:  # process_tender logs its own; this is a last net
        status = f"error: {e}"
    queue.put((tender_id, status))


def _clean_tmp(tender_id):
    for tmp in TENDER_DIR.rglob(f"{tender_id}_content.md.tmp*"):
        try:
            tmp.unlink()
        except OSError:
            pass


def run_batch(ids):
    """Run process_tender for every id, WORKERS processes at a time.

    A process that runs past PER_TENDER_TIMEOUT_SECONDS is killed, so one
    bad document costs only its own time. When TIME_BUDGET_SECONDS is set,
    no new tender starts after it; the ones running finish or time out.
    """
    methods = mp.get_all_start_methods()
    ctx = mp.get_context("fork" if "fork" in methods else methods[0])
    queue = ctx.Queue()
    stats = Counter()
    pending = list(ids)
    running = {}  # tender_id -> (process, started)
    t0 = time.monotonic()
    done = 0

    def drain():
        nonlocal done
        while True:
            try:
                tid, status = queue.get_nowait()
            except Exception:
                return
            stats[status] += 1
            done += 1
            if status.startswith("written") or done % 50 == 0:
                print(f"[{done}/{len(ids)}] {tid}: {status}", flush=True)

    while pending or running:
        over_budget = (
            TIME_BUDGET_SECONDS and time.monotonic() - t0 > TIME_BUDGET_SECONDS
        )
        if over_budget and pending:
            print(
                f"Time budget reached: {len(pending)} tenders left for the next run.",
                flush=True,
            )
            stats["left for next run"] += len(pending)
            pending = []
        while pending and len(running) < WORKERS:
            tid = pending.pop(0)
            p = ctx.Process(target=_child, args=(tid, queue), daemon=True)
            p.start()
            running[tid] = (p, time.monotonic())
        time.sleep(0.2)
        drain()
        for tid, (p, started) in list(running.items()):
            if not p.is_alive():
                p.join()
                del running[tid]
            elif time.monotonic() - started > PER_TENDER_TIMEOUT_SECONDS:
                p.kill()
                p.join()
                del running[tid]
                _clean_tmp(tid)
                log_failure(
                    tid,
                    f"Timed out after {PER_TENDER_TIMEOUT_SECONDS}s "
                    "(likely a pathological or oversized document) - skipped",
                )
                stats["timed out"] += 1
                done += 1
    time.sleep(0.2)
    drain()
    return stats


if __name__ == "__main__":
    main()
