"""CLI entry point for sheet2blogs."""

from __future__ import annotations

import json
from pathlib import Path

import click

from .pipeline import run_pipeline
from .sheet_reader import load_batch_topics


@click.group()
def main() -> None:
    """Google Sheet Batch -> Grammarly Pro Verified Blogs -> Shared Google Drive Folder."""


@main.command()
@click.option("--sheet", required=True, help="Google Sheet URL or spreadsheet ID.")
@click.option("--batch", required=True, help='Batch name or number (e.g. "Batch 2" or "2").')
@click.option("--out", "out_dir", default="output", show_default=True, help="Output directory for HTML, PNGs, and QA reports.")
@click.option("--brand", "brand_config", default=None, help="Optional YAML file with verified brand/product facts.")
@click.option("--folder-name", default=None, help="Custom Google Drive folder name.")
@click.option("--parent-folder-id", default=None, help="Optional parent Google Drive folder ID.")
@click.option("--share", "share_role", type=click.Choice(["writer", "reader", "none"]), default="writer", show_default=True)
@click.option("--provider", type=click.Choice(["auto", "gemini", "openai"]), default="auto", show_default=True)
@click.option("--model", default=None, help="Override LLM model name.")
@click.option("--max-ai-pct", default=10.0, show_default=True, type=float)
@click.option("--max-plag-pct", default=10.0, show_default=True, type=float)
@click.option("--skip-humanize", is_flag=True, help="Skip Grammarly Humanizer and only run AI/Plagiarism check.")
@click.option("--json-out", is_flag=True, help="Print full JSON manifest instead of summary.")
def run(
    sheet: str,
    batch: str,
    out_dir: str,
    brand_config: str | None,
    folder_name: str | None,
    parent_folder_id: str | None,
    share_role: str,
    provider: str,
    model: str | None,
    max_ai_pct: float,
    max_plag_pct: float,
    skip_humanize: bool,
    json_out: bool,
) -> None:
    """Generate, humanize, verify, and publish an entire batch of blogs to Google Drive."""
    manifest = run_pipeline(
        sheet_url_or_id=sheet,
        batch=batch,
        out_dir=Path(out_dir),
        brand_config_path=brand_config,
        folder_name=folder_name,
        parent_folder_id=parent_folder_id,
        share_role=None if share_role == "none" else share_role,
        provider=provider,
        model=model,
        max_ai_pct=max_ai_pct,
        max_plag_pct=max_plag_pct,
        skip_humanize=skip_humanize,
    )
    if json_out:
        click.echo(json.dumps(manifest, indent=2))
        return

    click.echo(f"\nDrive Folder ({manifest['share_role'] or 'private'}): {manifest['drive_folder_url']}\n")
    for b in manifest["blogs"]:
        click.echo(
            f"  {b['index']}. {b['title']} | AI={b['ai_pct']}% | Plag={b['plagiarism_pct']}% | {b['doc_url']}"
        )


@main.command("inspect-sheet")
@click.option("--sheet", required=True, help="Google Sheet URL or spreadsheet ID.")
@click.option("--batch", required=True, help='Batch name or number (e.g. "Batch 2").')
def inspect_sheet(sheet: str, batch: str) -> None:
    """Preview matched topics, subtopics, and keywords for a batch without generating blogs."""
    sheet_id, sheet_title, topics = load_batch_topics(sheet, batch, cache_dir=Path(".cache"))
    click.echo(json.dumps(
        {
            "sheet_id": sheet_id,
            "sheet_title": sheet_title,
            "batch": batch,
            "count": len(topics),
            "topics": [
                {"row": t.row_number, "title": t.title, "subtopics": t.subtopics, "keywords": t.keywords}
                for t in topics
            ],
        },
        indent=2,
    ))


if __name__ == "__main__":
    main()
