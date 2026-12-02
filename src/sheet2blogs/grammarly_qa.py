"""Grammarly Pro Humanizer + AI Detection (<10%) & Plagiarism (<10%) gate wrapper."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

from .formatter import BlogDraft, apply_humanized_blocks, draft_to_plain_blocks, render_html


def _ensure_harness_on_path() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    bundled = repo_root / "grammarly_harness"
    if bundled.exists() and str(bundled) not in sys.path:
        sys.path.insert(0, str(bundled))


def humanize_blocks_via_grammarly(
    blocks: list[str],
    chunk_size: int = 16,
    scan_timeout_sec: int = 75,
) -> list[str]:
    """Run plain-text paragraphs through Grammarly Pro's The Humanizer in balanced chunks."""
    _ensure_harness_on_path()
    from cli_anything.grammarly.utils import grammarly_backend as gb

    out_blocks: list[str] = []
    for start in range(0, len(blocks), chunk_size):
        chunk = blocks[start : start + chunk_size]
        payload = "\n\n".join(chunk)
        with gb.browser_session(headless=False) as (page, _ctx):
            page.goto(gb.APP_URL, wait_until="domcontentloaded", timeout=45_000)
            new_btn = gb._wait_for_first_visible(page, gb.DEFAULT_SELECTORS["new_doc_button"], timeout_ms=45_000)
            if new_btn is not None:
                new_btn.click()
            ed = gb._wait_for_first_visible(page, gb.DEFAULT_SELECTORS["editor"], timeout_ms=45_000)
            time.sleep(2.5)
            gb._populate_editor(page, ed, payload)
            time.sleep(2.5)
            gb._reset_editor_scroll(page)
            res = gb._humanize_active_page(page, scan_timeout_sec=scan_timeout_sec)
            raw_txt = res.get("text") or page.evaluate(
                "() => (document.querySelector('div[role=\"textbox\"][contenteditable=\"true\"].kr-slate-editor')?.innerText || '').trim()"
            )
        parsed = [ln.strip() for ln in raw_txt.splitlines() if ln.strip()]
        if len(parsed) != len(chunk):
            raise RuntimeError(
                f"Humanizer chunk paragraph mismatch (expected {len(chunk)}, got {len(parsed)}). "
                "Keep input blocks single-paragraph plain text."
            )
        out_blocks.extend(parsed)
        time.sleep(3.5)
    return out_blocks


def run_grammarly_qa_check(
    html_path: Path,
    qa_json_path: Path,
    screenshot_path: Path,
    report_path: Path,
    title: str,
    keywords: list[str],
    max_ai_pct: float = 10.0,
    max_plag_pct: float = 10.0,
    scan_timeout_sec: int = 90,
) -> dict[str, Any]:
    """Run Grammarly Pro AI Detection + Plagiarism check, save PNG proofs & markdown QA report."""
    _ensure_harness_on_path()
    from cli_anything.grammarly.core.document import load_document
    from cli_anything.grammarly.core.export import render_report
    from cli_anything.grammarly.core.project import create_project, open_project, record_check_run, save_project
    from cli_anything.grammarly.utils import grammarly_backend as gb

    loaded = load_document(str(html_path))
    proj = open_project(str(qa_json_path)) if qa_json_path.exists() else create_project(
        name=html_path.stem,
        profile_name="simpleplan",
        max_ai_pct=max_ai_pct,
        max_plagiarism_pct=max_plag_pct,
    )
    proj["document"] = {**loaded, "keywords": keywords}
    save_project(proj, str(qa_json_path))

    check_res = gb.run_check(
        text=loaded["plain_text"],
        title=title[:80],
        mode="full",
        headless=False,
        screenshot_path=str(screenshot_path),
        scan_timeout_sec=scan_timeout_sec,
    )
    record_check_run(proj, check_res)
    save_project(proj, str(qa_json_path))

    report_md = render_report(proj, preset="markdown")
    report_path.write_text(report_md, encoding="utf-8")
    return proj["checks"][-1]


def process_draft_with_grammarly(
    draft: BlogDraft,
    keywords: list[str],
    out_dir: Path,
    slug: str,
    max_ai_pct: float = 10.0,
    max_plag_pct: float = 10.0,
    skip_humanize: bool = False,
) -> tuple[Path, dict[str, Any]]:
    """Humanize draft in Grammarly Pro, render clean HTML, and verify AI/Plagiarism pass < 10%."""
    out_dir.mkdir(parents=True, exist_ok=True)
    working_draft = draft
    if not skip_humanize:
        blocks = draft_to_plain_blocks(draft)
        humanized = humanize_blocks_via_grammarly(blocks)
        working_draft = apply_humanized_blocks(draft, humanized)

    html_path = out_dir / f"{slug}.html"
    html_path.write_text(render_html(working_draft, keywords), encoding="utf-8")

    qa_json_path = out_dir / f"{slug}_qa.json"
    screenshot_path = out_dir / f"{slug}_final.png"
    report_path = out_dir / f"{slug}_qa_report.md"

    latest_check = run_grammarly_qa_check(
        html_path=html_path,
        qa_json_path=qa_json_path,
        screenshot_path=screenshot_path,
        report_path=report_path,
        title=working_draft.title,
        keywords=keywords,
        max_ai_pct=max_ai_pct,
        max_plag_pct=max_plag_pct,
    )
    return html_path, latest_check
