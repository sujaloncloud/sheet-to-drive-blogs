"""Document loading, HTML/Markdown/PDF normalization, and SimplePlan QA audits."""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Optional


class _HTMLTextExtractor(HTMLParser):
    """Convert blog HTML (including red keyword spans and spacers) to clean paragraphs."""

    _BLOCK_TAGS = {
        "p",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "li",
        "div",
        "blockquote",
        "tr",
        "section",
        "article",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self._chunks: list[str] = []
        self._skip_depth: int = 0
        self.title_text: Optional[str] = None
        self._in_h1: bool = False
        self._h1_buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        tag_l = tag.lower()
        if tag_l in {"script", "style", "head"}:
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return
        if tag_l == "h1":
            self._in_h1 = True
            self._h1_buf.clear()
        if tag_l == "br":
            self._chunks.append("\n")
        elif tag_l == "li":
            self._chunks.append("\n- ")
        elif tag_l in self._BLOCK_TAGS:
            self._chunks.append("\n\n")

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.lower()
        if tag_l in {"script", "style", "head"} and self._skip_depth > 0:
            self._skip_depth -= 1
            return
        if self._skip_depth > 0:
            return
        if tag_l == "h1":
            self._in_h1 = False
            candidate = "".join(self._h1_buf).strip()
            if candidate and not self.title_text:
                self.title_text = candidate
        if tag_l in self._BLOCK_TAGS:
            self._chunks.append("\n\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        cleaned = data.replace("\xa0", " ")
        self._chunks.append(cleaned)
        if self._in_h1:
            self._h1_buf.append(cleaned)

    def handle_entityref(self, name: str) -> None:
        if self._skip_depth > 0:
            return
        decoded = html.unescape(f"&{name};").replace("\xa0", " ")
        self._chunks.append(decoded)
        if self._in_h1:
            self._h1_buf.append(decoded)

    def handle_charref(self, name: str) -> None:
        if self._skip_depth > 0:
            return
        decoded = html.unescape(f"&#{name};").replace("\xa0", " ")
        self._chunks.append(decoded)
        if self._in_h1:
            self._h1_buf.append(decoded)

    def get_text(self) -> str:
        raw = "".join(self._chunks)
        lines = [re.sub(r"[ \t]+", " ", line).strip() for line in raw.splitlines()]
        joined = "\n".join(lines)
        joined = re.sub(r"\n{3,}", "\n\n", joined)
        return joined.strip()


def strip_html_to_text(raw_html: str) -> tuple[str, Optional[str]]:
    """Strip HTML tags cleanly while preserving headings, bullets, and paragraph breaks."""
    parser = _HTMLTextExtractor()
    parser.feed(raw_html)
    parser.close()
    return parser.get_text(), parser.title_text


def strip_markdown_to_text(markdown_text: str) -> tuple[str, Optional[str]]:
    """Convert Markdown blog content to clean Grammarly-ready plain text."""
    title: Optional[str] = None
    lines: list[str] = []
    for raw_line in markdown_text.splitlines():
        line = raw_line.rstrip()
        if title is None:
            m = re.match(r"^\s*#\s+(.+)$", line)
            if m:
                title = m.group(1).strip()
        line = re.sub(r"^\s*#{1,6}\s+", "", line)
        line = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line)
        line = re.sub(r"\*\*([^*]+)\*\*", r"\1", line)
        line = re.sub(r"__([^_]+)__", r"\1", line)
        line = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"\1", line)
        line = re.sub(r"`([^`]+)`", r"\1", line)
        line = re.sub(r"</?span[^>]*>", "", line, flags=re.IGNORECASE)
        line = re.sub(r"</?(?:b|strong|i|em|u)[^>]*>", "", line, flags=re.IGNORECASE)
        lines.append(line.strip())
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text, title


def extract_pdf_text(pdf_path: str | Path) -> str:
    """Extract readable text from a PDF file using pypdf."""
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError("pypdf is required to load PDF files. Install with: pip install pypdf") from exc

    reader = PdfReader(str(pdf_path))
    pages: list[str] = []
    for page in reader.pages:
        extracted = page.extract_text() or ""
        if extracted.strip():
            pages.append(extracted.strip())
    return "\n\n".join(pages).strip()


def load_document(source_path: str | Path, title: Optional[str] = None) -> dict[str, Any]:
    """Load a blog document (.html, .md, .txt, .pdf) into normalized Grammarly text."""
    path = Path(source_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Document file not found: {source_path}")

    ext = path.suffix.lower()
    detected_title: Optional[str] = None
    if ext in {".html", ".htm"}:
        raw = path.read_text(encoding="utf-8")
        plain_text, detected_title = strip_html_to_text(raw)
        fmt = "html"
    elif ext in {".md", ".markdown"}:
        raw = path.read_text(encoding="utf-8")
        plain_text, detected_title = strip_markdown_to_text(raw)
        fmt = "markdown"
    elif ext == ".pdf":
        plain_text = extract_pdf_text(path)
        fmt = "pdf"
    else:
        plain_text = path.read_text(encoding="utf-8").strip()
        fmt = "text"

    if not plain_text:
        raise ValueError(f"Loaded document contains no extractable text: {source_path}")

    resolved_title = title or detected_title or path.stem
    return {
        "title": resolved_title,
        "source_path": str(path),
        "source_format": fmt,
        "plain_text": plain_text,
        "word_count": count_words(plain_text),
    }


def count_words(text: str) -> int:
    """Count whitespace-delimited words cleanly."""
    return len(re.findall(r"\b\w+(?:['’-]\w+)*\b", text))


def count_keywords(text: str, keywords: list[str]) -> dict[str, Any]:
    """Count exact and case-insensitive occurrences of target keywords."""
    lowered = text.lower()
    per_keyword: dict[str, int] = {}
    total = 0
    for kw in keywords:
        cleaned = kw.strip()
        if not cleaned:
            continue
        pattern = re.compile(r"(?<!\w)" + re.escape(cleaned.lower()) + r"(?!\w)")
        hits = len(pattern.findall(lowered))
        per_keyword[cleaned] = hits
        total += hits
    missing = [k for k, v in per_keyword.items() if v == 0]
    return {
        "total_mentions": total,
        "unique_keywords": len(per_keyword),
        "matched_keywords": len(per_keyword) - len(missing),
        "missing_keywords": missing,
        "counts": per_keyword,
    }


def audit_document(
    plain_text: str,
    keywords: Optional[list[str]] = None,
    thresholds: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Audit local SimplePlan blog constraints prior to Grammarly submission."""
    thresholds = thresholds or {}
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", plain_text) if p.strip()]
    total_words = count_words(plain_text)

    # Intro estimation: paragraphs after optional title until likely Key Takeaways / first section
    intro_candidates: list[str] = []
    start_idx = 1 if len(paragraphs) > 1 and count_words(paragraphs[0]) <= 18 else 0
    for p in paragraphs[start_idx:]:
        first_line = p.splitlines()[0].strip().lower()
        if first_line.startswith("key takeaways") or first_line.startswith("- "):
            break
        intro_candidates.append(p)
        if len(intro_candidates) >= 2 and count_words(" ".join(intro_candidates)) >= 65:
            break
    intro_words = count_words(" ".join(intro_candidates))

    em_dash_count = plain_text.count("—")
    not_just_matches = len(
        re.findall(r"\bnot\s+just\b[^.!?\n]{1,80}\bit(?:'s|\s+is)\b", plain_text, flags=re.IGNORECASE)
    )

    kw_report = count_keywords(plain_text, keywords or [])

    min_words = int(thresholds.get("target_words_min", 1350))
    max_words = int(thresholds.get("target_words_max", 1700))
    min_kw = int(thresholds.get("min_keyword_mentions", 15))
    intro_min = int(thresholds.get("intro_words_min", 70))
    intro_max = int(thresholds.get("intro_words_max", 100))

    warnings: list[str] = []
    if total_words < min_words or total_words > max_words:
        warnings.append(f"Word count {total_words} outside target range {min_words}-{max_words}")
    if keywords and kw_report["total_mentions"] < min_kw:
        warnings.append(
            f"Keyword mentions {kw_report['total_mentions']} below minimum {min_kw}"
        )
    if em_dash_count > 0:
        warnings.append(f"Found {em_dash_count} em dash(es) (—) in text")
    if not_just_matches > 0:
        warnings.append(f"Found {not_just_matches} 'not just X, it's Y' construction(s)")

    return {
        "word_count": total_words,
        "paragraph_count": len(paragraphs),
        "estimated_intro_words": intro_words,
        "intro_target_range": [intro_min, intro_max],
        "em_dash_count": em_dash_count,
        "not_just_its_count": not_just_matches,
        "keywords": kw_report,
        "warnings": warnings,
        "ready_for_grammarly": em_dash_count == 0 and total_words > 0,
    }
