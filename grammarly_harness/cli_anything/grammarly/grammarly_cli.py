#!/usr/bin/env python3
"""Grammarly CLI — Agent-native CLI harness for Grammarly Web & SimplePlan QA."""

from __future__ import annotations

import functools
import json
import shlex
import sys
from pathlib import Path
from typing import Any, Callable, Optional

import click

from cli_anything.grammarly import __version__
from cli_anything.grammarly.core import document as doc_mod
from cli_anything.grammarly.core import export as export_mod
from cli_anything.grammarly.core import project as proj_mod
from cli_anything.grammarly.core.session import Session
from cli_anything.grammarly.utils import grammarly_backend as backend
from cli_anything.grammarly.utils.repl_skin import ReplSkin

_session: Optional[Session] = None
_json_output: bool = False
_repl_mode: bool = False
_dry_run: bool = False
_profile_dir: Optional[str] = None


def get_session() -> Session:
    """Return the global stateful Grammarly QA session."""
    global _session
    if _session is None:
        _session = Session()
    return _session


def output(data: Any, message: str = "") -> None:
    """Emit command output as JSON when --json is set, or formatted human text."""
    if _json_output:
        click.echo(json.dumps(data, indent=2, ensure_ascii=False, default=str))
        return
    if message:
        click.echo(message)
    if isinstance(data, dict):
        _print_dict(data)
    elif isinstance(data, list):
        _print_list(data)
    elif data is not None:
        click.echo(str(data))


def _print_dict(data: dict[str, Any], indent: int = 0) -> None:
    prefix = "  " * indent
    for key, val in data.items():
        if isinstance(val, dict):
            click.echo(f"{prefix}{key}:")
            _print_dict(val, indent + 1)
        elif isinstance(val, list):
            click.echo(f"{prefix}{key}:")
            _print_list(val, indent + 1)
        else:
            click.echo(f"{prefix}{key}: {val}")


def _print_list(items: list[Any], indent: int = 0) -> None:
    prefix = "  " * indent
    for idx, item in enumerate(items):
        if isinstance(item, dict):
            click.echo(f"{prefix}[{idx}]")
            _print_dict(item, indent + 1)
        else:
            click.echo(f"{prefix}- {item}")


def handle_error(func: Callable[..., Any]) -> Callable[..., Any]:
    """Consistent error formatting and exit behavior across CLI and REPL."""

    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return func(*args, **kwargs)
        except (RuntimeError, ValueError, FileNotFoundError, FileExistsError, IndexError) as exc:
            if _json_output:
                click.echo(
                    json.dumps(
                        {"error": str(exc), "type": type(exc).__name__},
                        ensure_ascii=False,
                    )
                )
            else:
                click.echo(f"Error: {exc}", err=True)
            if not _repl_mode:
                sys.exit(1)
            return None

    return wrapper


def _require_project() -> Session:
    sess = get_session()
    if not sess.has_project():
        raise RuntimeError(
            "No project loaded. Pass --project <file.json> or run `project create`."
        )
    return sess


def _resolve_keywords(keywords_opt: Optional[str], keywords_file: Optional[str]) -> list[str]:
    result: list[str] = []
    if keywords_opt:
        result.extend(part.strip() for part in keywords_opt.split(",") if part.strip())
    if keywords_file:
        path = Path(keywords_file).expanduser()
        if not path.is_file():
            raise FileNotFoundError(f"Keywords file not found: {keywords_file}")
        for line in path.read_text(encoding="utf-8").splitlines():
            cleaned = line.strip()
            if cleaned and not cleaned.startswith("#"):
                result.append(cleaned)
    return result


# ── Main CLI Group ────────────────────────────────────────────────────────────


@click.group(invoke_without_command=True)
@click.option("--json", "use_json", is_flag=True, help="Output machine-readable JSON.")
@click.option("--project", "project_path", type=str, default=None, help="Path to project JSON file.")
@click.option(
    "--dry-run",
    "dry_run",
    is_flag=True,
    default=False,
    help="Simulate mutations and checks without saving project changes or launching browser.",
)
@click.option(
    "--profile-dir",
    type=str,
    default=None,
    help="Persistent Chromium profile dir (defaults to ~/.cli-anything-grammarly/profile).",
)
@click.version_option(version=__version__)
@click.pass_context
def cli(
    ctx: click.Context,
    use_json: bool,
    project_path: Optional[str],
    dry_run: bool,
    profile_dir: Optional[str],
) -> None:
    """Grammarly CLI — Automated Grammarly Web QA, AI detection, and Plagiarism checks.

    Run without a subcommand to enter the interactive REPL.
    """
    global _json_output, _dry_run, _profile_dir
    _json_output = use_json
    _dry_run = dry_run
    _profile_dir = profile_dir

    sess = get_session()
    if project_path:
        try:
            proj = proj_mod.open_project(project_path)
            sess.set_project(proj, str(Path(project_path).expanduser().resolve()), modified=False)
        except (FileNotFoundError, ValueError) as exc:
            if _json_output:
                click.echo(json.dumps({"error": str(exc), "type": type(exc).__name__}))
            else:
                click.echo(f"Error: {exc}", err=True)
            sys.exit(1)

    if ctx.invoked_subcommand is None:
        ctx.invoke(repl)


@cli.result_callback()
def auto_save_on_exit(
    result: Any,
    use_json: bool,
    project_path: Optional[str],
    dry_run: bool,
    profile_dir: Optional[str],
    **kwargs: Any,
) -> None:
    """Auto-save project after one-shot mutations unless --dry-run or REPL mode."""
    if _repl_mode or dry_run or _dry_run:
        return
    sess = get_session()
    if sess.has_project() and sess._modified and sess.project_path:
        try:
            sess.save_session()
        except Exception as exc:
            click.echo(f"Warning: Auto-save failed: {exc}", err=True)


# ── Auth & Runtime Group ──────────────────────────────────────────────────────


@cli.group("auth")
def auth_group() -> None:
    """Manage Playwright runtime and persistent Grammarly browser login."""


@auth_group.command("doctor")
@handle_error
def auth_doctor() -> None:
    """Check Playwright, Chromium binary, profile state, and pypdf."""
    output(backend.doctor(profile_dir=_profile_dir))


@auth_group.command("login")
@click.option("--url", default=backend.APP_URL, show_default=True, help="Grammarly URL to open.")
@click.option("--timeout", default=180, show_default=True, type=int, help="Auth poll timeout in seconds.")
@click.option("--browser-channel", default=None, help="Optional Playwright channel (e.g. chrome).")
@click.option("--no-wait", is_flag=True, help="Open login page and return immediately without polling.")
@handle_error
def auth_login(url: str, timeout: int, browser_channel: Optional[str], no_wait: bool) -> None:
    """Open Grammarly in headed Chromium so you can sign in once to the persistent profile."""
    res = backend.auth_login(
        url=url,
        profile_dir=_profile_dir,
        timeout_sec=timeout,
        browser_channel=browser_channel,
        wait_for_auth=not no_wait,
    )
    output(res)


@auth_group.command("status")
@click.option("--url", default=backend.APP_URL, show_default=True, help="Grammarly URL to check.")
@click.option("--headless", is_flag=True, help="Run Chromium headlessly (note: Grammarly may invalidate headless sessions).")
@click.option("--browser-channel", default=None, help="Optional Playwright channel.")
@handle_error
def auth_status(url: str, headless: bool, browser_channel: Optional[str]) -> None:
    """Verify whether the persistent profile is signed into Grammarly."""
    res = backend.auth_status(
        url=url,
        profile_dir=_profile_dir,
        headless=headless,
        browser_channel=browser_channel,
    )
    output(res)


@auth_group.command("logout")
@click.option("--confirm", is_flag=True, help="Confirm removing the persistent browser profile.")
@handle_error
def auth_logout(confirm: bool) -> None:
    """Delete the local persistent browser profile directory."""
    output(backend.auth_logout(profile_dir=_profile_dir, confirm=confirm))


# ── Project Group ─────────────────────────────────────────────────────────────


@cli.group("project")
def project_group() -> None:
    """Create, open, inspect, and manage Grammarly QA project files."""


@project_group.command("profiles")
@handle_error
def project_profiles() -> None:
    """List built-in QA threshold profiles."""
    output(proj_mod.list_profiles())


@project_group.command("create")
@click.option("-o", "--output", "out_path", required=True, type=str, help="Destination project JSON path.")
@click.option("-n", "--name", default=None, help="Project name (defaults to output file stem).")
@click.option(
    "-p",
    "--profile",
    type=click.Choice(sorted(proj_mod.PROFILES.keys())),
    default="simpleplan",
    show_default=True,
    help="QA threshold profile.",
)
@click.option("--max-ai", type=float, default=None, help="Override max AI percentage threshold.")
@click.option("--max-plagiarism", type=float, default=None, help="Override max plagiarism threshold.")
@click.option("--keywords", default=None, help="Comma-separated target SEO keywords.")
@click.option("--keywords-file", default=None, help="File with one target keyword per line.")
@click.option("--sheet-url", default=None, help="Source topic sheet URL.")
@click.option("--doc-url", default=None, help="Target Google Doc URL.")
@handle_error
def project_create(
    out_path: str,
    name: Optional[str],
    profile: str,
    max_ai: Optional[float],
    max_plagiarism: Optional[float],
    keywords: Optional[str],
    keywords_file: Optional[str],
    sheet_url: Optional[str],
    doc_url: Optional[str],
) -> None:
    """Create a new Grammarly QA project file."""
    target = Path(out_path).expanduser().resolve()
    kw_list = _resolve_keywords(keywords, keywords_file)
    proj = proj_mod.create_project(
        name=name or target.stem,
        profile=profile,
        max_ai_pct=max_ai,
        max_plagiarism_pct=max_plagiarism,
        keywords=kw_list,
        sheet_url=sheet_url,
        doc_url=doc_url,
    )
    sess = get_session()
    sess.set_project(proj, str(target), modified=True)
    if not _dry_run:
        saved_path = sess.save_session(str(target))
    else:
        saved_path = str(target)
    output({"created": saved_path, "dry_run": _dry_run, "info": proj_mod.get_project_info(proj)})


@project_group.command("open")
@click.argument("path", type=str)
@handle_error
def project_open(path: str) -> None:
    """Open an existing Grammarly QA project JSON file."""
    proj = proj_mod.open_project(path)
    abs_path = str(Path(path).expanduser().resolve())
    sess = get_session()
    sess.set_project(proj, abs_path, modified=False)
    output({"opened": abs_path, "info": proj_mod.get_project_info(proj)})


@project_group.command("save")
@click.argument("path", type=str, required=False, default=None)
@handle_error
def project_save(path: Optional[str]) -> None:
    """Save the active project JSON to disk."""
    sess = _require_project()
    if _dry_run:
        output({"dry_run": True, "would_save": path or sess.project_path})
        return
    saved = sess.save_session(path)
    output({"saved": saved})


@project_group.command("info")
@handle_error
def project_info() -> None:
    """Display active project configuration, loaded document, and latest check."""
    sess = _require_project()
    assert sess.project is not None
    output(proj_mod.get_project_info(sess.project))


# ── Document Group ────────────────────────────────────────────────────────────


@cli.group("doc")
def doc_group() -> None:
    """Load, normalize, and audit blog documents before Grammarly submission."""


@doc_group.command("load")
@click.argument("source_path", type=str)
@click.option("--title", default=None, help="Override document title.")
@click.option("--keywords", default=None, help="Comma-separated target SEO keywords.")
@click.option("--keywords-file", default=None, help="File with one target keyword per line.")
@handle_error
def doc_load(
    source_path: str,
    title: Optional[str],
    keywords: Optional[str],
    keywords_file: Optional[str],
) -> None:
    """Load an HTML, Markdown, TXT, or PDF draft into the active project."""
    sess = _require_project()
    assert sess.project is not None
    loaded = doc_mod.load_document(source_path, title=title)
    kw_list = _resolve_keywords(keywords, keywords_file)

    sess.snapshot("doc load")
    doc_entry = sess.project["document"]
    doc_entry.update(loaded)
    if kw_list:
        doc_entry["keywords"] = kw_list
    audit = doc_mod.audit_document(
        doc_entry["plain_text"],
        keywords=doc_entry.get("keywords", []),
        thresholds=sess.project.get("thresholds", {}),
    )
    doc_entry["local_audit"] = audit

    output(
        {
            "title": doc_entry["title"],
            "source_path": doc_entry["source_path"],
            "source_format": doc_entry["source_format"],
            "word_count": doc_entry["word_count"],
            "keywords_loaded": len(doc_entry.get("keywords", [])),
            "local_audit": audit,
        }
    )


@doc_group.command("audit")
@click.option("--file", "file_path", default=None, help="Audit a file directly without a project.")
@click.option("--keywords", default=None, help="Comma-separated target SEO keywords.")
@click.option("--keywords-file", default=None, help="File with one target keyword per line.")
@handle_error
def doc_audit(
    file_path: Optional[str],
    keywords: Optional[str],
    keywords_file: Optional[str],
) -> None:
    """Audit SimplePlan constraints (word count, intro length, keywords, em dashes)."""
    kw_list = _resolve_keywords(keywords, keywords_file)
    if file_path:
        loaded = doc_mod.load_document(file_path)
        audit = doc_mod.audit_document(loaded["plain_text"], keywords=kw_list)
        output({"title": loaded["title"], "audit": audit})
        return

    sess = _require_project()
    assert sess.project is not None
    doc_entry = sess.project["document"]
    if not doc_entry.get("plain_text"):
        raise RuntimeError("Project has no document text loaded. Run `doc load <file>` first.")
    effective_kw = kw_list or doc_entry.get("keywords", [])
    audit = doc_mod.audit_document(
        doc_entry["plain_text"],
        keywords=effective_kw,
        thresholds=sess.project.get("thresholds", {}),
    )
    sess.snapshot("doc audit")
    if kw_list:
        doc_entry["keywords"] = kw_list
    doc_entry["local_audit"] = audit
    output({"title": doc_entry["title"], "audit": audit})


@doc_group.command("show")
@click.option("--max-chars", default=1200, show_default=True, type=int, help="Preview length.")
@handle_error
def doc_show(max_chars: int) -> None:
    """Show the normalized plain text queued for Grammarly submission."""
    sess = _require_project()
    assert sess.project is not None
    doc_entry = sess.project["document"]
    text = doc_entry.get("plain_text", "")
    preview = text[:max_chars] + ("..." if len(text) > max_chars else "")
    output(
        {
            "title": doc_entry.get("title"),
            "word_count": doc_entry.get("word_count", 0),
            "char_count": len(text),
            "preview": preview,
        }
    )


# ── Check Group ───────────────────────────────────────────────────────────────


def _resolve_check_input(
    file_path: Optional[str],
    text_opt: Optional[str],
    title_opt: Optional[str],
) -> tuple[str, str, Optional[Session]]:
    sess = get_session()
    if file_path:
        loaded = doc_mod.load_document(file_path, title=title_opt)
        return loaded["plain_text"], loaded["title"], sess if sess.has_project() else None
    if text_opt:
        return text_opt, title_opt or "Inline Draft", sess if sess.has_project() else None
    if sess.has_project() and sess.project is not None:
        doc_entry = sess.project["document"]
        if doc_entry.get("plain_text"):
            return (
                doc_entry["plain_text"],
                title_opt or doc_entry.get("title") or "Untitled Blog",
                sess,
            )
    raise RuntimeError("No input text available. Pass --file, --text, or load a doc into --project.")


def _execute_check(
    mode: str,
    file_path: Optional[str],
    text_opt: Optional[str],
    title_opt: Optional[str],
    url: str,
    doc_url: Optional[str],
    screenshot: Optional[str],
    headless: bool,
    scan_timeout: int,
    browser_channel: Optional[str],
) -> None:
    text, title, sess = _resolve_check_input(file_path, text_opt, title_opt)
    resolved_shot = screenshot
    if resolved_shot is None and sess is not None and sess.project_path:
        proj_p = Path(sess.project_path)
        run_idx = len(sess.project.get("checks", [])) + 1 if sess.project else 1
        resolved_shot = str(proj_p.parent / f"{proj_p.stem}_check_{run_idx}.png")

    if _dry_run:
        plan = backend.build_dry_run(
            text=text,
            title=title,
            mode=mode,
            url=url,
            doc_url=doc_url,
            screenshot_path=resolved_shot,
        )
        output(plan)
        return

    res = backend.run_check(
        text=text,
        title=title,
        mode=mode,
        url=url,
        doc_url=doc_url,
        screenshot_path=resolved_shot,
        profile_dir=_profile_dir,
        headless=headless,
        scan_timeout_sec=scan_timeout,
        browser_channel=browser_channel,
    )

    if sess is not None and sess.project is not None:
        sess.snapshot(f"check {mode}")
        entry = proj_mod.record_check_run(sess.project, res)
        output({"check": entry, "raw_sidebar_excerpt": res.get("raw_sidebar_excerpt")})
    else:
        gate = proj_mod.evaluate_gate(
            ai_pct=res.get("ai_pct"),
            plagiarism_pct=res.get("plagiarism_pct"),
            thresholds=proj_mod.PROFILES["simpleplan"],
            screenshot_path=res.get("screenshot"),
        )
        res["gate"] = gate
        output(res)


@cli.group("check")
def check_group() -> None:
    """Execute real Grammarly AI detection, plagiarism, and grammar checks."""


@check_group.command("run")
@click.option("--file", "file_path", default=None, help="Blog file (.html, .md, .txt, .pdf).")
@click.option("--text", "text_opt", default=None, help="Inline text to check.")
@click.option("--title", default=None, help="Document title in Grammarly.")
@click.option("--url", default=backend.APP_URL, show_default=True, help="Grammarly workspace URL.")
@click.option("--doc-url", default=None, help="Existing Grammarly document URL to reuse.")
@click.option("--screenshot", default=None, help="Output PNG path for AI & Plagiarism score screenshot.")
@click.option("--headless", is_flag=True, help="Run Chromium headlessly.")
@click.option("--scan-timeout", default=60, show_default=True, type=int, help="Max scan wait in seconds.")
@click.option("--browser-channel", default=None, help="Optional Playwright browser channel.")
@handle_error
def check_run(
    file_path: Optional[str],
    text_opt: Optional[str],
    title: Optional[str],
    url: str,
    doc_url: Optional[str],
    screenshot: Optional[str],
    headless: bool,
    scan_timeout: int,
    browser_channel: Optional[str],
) -> None:
    """Run full AI Detection + Plagiarism check on Grammarly Web and capture screenshot."""
    _execute_check(
        "full",
        file_path,
        text_opt,
        title,
        url,
        doc_url,
        screenshot,
        headless,
        scan_timeout,
        browser_channel,
    )


@check_group.command("ai")
@click.option("--file", "file_path", default=None, help="Blog file (.html, .md, .txt, .pdf).")
@click.option("--text", "text_opt", default=None, help="Inline text to check.")
@click.option("--title", default=None, help="Document title.")
@click.option("--url", default=backend.APP_URL, show_default=True, help="Grammarly workspace URL.")
@click.option("--doc-url", default=None, help="Existing Grammarly document URL.")
@click.option("--screenshot", default=None, help="Output PNG path.")
@click.option("--headless", is_flag=True, help="Run Chromium headlessly.")
@click.option("--scan-timeout", default=60, show_default=True, type=int, help="Max scan wait in seconds.")
@click.option("--browser-channel", default=None, help="Optional Playwright channel.")
@handle_error
def check_ai(
    file_path: Optional[str],
    text_opt: Optional[str],
    title: Optional[str],
    url: str,
    doc_url: Optional[str],
    screenshot: Optional[str],
    headless: bool,
    scan_timeout: int,
    browser_channel: Optional[str],
) -> None:
    """Run focused AI Detection check on Grammarly Web."""
    _execute_check(
        "ai",
        file_path,
        text_opt,
        title,
        url,
        doc_url,
        screenshot,
        headless,
        scan_timeout,
        browser_channel,
    )


@check_group.command("plagiarism")
@click.option("--file", "file_path", default=None, help="Blog file (.html, .md, .txt, .pdf).")
@click.option("--text", "text_opt", default=None, help="Inline text to check.")
@click.option("--title", default=None, help="Document title.")
@click.option("--url", default=backend.APP_URL, show_default=True, help="Grammarly workspace URL.")
@click.option("--doc-url", default=None, help="Existing Grammarly document URL.")
@click.option("--screenshot", default=None, help="Output PNG path.")
@click.option("--headless", is_flag=True, help="Run Chromium headlessly.")
@click.option("--scan-timeout", default=60, show_default=True, type=int, help="Max scan wait in seconds.")
@click.option("--browser-channel", default=None, help="Optional Playwright channel.")
@handle_error
def check_plagiarism(
    file_path: Optional[str],
    text_opt: Optional[str],
    title: Optional[str],
    url: str,
    doc_url: Optional[str],
    screenshot: Optional[str],
    headless: bool,
    scan_timeout: int,
    browser_channel: Optional[str],
) -> None:
    """Run focused Plagiarism check on Grammarly Web."""
    _execute_check(
        "plagiarism",
        file_path,
        text_opt,
        title,
        url,
        doc_url,
        screenshot,
        headless,
        scan_timeout,
        browser_channel,
    )


@check_group.command("grammar")
@click.option("--file", "file_path", default=None, help="Blog file (.html, .md, .txt, .pdf).")
@click.option("--text", "text_opt", default=None, help="Inline text to check.")
@click.option("--title", default=None, help="Document title.")
@click.option("--url", default=backend.APP_URL, show_default=True, help="Grammarly workspace URL.")
@click.option("--doc-url", default=None, help="Existing Grammarly document URL.")
@click.option("--screenshot", default=None, help="Output PNG path.")
@click.option("--headless", is_flag=True, help="Run Chromium headlessly.")
@click.option("--scan-timeout", default=45, show_default=True, type=int, help="Max wait in seconds.")
@click.option("--browser-channel", default=None, help="Optional Playwright channel.")
@handle_error
def check_grammar(
    file_path: Optional[str],
    text_opt: Optional[str],
    title: Optional[str],
    url: str,
    doc_url: Optional[str],
    screenshot: Optional[str],
    headless: bool,
    scan_timeout: int,
    browser_channel: Optional[str],
) -> None:
    """Run grammar, spelling, and clarity check on Grammarly Web."""
    _execute_check(
        "grammar",
        file_path,
        text_opt,
        title,
        url,
        doc_url,
        screenshot,
        headless,
        scan_timeout,
        browser_channel,
    )


@check_group.command("humanize")
@click.option("--file", "file_path", default=None, help="Blog file (.html, .md, .txt, .pdf).")
@click.option("--text", "text_opt", default=None, help="Inline text to humanize.")
@click.option("--title", default=None, help="Document title.")
@click.option("--url", default=backend.APP_URL, show_default=True, help="Grammarly workspace URL.")
@click.option("--doc-url", default=None, help="Existing Grammarly document URL.")
@click.option("--output-text", "output_text", default=None, help="Save humanized plain text to path.")
@click.option("--screenshot", default=None, help="Output PNG path.")
@click.option("--max-chunk-words", default=750, show_default=True, type=int, help="Max words per chunk.")
@click.option("--headless", is_flag=True, help="Run Chromium headlessly.")
@click.option("--scan-timeout", default=60, show_default=True, type=int, help="Max scan wait in seconds.")
@click.option("--browser-channel", default=None, help="Optional Playwright channel.")
@handle_error
def check_humanize(
    file_path: Optional[str],
    text_opt: Optional[str],
    title: Optional[str],
    url: str,
    doc_url: Optional[str],
    output_text: Optional[str],
    screenshot: Optional[str],
    max_chunk_words: int,
    headless: bool,
    scan_timeout: int,
    browser_channel: Optional[str],
) -> None:
    """Run Grammarly Pro's The Humanizer (Reduce AI score) in balanced chunks."""
    text, resolved_title, _sess = _resolve_check_input(file_path, text_opt, title)
    if _dry_run:
        chunks = [text.strip()] if doc_url else backend._split_paragraphs_balanced(text, max_chunk_words=max_chunk_words)
        output(
            {
                "dry_run": True,
                "mode": "humanize",
                "title": resolved_title,
                "chunks_count": len(chunks),
                "chunk_word_counts": [len(c.split()) for c in chunks],
                "output_text_path": output_text,
            }
        )
        return

    res = backend.run_humanize(
        text=text,
        title=resolved_title,
        url=url,
        doc_url=doc_url,
        output_text_path=output_text,
        screenshot_path=screenshot,
        profile_dir=_profile_dir,
        headless=headless,
        scan_timeout_sec=scan_timeout,
        browser_channel=browser_channel,
        max_chunk_words=max_chunk_words,
    )
    if not output_text:
        output(res)
    else:
        summary = {k: v for k, v in res.items() if k != "humanized_text"}
        output(summary)


@check_group.command("record")
@click.option("--ai-pct", type=float, required=True, help="Observed Grammarly AI %.")
@click.option("--plagiarism-pct", type=float, required=True, help="Observed Grammarly Plagiarism %.")
@click.option("--overall-score", type=int, default=None, help="Observed Grammarly writing score.")
@click.option("--screenshot", default=None, help="Path to verification screenshot PNG.")
@click.option("--doc-url", default=None, help="Grammarly document URL.")
@handle_error
def check_record(
    ai_pct: float,
    plagiarism_pct: float,
    overall_score: Optional[int],
    screenshot: Optional[str],
    doc_url: Optional[str],
) -> None:
    """Record a verified Grammarly result into the project and evaluate the <10% gate."""
    sess = _require_project()
    assert sess.project is not None
    sess.snapshot("check record")
    entry = proj_mod.record_check_run(
        sess.project,
        {
            "mode": "recorded",
            "ai_pct": ai_pct,
            "plagiarism_pct": plagiarism_pct,
            "overall_score": overall_score,
            "screenshot": screenshot,
            "doc_url": doc_url,
        },
    )
    output(entry)


# ── Browser Diagnostics Group ─────────────────────────────────────────────────


@cli.group("browser")
def browser_group() -> None:
    """Inspect live Grammarly DOM selectors and capture browser screenshots."""


@browser_group.command("selectors")
@handle_error
def browser_selectors() -> None:
    """Show the active Grammarly CSS/role selector map and override file location."""
    output(backend.selector_report())


@browser_group.command("inspect")
@click.option("--url", default=backend.APP_URL, show_default=True, help="URL to inspect.")
@click.option("--screenshot", default=None, help="Optional PNG screenshot output path.")
@click.option("--headless", is_flag=True, help="Run Chromium headlessly.")
@click.option("--browser-channel", default=None, help="Optional Playwright channel.")
@handle_error
def browser_inspect(
    url: str,
    screenshot: Optional[str],
    headless: bool,
    browser_channel: Optional[str],
) -> None:
    """Inspect live page state, matched Grammarly selectors, and visible controls."""
    res = backend.inspect_url(
        url=url,
        profile_dir=_profile_dir,
        headless=headless,
        screenshot_path=screenshot,
        browser_channel=browser_channel,
    )
    output(res)


@browser_group.command("screenshot")
@click.argument("out_path", type=str)
@click.option("--url", default=backend.APP_URL, show_default=True, help="URL to capture.")
@click.option("--full-page", is_flag=True, help="Capture full scrollable page.")
@click.option("--headless", is_flag=True, help="Run Chromium headlessly.")
@click.option("--browser-channel", default=None, help="Optional Playwright channel.")
@handle_error
def browser_screenshot(
    out_path: str,
    url: str,
    full_page: bool,
    headless: bool,
    browser_channel: Optional[str],
) -> None:
    """Capture a PNG screenshot of a Grammarly or local URL."""
    res = backend.capture_screenshot(
        url=url,
        output=out_path,
        profile_dir=_profile_dir,
        headless=headless,
        full_page=full_page,
        browser_channel=browser_channel,
    )
    output(res)


# ── Export Group ──────────────────────────────────────────────────────────────


@cli.group("export")
def export_group() -> None:
    """Render QA verification reports in JSON, Markdown, HTML, or summary format."""


@export_group.command("presets")
@handle_error
def export_presets() -> None:
    """List available export presets."""
    output(export_mod.EXPORT_PRESETS)


@export_group.command("render")
@click.argument("out_path", type=str)
@click.option(
    "-p",
    "--preset",
    type=click.Choice(sorted(export_mod.EXPORT_PRESETS.keys())),
    default="markdown",
    show_default=True,
    help="Report export format.",
)
@click.option("--overwrite", is_flag=True, help="Overwrite existing output file.")
@handle_error
def export_render(out_path: str, preset: str, overwrite: bool) -> None:
    """Render the active project QA report to disk."""
    sess = _require_project()
    assert sess.project is not None
    if _dry_run:
        output({"dry_run": True, "would_render": out_path, "preset": preset})
        return
    res = export_mod.render(sess.project, out_path, preset=preset, overwrite=overwrite)
    output(res)


# ── Session Group ─────────────────────────────────────────────────────────────


@cli.group("session")
def session_group() -> None:
    """Inspect session state and run undo/redo/save operations."""


@session_group.command("status")
@handle_error
def session_status() -> None:
    """Show current session status, project path, and undo/redo depth."""
    output(get_session().status())


@session_group.command("history")
@handle_error
def session_history() -> None:
    """List recorded project mutations in this session."""
    output(get_session().history())


@session_group.command("undo")
@handle_error
def session_undo() -> None:
    """Undo the last project mutation."""
    output(get_session().undo())


@session_group.command("redo")
@handle_error
def session_redo() -> None:
    """Redo the last undone mutation."""
    output(get_session().redo())


@session_group.command("save")
@click.argument("path", type=str, required=False, default=None)
@handle_error
def session_save(path: Optional[str]) -> None:
    """Persist the active session project to disk."""
    if _dry_run:
        output({"dry_run": True, "would_save": path or get_session().project_path})
        return
    saved = get_session().save_session(path)
    output({"saved": saved})


# ── Interactive REPL ──────────────────────────────────────────────────────────


_REPL_COMMANDS = {
    "auth doctor": "Check Playwright, Chromium, and profile readiness",
    "auth login": "Open Grammarly Web in headed browser for sign-in",
    "auth status": "Verify Grammarly login status",
    "project create -o FILE": "Create a new QA project JSON",
    "project open FILE": "Open an existing QA project JSON",
    "project info": "Inspect active project and latest scores",
    "doc load FILE": "Load .html/.md/.txt/.pdf blog into project",
    "doc audit": "Audit SimplePlan word count, keywords, and em dashes",
    "check run": "Run Grammarly AI + Plagiarism check and capture screenshot",
    "browser inspect": "Inspect live Grammarly DOM selectors",
    "export render FILE -p PRESET": "Export QA report (json/markdown/html/summary)",
    "session undo / redo / save": "Manage project undo/redo and save",
    "help": "Show this help message",
    "quit / exit": "Exit REPL",
}


@cli.command("repl")
@handle_error
def repl() -> None:
    """Start interactive Grammarly CLI REPL session."""
    global _repl_mode
    _repl_mode = True
    skin = ReplSkin("grammarly", version=__version__)
    skin.print_banner()
    pt_session = skin.create_prompt_session()
    sess = get_session()

    try:
        while True:
            proj_name = sess.project.get("name", "") if sess.project else ""
            try:
                line = skin.get_input(
                    pt_session,
                    project_name=proj_name,
                    modified=sess.modified,
                ).strip()
            except (EOFError, KeyboardInterrupt):
                break
            if not line:
                continue
            if line.lower() in {"quit", "exit", "q"}:
                break
            if line.lower() in {"help", "?"}:
                skin.help(_REPL_COMMANDS)
                continue
            try:
                args = shlex.split(line)
            except ValueError as exc:
                skin.error(f"Parse error: {exc}")
                continue
            try:
                cli.main(args=args, prog_name="cli-anything-grammarly", standalone_mode=False)
            except SystemExit:
                pass
            except Exception as exc:
                skin.error(str(exc))
    finally:
        _repl_mode = False
        skin.print_goodbye()


def main() -> None:
    """Entry point for console_scripts."""
    cli()


if __name__ == "__main__":
    main()
