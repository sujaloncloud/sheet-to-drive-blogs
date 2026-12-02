"""SimplePlan Media HTML blog formatter with unbolded red keywords and blank-line spacers."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class BlogDraft:
    """Structured blog content ready for humanization and HTML rendering."""

    title: str
    intro_paragraphs: list[str]
    key_takeaways: list[str]
    sections: list[dict]  # [{"heading": str, "paragraphs": list[str], "bullets": list[str], "subsections": [{"heading": str, "paragraphs": list[str]}]}]
    conclusion_heading: str
    conclusion_paragraphs: list[str]
    faqs: list[tuple[str, str]]


def sanitize_prose(text: str) -> str:
    """Remove em/en dashes and normalize whitespace without altering wording."""
    cleaned = text.replace("—", ", ").replace("–", "-")
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    return cleaned.strip()


def compile_keyword_pattern(keywords: list[str]) -> re.Pattern[str] | None:
    """Compile a case-insensitive boundary regex preferring longest keywords first."""
    unique = sorted({k.strip() for k in keywords if k.strip()}, key=len, reverse=True)
    if not unique:
        return None
    return re.compile(r"\b(" + "|".join(re.escape(k) for k in unique) + r")\b", re.IGNORECASE)


def wrap_keywords_red(text: str, pattern: re.Pattern[str] | None) -> str:
    """Wrap matching target keywords in `<span style="color:red">...</span>` (plain body/list text only)."""
    cleaned = sanitize_prose(text)
    if not pattern:
        return cleaned
    return pattern.sub(r'<span style="color:red">\1</span>', cleaned)


def render_html(draft: BlogDraft, keywords: list[str]) -> str:
    """Render a BlogDraft into SimplePlan Media compliant HTML (`<p>&nbsp;</p>` spacers, unbolded red keywords)."""
    pat = compile_keyword_pattern(keywords)
    parts: list[str] = ["<html>", "<body>", f"<h1>{sanitize_prose(draft.title)}</h1>"]

    for para in draft.intro_paragraphs:
        if para.strip():
            parts.append(f"<p>{wrap_keywords_red(para, pat)}</p>")
    parts.append("<p>&nbsp;</p>")

    if draft.key_takeaways:
        parts.append("<h2>Key Takeaways</h2>")
        parts.append("<ul>")
        for item in draft.key_takeaways:
            if item.strip():
                parts.append(f"<li>{wrap_keywords_red(item, pat)}</li>")
        parts.append("</ul>")
        parts.append("<p>&nbsp;</p>")

    for sec in draft.sections:
        parts.append(f"<h2>{sanitize_prose(sec['heading'])}</h2>")
        for para in sec.get("paragraphs", []):
            if para.strip():
                parts.append(f"<p>{wrap_keywords_red(para, pat)}</p>")
        if sec.get("bullets"):
            parts.append("<ul>")
            for item in sec["bullets"]:
                if item.strip():
                    parts.append(f"<li>{wrap_keywords_red(item, pat)}</li>")
            parts.append("</ul>")
        for sub in sec.get("subsections", []):
            parts.append(f"<h3>{sanitize_prose(sub['heading'])}</h3>")
            for para in sub.get("paragraphs", []):
                if para.strip():
                    parts.append(f"<p>{wrap_keywords_red(para, pat)}</p>")
        parts.append("<p>&nbsp;</p>")

    parts.append(f"<h2>{sanitize_prose(draft.conclusion_heading)}</h2>")
    for para in draft.conclusion_paragraphs:
        if para.strip():
            parts.append(f"<p>{wrap_keywords_red(para, pat)}</p>")
    parts.append("<p>&nbsp;</p>")

    if draft.faqs:
        parts.append("<h2>FAQs</h2>")
        parts.append("<p>&nbsp;</p>")
        for q, a in draft.faqs:
            parts.append(f"<p><b>{sanitize_prose(q)}</b></p>")
            parts.append("<p>&nbsp;</p>")
            parts.append(f"<p>{wrap_keywords_red(a, pat)}</p>")
            parts.append("<p>&nbsp;</p>")

    parts.extend(["</body>", "</html>"])
    return "\n".join(parts)


def draft_to_plain_blocks(draft: BlogDraft) -> list[str]:
    """Flatten editable prose blocks (`intro`, `takeaways`, `sections`, `conclusion`, `faq answers`) for Humanizer."""
    blocks: list[str] = []
    blocks.extend(p.strip() for p in draft.intro_paragraphs if p.strip())
    blocks.extend(f"- {t.strip()}" for t in draft.key_takeaways if t.strip())
    for sec in draft.sections:
        blocks.extend(p.strip() for p in sec.get("paragraphs", []) if p.strip())
        blocks.extend(f"- {b.strip()}" for b in sec.get("bullets", []) if b.strip())
        for sub in sec.get("subsections", []):
            blocks.extend(p.strip() for p in sub.get("paragraphs", []) if p.strip())
    blocks.extend(p.strip() for p in draft.conclusion_paragraphs if p.strip())
    blocks.extend(a.strip() for _, a in draft.faqs if a.strip())
    return blocks


def apply_humanized_blocks(draft: BlogDraft, humanized: list[str]) -> BlogDraft:
    """Map humanized plain blocks back into the exact BlogDraft structure (preserving headings & FAQ questions)."""
    expected = len(draft_to_plain_blocks(draft))
    if len(humanized) != expected:
        raise ValueError(f"Humanizer returned {len(humanized)} blocks, expected {expected}")

    it = iter(humanized)
    new_intro = [next(it) for p in draft.intro_paragraphs if p.strip()]
    new_takeaways = [re.sub(r"^-\s*", "", next(it)) for t in draft.key_takeaways if t.strip()]
    new_sections = []
    for sec in draft.sections:
        new_sec = {
            "heading": sec["heading"],
            "paragraphs": [next(it) for p in sec.get("paragraphs", []) if p.strip()],
            "bullets": [re.sub(r"^-\s*", "", next(it)) for b in sec.get("bullets", []) if b.strip()],
            "subsections": [
                {"heading": sub["heading"], "paragraphs": [next(it) for p in sub.get("paragraphs", []) if p.strip()]}
                for sub in sec.get("subsections", [])
            ],
        }
        new_sections.append(new_sec)
    new_conclusion = [next(it) for p in draft.conclusion_paragraphs if p.strip()]
    new_faqs = [(q, next(it)) for q, _ in draft.faqs]
    return BlogDraft(
        title=draft.title,
        intro_paragraphs=new_intro,
        key_takeaways=new_takeaways,
        sections=new_sections,
        conclusion_heading=draft.conclusion_heading,
        conclusion_paragraphs=new_conclusion,
        faqs=new_faqs,
    )
