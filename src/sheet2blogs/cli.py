"""Minimal CLI entry point for sheet2blogs: pass just the Sheet link and page/batch spec."""

from __future__ import annotations

import json
import os
from pathlib import Path

import click

from .pipeline import run_pipeline
from .sheet_reader import load_batch_topics


def _load_dotenv_if_present() -> None:
    """Load key=value pairs from .env without requiring python-dotenv."""
    for candidate in (Path.cwd() / ".env", Path(__file__).resolve().parents[2] / ".env"):
        if not candidate.exists():
            continue
        for line in candidate.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            k, v = s.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k and k not in os.environ and v:
                os.environ[k] = v


def _execute_and_print(
    sheet: str,
    page: str,
    out_dir: str = "output",
    brand_config: str | None = None,
    folder_name: str | None = None,
    parent_folder_id: str | None = None,
    share_role: str = "writer",
    provider: str = "auto",
    model: str | None = None,
    max_ai_pct: float = 10.0,
    max_plag_pct: float = 10.0,
    skip_humanize: bool = False,
    json_out: bool = False,
) -> None:
    _load_dotenv_if_present()
    manifest = run_pipeline(
        sheet_url_or_id=sheet,
        batch=page,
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


class _DefaultRunGroup(click.Group):
    """Allow `sheet2blogs <SHEET_LINK> <PAGE_SPEC>` without needing the `run` subcommand."""

    def resolve_command(self, ctx: click.Context, args: list[str]):
        if args and args[0] not in self.commands and not args[0].startswith("-"):
            return "run", self.commands["run"], args
        return super().resolve_command(ctx, args)


@click.group(cls=_DefaultRunGroup, invoke_without_command=True)
@click.pass_context
def main(ctx: click.Context) -> None:
    """Pass a Google Sheet link and batch/page spec -> get a shared Google Drive folder link."""
    if ctx.invoked_subcommand is None:
        sheet = click.prompt("Google Sheet link or ID")
        page = click.prompt("Batch or page spec (e.g. Batch 2, rows 2-7, or all)")
        _execute_and_print(sheet=sheet, page=page)


@main.command()
@click.argument("sheet_arg", required=False)
@click.argument("page_arg", required=False)
@click.option("--sheet", "sheet_opt", default=None, help="Google Sheet URL or spreadsheet ID.")
@click.option("--batch", "--page", "page_opt", default=None, help='Batch, row range, or "all" (e.g. "Batch 2").')
@click.option("--out", "out_dir", default="output", show_default=True, help="Output directory.")
@click.option("--brand", "brand_config", default=None, help="Optional YAML/JSON brand facts file.")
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
    sheet_arg: str | None,
    page_arg: str | None,
    sheet_opt: str | None,
    page_opt: str | None,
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
    """Run with 2 minimal inputs: `sheet2blogs "<SHEET_LINK>" "<BATCH_OR_PAGE>"`."""
    sheet = sheet_opt or sheet_arg or click.prompt("Google Sheet link or ID")
    page = page_opt or page_arg or click.prompt("Batch or page spec (e.g. Batch 2, rows 2-7, or all)")
    _execute_and_print(
        sheet=sheet,
        page=page,
        out_dir=out_dir,
        brand_config=brand_config,
        folder_name=folder_name,
        parent_folder_id=parent_folder_id,
        share_role=share_role,
        provider=provider,
        model=model,
        max_ai_pct=max_ai_pct,
        max_plag_pct=max_plag_pct,
        skip_humanize=skip_humanize,
        json_out=json_out,
    )


@main.command("inspect-sheet")
@click.argument("sheet_arg", required=False)
@click.argument("page_arg", required=False)
@click.option("--sheet", "sheet_opt", default=None, help="Google Sheet URL or spreadsheet ID.")
@click.option("--batch", "--page", "page_opt", default=None, help='Batch, row range, or "all".')
def inspect_sheet(sheet_arg: str | None, page_arg: str | None, sheet_opt: str | None, page_opt: str | None) -> None:
    """Preview matched topics, subtopics, and keywords for a batch/page."""
    sheet = sheet_opt or sheet_arg or click.prompt("Google Sheet link or ID")
    page = page_opt or page_arg or click.prompt("Batch or page spec")
    sheet_id, sheet_title, topics = load_batch_topics(sheet, page, cache_dir=Path(".cache"))
    click.echo(json.dumps(
        {
            "sheet_id": sheet_id,
            "sheet_title": sheet_title,
            "page_spec": page,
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
