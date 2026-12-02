"""Verification report export presets and rendering for Grammarly QA checks."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

EXPORT_PRESETS: dict[str, dict[str, str]] = {
    "json": {
        "extension": ".json",
        "description": "Structured JSON report with full check history and gate verdict",
    },
    "markdown": {
        "extension": ".md",
        "description": "Markdown QA summary suitable for Google Sheet comments or PR notes",
    },
    "html": {
        "extension": ".html",
        "description": "Standalone HTML QA report with embedded score summary and screenshot link",
    },
    "summary": {
        "extension": ".txt",
        "description": "Compact one-screen plain-text verification summary",
    },
}


def render(
    project: dict[str, Any],
    output_path: str | Path,
    preset: str = "markdown",
    overwrite: bool = False,
) -> dict[str, Any]:
    """Render a Grammarly QA verification report to disk using the chosen preset."""
    if preset not in EXPORT_PRESETS:
        valid = ", ".join(sorted(EXPORT_PRESETS))
        raise ValueError(f"Unknown export preset '{preset}'. Valid presets: {valid}")

    target = Path(output_path).expanduser().resolve()
    if target.exists() and not overwrite:
        raise FileExistsError(f"Output file already exists: {target} (use --overwrite)")
    target.parent.mkdir(parents=True, exist_ok=True)

    if preset == "json":
        content = json.dumps(_build_report_payload(project), indent=2, ensure_ascii=False) + "\n"
    elif preset == "markdown":
        content = _render_markdown(project)
    elif preset == "html":
        content = _render_html(project)
    else:
        content = _render_summary(project)

    target.write_text(content, encoding="utf-8")
    return {
        "output": str(target),
        "preset": preset,
        "file_size": target.stat().st_size,
    }


def _build_report_payload(project: dict[str, Any]) -> dict[str, Any]:
    checks = project.get("checks", [])
    latest = checks[-1] if checks else None
    doc = project.get("document", {})
    return {
        "project": project.get("name"),
        "profile": project.get("profile"),
        "thresholds": project.get("thresholds"),
        "metadata": project.get("metadata"),
        "document": {
            "title": doc.get("title"),
            "source_path": doc.get("source_path"),
            "source_format": doc.get("source_format"),
            "word_count": doc.get("word_count", 0),
            "keywords": doc.get("keywords", []),
            "local_audit": doc.get("local_audit"),
        },
        "latest_check": latest,
        "total_checks": len(checks),
        "checks": checks,
    }


def _render_markdown(project: dict[str, Any]) -> str:
    payload = _build_report_payload(project)
    doc = payload["document"]
    latest = payload["latest_check"]
    lines = [
        f"# Grammarly QA Report: {doc.get('title') or payload['project']}",
        "",
        f"- **Profile:** `{payload['profile']}`",
        f"- **Word Count:** {doc.get('word_count', 0)}",
        f"- **Source:** `{doc.get('source_path') or 'inline'}`",
    ]
    if latest:
        gate = latest.get("gate", {})
        lines.extend(
            [
                f"- **Gate Status:** `{gate.get('status', 'UNKNOWN')}`",
                f"- **AI Detection:** {latest.get('ai_pct')}% (limit < {gate.get('max_ai_pct')}%)",
                f"- **Plagiarism:** {latest.get('plagiarism_pct')}% (limit < {gate.get('max_plagiarism_pct')}%)",
                f"- **Overall Grammarly Score:** {latest.get('overall_score')}",
                f"- **Screenshot:** `{latest.get('screenshot') or 'none'}`",
            ]
        )
        if gate.get("reasons"):
            lines.append(f"- **Gate Notes:** {'; '.join(gate['reasons'])}")
        flagged_ai = latest.get("flagged_ai_segments") or []
        if flagged_ai:
            lines.extend(["", "## Flagged AI Segments", ""])
            for seg in flagged_ai:
                lines.append(f"- {seg}")
    else:
        lines.append("- **Gate Status:** `NOT RUN`")
    return "\n".join(lines) + "\n"


def _render_html(project: dict[str, Any]) -> str:
    payload = _build_report_payload(project)
    doc = payload["document"]
    latest = payload["latest_check"] or {}
    gate = latest.get("gate", {})
    title = html.escape(str(doc.get("title") or payload["project"] or "Grammarly QA Report"))
    status = html.escape(str(gate.get("status", "NOT RUN")))
    ai_pct = html.escape(str(latest.get("ai_pct", "N/A")))
    plag_pct = html.escape(str(latest.get("plagiarism_pct", "N/A")))
    shot = html.escape(str(latest.get("screenshot") or ""))
    return (
        "<!DOCTYPE html>\n"
        "<html>\n<head><meta charset=\"utf-8\"><title>"
        f"{title}</title></head>\n<body>\n"
        f"<h1>{title}</h1>\n"
        f"<p><strong>Gate Status:</strong> {status}</p>\n"
        f"<p><strong>AI Detection:</strong> {ai_pct}% | <strong>Plagiarism:</strong> {plag_pct}%</p>\n"
        f"<p><strong>Word Count:</strong> {doc.get('word_count', 0)}</p>\n"
        + (f"<p><strong>Screenshot:</strong> {shot}</p>\n" if shot else "")
        + "</body>\n</html>\n"
    )


def _render_summary(project: dict[str, Any]) -> str:
    payload = _build_report_payload(project)
    doc = payload["document"]
    latest = payload["latest_check"]
    if not latest:
        return (
            f"Project: {payload['project']} | Words: {doc.get('word_count', 0)} | "
            "Status: NOT RUN\n"
        )
    gate = latest.get("gate", {})
    return (
        f"Project: {payload['project']} | Words: {doc.get('word_count', 0)} | "
        f"AI: {latest.get('ai_pct')}% | Plagiarism: {latest.get('plagiarism_pct')}% | "
        f"Status: {gate.get('status')} | Screenshot: {latest.get('screenshot') or 'none'}\n"
    )


export_report = render
