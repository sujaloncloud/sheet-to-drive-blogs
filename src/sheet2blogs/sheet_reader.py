"""Read Google Sheet topic batches or page slices from a URL or ID."""

from __future__ import annotations

import csv
import json
import re
import shutil
import subprocess
import urllib.request
from dataclasses import dataclass
from pathlib import Path


@dataclass
class TopicSpec:
    """Single blog row extracted from a topic-research Google Sheet."""

    row_number: int
    batch: str
    title: str
    subtopics: list[str]
    keywords: list[str]
    raw: dict[str, str]


_SHEET_ID_RE = re.compile(r"/spreadsheets/d/([a-zA-Z0-9_-]+)")
_GID_RE = re.compile(r"[#&?]gid=(\d+)")
_ROW_RANGE_RE = re.compile(r"^(?:rows?\s*)?(\d+)\s*[-:]\s*(\d+)$", re.IGNORECASE)


def extract_sheet_id(sheet_url_or_id: str) -> str:
    """Extract the spreadsheet ID from a Google Sheets URL or bare ID."""
    text = sheet_url_or_id.strip()
    m = _SHEET_ID_RE.search(text)
    if m:
        return m.group(1)
    if re.fullmatch(r"[a-zA-Z0-9_-]{15,}", text):
        return text
    raise ValueError(f"Could not extract Google Sheet ID from: {sheet_url_or_id!r}")


def extract_gid(sheet_url_or_id: str) -> str | None:
    """Extract optional tab gid from a Google Sheets URL."""
    m = _GID_RE.search(sheet_url_or_id.strip())
    return m.group(1) if m else None


def _normalize_batch_token(value: str) -> str:
    """Normalize 'Batch 2', 'batch-2', and '2' to a canonical comparison key."""
    s = re.sub(r"[\s_-]+", " ", value.strip().lower())
    m = re.fullmatch(r"(?:batch\s*)?(\d+)", s)
    if m:
        return f"batch {m.group(1)}"
    return s


def _split_list_field(value: str) -> list[str]:
    """Split comma/newline/semicolon separated items while preserving order and deduplicating."""
    if not value:
        return []
    parts = re.split(r"[\n,;]+", value)
    seen: set[str] = set()
    out: list[str] = []
    for part in parts:
        cleaned = re.sub(r"^[\s•\-*\d.)]+", "", part).strip()
        low = cleaned.lower()
        if cleaned and low not in seen:
            seen.add(low)
            out.append(cleaned)
    return out


def _pick_col(row: dict[str, str], candidates: tuple[str, ...]) -> str:
    """Case-insensitive lookup across candidate column headers."""
    lowered = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
    for cand in candidates:
        if cand in lowered and lowered[cand]:
            return lowered[cand]
    for key, val in lowered.items():
        if any(cand in key for cand in candidates) and val:
            return val
    return ""


def fetch_sheet_title_and_csv(sheet_id: str, cache_dir: Path, gid: str | None = None) -> tuple[str, str]:
    """Fetch spreadsheet title and CSV text via public tab export or gdrive CLI."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    csv_path = cache_dir / f"{sheet_id}_{gid or 'default'}.csv"
    title = f"Sheet {sheet_id[:8]}"

    if shutil.which("gdrive"):
        info_res = subprocess.run(
            ["gdrive", "readonly", "info", sheet_id, "--json"],
            capture_output=True,
            text=True,
        )
        if info_res.returncode == 0:
            try:
                title = json.loads(info_res.stdout).get("name") or title
            except json.JSONDecodeError:
                pass
        if not gid:
            exp_res = subprocess.run(
                ["gdrive", "readonly", "export", sheet_id, str(csv_path), "--format", "csv"],
                capture_output=True,
                text=True,
            )
            if exp_res.returncode == 0 and csv_path.exists():
                return title, csv_path.read_text(encoding="utf-8", errors="replace")

    export_url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv"
    if gid:
        export_url += f"&gid={gid}"
    try:
        with urllib.request.urlopen(export_url, timeout=20) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            csv_path.write_text(raw, encoding="utf-8")
            return title, raw
    except Exception as exc:
        raise RuntimeError(
            "Failed to read Google Sheet. Ensure `gdrive` CLI is authenticated or the sheet is link-readable."
        ) from exc


def parse_csv_rows(csv_text: str) -> list[dict[str, str]]:
    """Parse CSV text into normalized row dicts, skipping leading blank header rows."""
    lines = csv_text.splitlines()
    reader = csv.reader(lines)
    all_rows = [r for r in reader if any(cell.strip() for cell in r)]
    if not all_rows:
        return []

    header_idx = 0
    for idx, row in enumerate(all_rows[:5]):
        joined = " ".join(c.lower() for c in row)
        if "topic" in joined or "keyword" in joined or "batch" in joined:
            header_idx = idx
            break

    headers = [h.strip() for h in all_rows[header_idx]]
    records: list[dict[str, str]] = []
    for row in all_rows[header_idx + 1 :]:
        padded = row + [""] * max(0, len(headers) - len(row))
        records.append({headers[i]: padded[i].strip() for i in range(len(headers)) if headers[i]})
    return records


def filter_batch_rows(rows: list[dict[str, str]], page_spec: str) -> list[TopicSpec]:
    """Filter rows by batch ('Batch 2', '2'), row range ('rows 2-7', '2-7'), or 'all'."""
    spec_clean = page_spec.strip()
    range_match = _ROW_RANGE_RE.fullmatch(spec_clean)
    all_mode = spec_clean.lower() in {"all", "*"}
    target = _normalize_batch_token(spec_clean)
    current_batch = ""
    matched: list[TopicSpec] = []

    for offset, row in enumerate(rows, start=2):
        batch_val = _pick_col(row, ("batch", "batch no", "batch number", "page", "tab"))
        if batch_val:
            current_batch = batch_val
        effective_batch = batch_val or current_batch

        if all_mode:
            include = True
        elif range_match:
            start_r, end_r = int(range_match.group(1)), int(range_match.group(2))
            include = start_r <= offset <= end_r
        else:
            include = _normalize_batch_token(effective_batch) == target

        if not include:
            continue

        title = _pick_col(row, ("topic", "blog topic", "title", "blog title", "headline"))
        if not title:
            continue
        subtopics_raw = _pick_col(row, ("subtopics", "subtopic", "sub-topics", "outline", "headings"))
        keywords_raw = _pick_col(row, ("keywords", "target keywords", "keyword", "primary keywords"))
        matched.append(
            TopicSpec(
                row_number=offset,
                batch=effective_batch or spec_clean,
                title=title,
                subtopics=_split_list_field(subtopics_raw),
                keywords=_split_list_field(keywords_raw),
                raw=row,
            )
        )
    return matched


def load_batch_topics(sheet_url_or_id: str, page_spec: str, cache_dir: Path) -> tuple[str, str, list[TopicSpec]]:
    """High-level helper returning `(sheet_id, sheet_title, topics)` for the requested page/batch."""
    sheet_id = extract_sheet_id(sheet_url_or_id)
    gid = extract_gid(sheet_url_or_id)
    sheet_title, csv_text = fetch_sheet_title_and_csv(sheet_id, cache_dir, gid=gid)
    rows = parse_csv_rows(csv_text)
    topics = filter_batch_rows(rows, page_spec)
    return sheet_id, sheet_title, topics
