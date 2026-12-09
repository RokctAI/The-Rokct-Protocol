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
import re
import html
import json
from datetime import datetime
from pathlib import Path

GLOBAL_DEFAULT_TASKS = ["Review Tender Documents", "Prepare Initial Response"]


def atomic_write_text(path, content):
    """Write-temp-then-rename so a crash mid-write can never truncate a
    published file: either the old version survives intact or the fully
    written new one replaces it."""
    path = Path(path)
    tmp_path = path.with_name(path.name + f".tmp{os.getpid()}")
    with open(tmp_path, "w", encoding="utf-8") as f:
        f.write(content)
    os.replace(tmp_path, path)


def atomic_write_json(path, data, indent=2):
    """Serialize, re-parse as a self-check, then atomically replace the
    published file. If serialization or validation fails, the previous
    published file is left untouched."""
    payload = json.dumps(data, indent=indent)
    json.loads(payload)  # self-check: what we publish must parse back
    atomic_write_text(path, payload)


def update_readme(readme_path, stats):
    """Injects the latest stats into the README.md dashboard."""
    if not readme_path.exists():
        return
    with open(readme_path, "r", encoding="utf-8") as f:
        content = f.read()

    rows = []
    total_all = 0
    verified_all = 0
    icons = {"Equity": "🏦", "Grants": "📜", "Tenders": "🏗️", "EEIP": "🤝"}

    for name, data in stats.items():
        total, verified, _, _, _, _ = data
        health = "🟢" if verified > (total * 0.5) else "🟡"
        rows.append(
            f"| {icons.get(name, '📁')} **{name}** | {total} | {total} | {verified} | {health} |"
        )
        total_all += total
        verified_all += verified

    dashboard_table = "\n".join(rows)
    verified_pct = (verified_all / total_all * 100) if total_all > 0 else 0

    content = re.sub(
        r"\*Last Updated:.*?\*",
        f"*Last Updated: {datetime.now().strftime('%Y-%m-%d %H:%M')}*",
        content,
    )
    table_pattern = r"(\| Registry \| Total \| New \(7d\) \| Verified \| Health \|\n\| :--- \| :--- \| :--- \| :--- \| :--- \|\n)([\s\S]*?)(?=\n\s*\n|\n\*\*Overall Progress\*\*)"
    content = re.sub(table_pattern, f"\\1{dashboard_table}", content)
    progress_line = f"**Overall Progress**: `{verified_pct:.1f}%` Verified | `+{total_all}` New Opportunities This Week | [🌐 View Live Dashboard](https://rokctai.github.io/Opportunities-Registry/)"
    content = re.sub(
        r"\*\*Overall Progress\*\*:.*$", progress_line, content, flags=re.MULTILINE
    )

    atomic_write_text(readme_path, content)


def update_audit_log(audit_path, total, verified, incomplete=0):
    """Updates the Tender-specific audit log."""
    if not audit_path.exists():
        return
    with open(audit_path, "r", encoding="utf-8") as f:
        lines = f.readlines()

    incomplete_line = f"- Incomplete (missing required fields): {incomplete}/{total}\n"
    has_incomplete_line = any(l.startswith("- Incomplete") for l in lines)

    new_lines = []
    for line in lines:
        if line.startswith("| 03_tenders/ |"):
            new_lines.append(
                f"| 03_tenders/ | LIVING | IN_PROGRESS | {datetime.now().strftime('%Y-%m-%d')} | {verified} | {total} |\n"
            )
        elif "Automated audit log update:" in line:
            new_lines.append(
                f"- Automated audit log update: {datetime.now().strftime('%Y-%m-%d %H:%M')}\n"
            )
        elif line.startswith("- Incomplete"):
            new_lines.append(incomplete_line)
        elif "Verified:" in line:
            pct = (verified / total * 100) if total > 0 else 0
            new_lines.append(f"- Verified: {verified}/{total} ({pct:.1f}%)\n")
            if not has_incomplete_line:
                new_lines.append(incomplete_line)
        else:
            new_lines.append(line)
    atomic_write_text(audit_path, "".join(new_lines))


def update_json_meta(meta_path, stats, advanced_data):
    """Generates a rich meta.json with full classification data."""
    meta_path.parent.mkdir(parents=True, exist_ok=True)

    # Flatten registry stats and classifications
    registry_details = {}
    for name, data in stats.items():
        total, verified, incomplete, aggregations, _, _ = data
        registry_details[name] = {
            "total": total,
            "verified": verified,
            "incomplete": incomplete,
            "classifications": aggregations,
        }

    meta_data = {
        "last_sync": datetime.now().isoformat(),
        "total_verified_all": sum(v["verified"] for v in registry_details.values()),
        "global_defaults": GLOBAL_DEFAULT_TASKS,
        "registries": registry_details,
        "advanced_enrichment": advanced_data,
    }

    atomic_write_json(meta_path, meta_data)


# Descriptions that say nothing about the work (eTenders boilerplate).
_BOILERPLATE = re.compile(
    r"central supplier database|register on the|prospective suppliers|"
    r"see (the )?(attached|documents?)|^n/?a$|^tbc$",
    re.I,
)
_WORK_WORDS = re.compile(
    r"\b(appointment|provision|supply|delivery|construction|upgrad|renovat|"
    r"maintenance|repair|installation|procurement|rehabilitation|design|"
    r"leasing|hire|service provider|panel of|refurbish|cleaning|security)",
    re.I,
)


def _clean_line(text):
    return re.sub(r"\s+", " ", text or "").strip(" .:-")


def tender_about(description, title, content_text=""):
    """One line saying what the tender is about, never just its number.

    Order: the card's Tender Description unless it is boilerplate; else the
    first line of the extracted documents (PDF text or OCR) that names the
    work; else the title without the 'Tender Opportunity:' prefix.
    """
    desc = _clean_line(description)
    if len(desc) >= 15 and not _BOILERPLATE.search(desc):
        return desc[:300]
    for line in (content_text or "").splitlines()[:400]:
        line = _clean_line(line)
        if (
            25 <= len(line) <= 300
            and _WORK_WORDS.search(line)
            and not _BOILERPLATE.search(line)
        ):
            return line
    return _clean_line(re.sub(r"^Tender Opportunity:\s*", "", title or ""))


def parse_tender_card(content, content_text=""):
    """Parses a tender markdown card into the legacy catalog dict shape.

    Mirrors the retired generate_registries.py parser field-for-field so
    the published tenders.json keeps the schema its consumers already read:
    `title` from the H1, snake_case keys from the `- **Key**: Value`
    bullets, N/A defaults for the mandatory metadata fields, `category`
    from the `### Category` section.
    """
    data = {}

    title_match = re.search(r"^#\s+(.+)$", content, re.MULTILINE)
    data["title"] = title_match.group(1).strip() if title_match else "Unknown"

    # [ \t]* rather than \s*: an empty field ("- **Phone**:") must stay
    # empty instead of swallowing the next line ("## Source") as its value.
    for key, val in re.findall(r"-[ \t]+\*\*(.+?)\*\*:[ \t]*([^\n]*)", content):
        clean_key = key.lower().replace(" ", "_").strip("?")
        data[clean_key] = val.strip()

    for field in ["flag", "source_card", "status", "last_verified"]:
        if field not in data:
            data[field] = "N/A"

    category = "General"
    cat_match = re.search(r"### Category\n\s*(.+)", content)
    if cat_match:
        category = cat_match.group(1).strip()
    data["category"] = category

    # Every tender document as {title, url} (Ray 2026-12-08: all of them).
    docs_block = re.search(
        r"- \*\*Tender Documents\*\*:[^\n]*\n((?:[ \t]+- .*\n?)*)", content
    )
    data["documents"] = [
        {"title": t, "url": u}
        for t, u in re.findall(
            r"- \[([^\]]*)\]\(([^)\s]+)\)", docs_block.group(1) if docs_block else ""
        )
    ]
    cond_match = re.search(r"^## Conditions\n(.+)$", content, re.M)
    data["conditions"] = cond_match.group(1).strip() if cond_match else ""

    desc_match = re.search(r"### Tender Description\n\s*(.+)", content)
    data["description"] = desc_match.group(1).strip() if desc_match else ""
    data["about"] = tender_about(data["description"], data["title"], content_text)

    return data


def update_json_tenders(tenders_path, tenders_dir):
    """Regenerates the published tenders.json catalog from the card corpus.

    Without this the sync only rewrote meta.json, so the published catalog
    stayed frozen at whatever snapshot the retired generator last committed
    while enrichment kept moving. Card selection matches scan_registry's
    rules (recursive, skipping templates/audit logs/extracted `_content`
    files); output is sorted by slug so an unchanged corpus produces a
    byte-identical (and therefore un-committed) file.
    """
    tenders_path.parent.mkdir(parents=True, exist_ok=True)

    items = []
    candidates = 0
    for file in tenders_dir.rglob("*.md"):
        fname = file.name.lower()
        if (
            fname
            in [
                "template.md",
                "readme.md",
                "registry_audit_log.md",
                "global_audit_log.md",
            ]
            or fname.startswith("registry_")
            or fname.endswith("_content.md")
        ):
            continue
        # Source-registry cards (03_tenders/sources/*.md) describe FETCH
        # SOURCES (URL / Is API / Update Frequency), not tenders; the
        # retired generator excluded them and consumers of tenders.json
        # have never seen their key set. rglob would otherwise publish
        # them as schema-foreign catalog items.
        if "sources" in (p.name for p in file.parents):
            continue
        candidates += 1
        try:
            with open(file, "r", encoding="utf-8", errors="ignore") as f:
                card_text = f.read()
            # Extracted document text (PDF or OCR), when enrichment made it.
            content_file = file.with_name(f"{file.stem}_content.md")
            content_text = (
                content_file.read_text(encoding="utf-8", errors="ignore")
                if content_file.exists()
                else ""
            )
            item = parse_tender_card(card_text, content_text)
            item["slug"] = file.stem
            items.append(item)
        except Exception as e:
            print(f"[Error] Failed to parse tender card {file}: {e}")

    # Never replace a good published catalog with an empty one when the
    # card corpus is non-empty: that means every parse failed (or the scan
    # itself is broken), and publishing [] would wipe the catalog for
    # every consumer. Keep the previous file and flag the run instead.
    if candidates > 0 and not items:
        print(
            f"[Error] All {candidates} tender cards failed to parse - "
            f"keeping the previously published tenders.json untouched."
        )
        return

    items.sort(key=lambda item: item["slug"])
    atomic_write_json(tenders_path, items)
    print(f"[Done] tenders.json saved ({len(items)} items).")


def save_todo(
    base_dir, todo_list, filename="todo.json", title_prefix="Tender Enrichment Queue"
):
    """Saves a work-list queue file under .rokct/agent/."""
    todo_path = base_dir / ".rokct" / "agent" / filename
    todo_path.parent.mkdir(parents=True, exist_ok=True)

    # rglob() enumeration order is filesystem-dependent, not stable across
    # runs - sorting here is what keeps the queue file byte-identical (and
    # therefore un-committed) when the underlying pending set hasn't changed.
    todo_list = sorted(todo_list)
    data = {
        "title": f"{title_prefix}: {datetime.now().strftime('%Y-%m-%d')}",
        "pending_count": len(todo_list),
        "files": todo_list,
    }
    atomic_write_json(todo_path, data)
    print(f"[Done] {filename} saved ({len(todo_list)} items).")


_SKIP_CARDS = {
    "template.md",
    "readme.md",
    "registry_audit_log.md",
    "global_audit_log.md",
}
_BULLET = re.compile(r"^-\s+\*\*(.+?)\*\*:[ \t]*(.*)$")


def _clean(value):
    """Decodes HTML entities the scrapers leave behind, including doubly
    escaped ones such as "&amp;#8211;" (Ray 2026-12-08: titles showed them)."""
    value = value.strip()
    for _ in range(3):
        decoded = html.unescape(value)
        if decoded == value:
            break
        value = decoded
    return value


def parse_simple_card(text):
    """Reads a grant or equity card: the `# ` title plus every
    `- **Key**: value` bullet, keys snake_cased the way the published
    grants.json / equity.json have always spelled them (e.g.
    "Source / Verification" -> "source_/_verification"). An empty bullet
    stays empty; it never swallows the next line."""
    item = {}
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("# ") and "title" not in item:
            item["title"] = _clean(line[2:])
            continue
        m = _BULLET.match(line)
        if m:
            key = m.group(1).strip().lower().replace(" ", "_")
            item.setdefault(key, _clean(m.group(2)))
    item.pop("data_completeness", None)
    item.setdefault("category", "General")
    return item


def update_json_registry(out_path, registry_dir, label):
    """Regenerates published grants.json / equity.json from the card
    corpus (Ray 2026-12-08: grants stopped updating because only
    tenders.json was regenerated after the old generator was retired).
    Same safety rules as update_json_tenders: skip archive/sources/
    templates, sort by slug, never replace a good file with []."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    items, candidates = [], 0
    for file in registry_dir.rglob("*.md"):
        fname = file.name.lower()
        if (
            fname in _SKIP_CARDS
            or fname.startswith("registry_")
            or fname.endswith("_content.md")
        ):
            continue
        parents = {p.name for p in file.parents}
        if "sources" in parents or "archived" in parents or "archive" in parents:
            continue
        candidates += 1
        try:
            item = parse_simple_card(file.read_text(encoding="utf-8", errors="ignore"))
            if not item.get("title"):
                continue
            item["slug"] = file.stem
            items.append(item)
        except Exception as e:
            print(f"[Error] Failed to parse {label} card {file}: {e}")
    if candidates > 0 and not items:
        print(
            f"[Error] All {candidates} {label} cards failed to parse - keeping the previous file."
        )
        return
    items.sort(key=lambda item: item["slug"])
    atomic_write_json(out_path, items)
    print(f"[Done] {out_path.name} saved ({len(items)} items).")
