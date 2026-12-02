"""End-to-end orchestrator: Google Sheet + Batch -> Draft -> Grammarly QA -> Shared Drive Folder."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .drive_publisher import create_drive_folder, share_folder_anyone, upload_html_as_styled_doc
from .grammarly_qa import process_draft_with_grammarly
from .sheet_reader import load_batch_topics
from .writer import draft_blog, load_brand_config


def _slugify(idx: int, title: str) -> str:
    stem = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:52]
    return f"{idx:02d}_{stem}"


def run_pipeline(
    sheet_url_or_id: str,
    batch: str,
    out_dir: Path,
    brand_config_path: str | Path | None = None,
    folder_name: str | None = None,
    parent_folder_id: str | None = None,
    share_role: str | None = "writer",
    provider: str = "auto",
    model: str | None = None,
    max_ai_pct: float = 10.0,
    max_plag_pct: float = 10.0,
    skip_humanize: bool = False,
) -> dict[str, Any]:
    """Run the full pipeline and return summary JSON including the Drive folder URL."""
    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    brand = load_brand_config(brand_config_path)

    sheet_id, sheet_title, topics = load_batch_topics(sheet_url_or_id, batch, cache_dir=out_dir / ".cache")
    if not topics:
        raise RuntimeError(f"No rows matched batch={batch!r} in sheet {sheet_id}")

    target_folder_name = folder_name or f"{sheet_title} - {batch}"
    folder_id, folder_url = create_drive_folder(target_folder_name, parent_id=parent_folder_id)

    published: list[dict[str, Any]] = []
    for idx, topic in enumerate(topics, start=1):
        slug = _slugify(idx, topic.title)
        draft = draft_blog(topic, brand=brand, provider=provider, model=model)
        html_path, check_res = process_draft_with_grammarly(
            draft=draft,
            keywords=topic.keywords,
            out_dir=out_dir,
            slug=slug,
            max_ai_pct=max_ai_pct,
            max_plag_pct=max_plag_pct,
            skip_humanize=skip_humanize,
        )
        doc = upload_html_as_styled_doc(html_path=html_path, title=draft.title, folder_id=folder_id)
        published.append(
            {
                "index": idx,
                "title": doc.title,
                "doc_id": doc.doc_id,
                "doc_url": doc.url,
                "html_path": str(html_path),
                "ai_pct": check_res.get("ai_pct"),
                "plagiarism_pct": check_res.get("plagiarism_pct"),
                "overall_score": check_res.get("overall_score"),
                "gate_status": (check_res.get("gate") or {}).get("status"),
            }
        )

    if share_role in ("writer", "reader", "commenter"):
        share_folder_anyone(folder_id, role=share_role)

    manifest = {
        "sheet_id": sheet_id,
        "sheet_title": sheet_title,
        "batch": batch,
        "drive_folder_id": folder_id,
        "drive_folder_url": folder_url,
        "share_role": share_role,
        "blogs": published,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
