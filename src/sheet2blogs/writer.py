"""LLM blog drafter producing structured JSON BlogDrafts aligned with SimplePlan Media rules."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .formatter import BlogDraft
from .sheet_reader import TopicSpec


def load_brand_config(path: str | Path | None) -> dict[str, Any]:
    """Load optional YAML or JSON brand/product fact sheet."""
    if not path:
        return {}
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Brand config not found: {p}")
    raw = p.read_text(encoding="utf-8")
    if p.suffix.lower() == ".json":
        return json.loads(raw) or {}
    import yaml

    return yaml.safe_load(raw) or {}


def build_prompt(topic: TopicSpec, brand: dict[str, Any]) -> str:
    """Build strict SimplePlan Media drafting prompt for a single TopicSpec."""
    brand_block = ""
    if brand:
        facts = "\n".join(f"- {f}" for f in brand.get("verified_facts", []))
        brand_block = (
            f"\nBrand: {brand.get('brand_name', '')} | Product: {brand.get('product_name', '')}\n"
            f"Website CTA: {brand.get('cta', brand.get('website', ''))}\n"
            f"Tone: {brand.get('tone', '')}\n"
            f"Verified facts ONLY (never invent dosages, ingredients, or lab metrics):\n{facts}\n"
        )

    subtopics_str = "\n".join(f"- {s}" for s in topic.subtopics) if topic.subtopics else "- Use logical subtopics"
    keywords_str = ", ".join(topic.keywords) if topic.keywords else topic.title

    return f"""Write a comprehensive, evidence-grounded SEO blog post in JSON matching this exact schema:
{{
  "title": "string",
  "intro_paragraphs": ["string", "string"],
  "key_takeaways": ["string", ... 5 to 6 concise bullets ...],
  "sections": [
    {{
      "heading": "string",
      "paragraphs": ["string", ...],
      "bullets": ["string", ... optional ...],
      "subsections": [{{"heading": "string", "paragraphs": ["string", ...]}}]
    }}
  ],
  "conclusion_heading": "Conclusion: ...",
  "conclusion_paragraphs": ["string", "string"],
  "faqs": [["Question?", "Direct answer."], ... 5 to 7 items ...]
}}

Topic: {topic.title}
Subtopics to cover across 5-6 H2 sections:
{subtopics_str}

Target keywords to weave naturally (15+ total mentions across body/lists/FAQ answers, exact spelling, no stuffing):
{keywords_str}
{brand_block}
Mandatory style rules:
1. Total length ~1,500 words. Intro must be 70-100 words total and answer the title question immediately.
2. Active voice, clear short-to-medium sentences, zero fluff.
3. ZERO em dashes (—) or en dashes (–). Use commas, periods, or parentheses instead.
4. ZERO comparisons in copy, and ZERO "not just X, it's Y" or "not only ... but also" constructions.
5. Never put bold markdown (**), HTML tags, or color spans in any JSON field.
6. End sections with a clear insight rather than a sales pitch; include one natural product section + CTA if brand info is provided.
Return ONLY valid JSON."""


def _parse_draft_json(raw_text: str) -> BlogDraft:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    data = json.loads(cleaned)
    return BlogDraft(
        title=data["title"],
        intro_paragraphs=list(data.get("intro_paragraphs", [])),
        key_takeaways=list(data.get("key_takeaways", [])),
        sections=list(data.get("sections", [])),
        conclusion_heading=data.get("conclusion_heading", "Conclusion"),
        conclusion_paragraphs=list(data.get("conclusion_paragraphs", [])),
        faqs=[(str(q), str(a)) for q, a in data.get("faqs", [])],
    )


def draft_blog(
    topic: TopicSpec,
    brand: dict[str, Any] | None = None,
    provider: str = "auto",
    model: str | None = None,
) -> BlogDraft:
    """Generate a structured BlogDraft using Gemini (`GEMINI_API_KEY`) or OpenAI (`OPENAI_API_KEY`)."""
    prompt = build_prompt(topic, brand or {})
    chosen = provider.lower()
    if chosen == "auto":
        if os.environ.get("GEMINI_API_KEY"):
            chosen = "gemini"
        elif os.environ.get("OPENAI_API_KEY"):
            chosen = "openai"
        else:
            raise RuntimeError("No LLM API key found. Set GEMINI_API_KEY or OPENAI_API_KEY.")

    if chosen == "gemini":
        from google import genai
        from google.genai import types

        client = genai.Client()
        resp = client.models.generate_content(
            model=model or "gemini-2.5-flash",
            contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.7),
        )
        return _parse_draft_json(resp.text)

    if chosen == "openai":
        from openai import OpenAI

        client = OpenAI()
        resp = client.chat.completions.create(
            model=model or "gpt-4o",
            response_format={"type": "json_object"},
            messages=[{"role": "user", "content": prompt}],
            temperature=0.7,
        )
        return _parse_draft_json(resp.choices[0].message.content or "{}")

    raise ValueError(f"Unsupported LLM provider: {provider!r}")
