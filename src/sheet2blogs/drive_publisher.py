"""Upload verified HTML blogs to a shared Google Drive folder as styled native Google Docs."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass
class PublishedDoc:
    title: str
    doc_id: str
    url: str
    html_path: Path


STYLE_SPEC = (
    ("HEADING_1", "23", "700"),
    ("HEADING_2", "17", "700"),
    ("HEADING_3", "13", "700"),
    ("NORMAL_TEXT", "11", "400"),
)


def _run_with_backoff(cmd: list[str], sleep_after: float = 2.0) -> str:
    """Run gdrive/gdocs CLI with automatic 65s backoff on Drive API rate limits."""
    for attempt in range(4):
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode == 0:
            time.sleep(sleep_after)
            return res.stdout.strip()
        combined = (res.stderr or "") + (res.stdout or "")
        if ("RATE_LIMIT_EXCEEDED" in combined or "rateLimitExceeded" in combined or "429" in combined) and attempt < 3:
            time.sleep(65.0)
            continue
        raise RuntimeError(f"Command failed ({' '.join(cmd)}): {combined.strip()}")
    raise RuntimeError("Exceeded retry budget on Drive/Docs command")


def _extract_id(output: str) -> str:
    try:
        data = json.loads(output)
        if isinstance(data, dict) and data.get("id"):
            return str(data["id"])
    except json.JSONDecodeError:
        pass
    m = re.search(r"ID:\s*([A-Za-z0-9_-]+)", output)
    if m:
        return m.group(1)
    raise RuntimeError(f"Could not extract Drive file ID from: {output!r}")


def ensure_cli_tools() -> None:
    """Verify gdrive and gdocs CLIs are available."""
    missing = [name for name in ("gdrive", "gdocs") if not shutil.which(name)]
    if missing:
        raise RuntimeError(
            f"Missing required CLI(s): {', '.join(missing)}. Install/connect the Google Drive and Google Docs plugins."
        )


def create_drive_folder(folder_name: str, parent_id: str | None = None) -> tuple[str, str]:
    """Create a Drive folder and return `(folder_id, web_url)`."""
    ensure_cli_tools()
    cmd = ["gdrive", "mutate", "mkdir", folder_name, "--json"]
    if parent_id:
        cmd.extend(["--parent", parent_id])
    out = _run_with_backoff(cmd)
    folder_id = _extract_id(out)
    url = _run_with_backoff(["gdrive", "readonly", "url", folder_id], sleep_after=1.0)
    return folder_id, url.strip()


def upload_html_as_styled_doc(html_path: Path, title: str, folder_id: str) -> PublishedDoc:
    """Upload HTML as a native Google Doc, rename to `title`, and apply SP heading/body font sizes."""
    ensure_cli_tools()
    up_out = _run_with_backoff(
        [
            "gdrive",
            "mutate",
            "upload",
            str(html_path),
            "--mime-type",
            "application/vnd.google-apps.document",
            "--parent",
            folder_id,
            "--json",
        ]
    )
    doc_id = _extract_id(up_out)
    _run_with_backoff(["gdrive", "mutate", "rename", doc_id, title])
    for style_type, size, weight in STYLE_SPEC:
        _run_with_backoff(
            [
                "gdocs",
                "mutate",
                "format-named-styles",
                doc_id,
                "--style-type",
                style_type,
                "--font-size",
                size,
                "--font-family",
                "Arial",
                "--weight",
                weight,
            ]
        )
    return PublishedDoc(
        title=title,
        doc_id=doc_id,
        url=f"https://docs.google.com/document/d/{doc_id}/edit",
        html_path=html_path,
    )


def share_folder_anyone(folder_id: str, role: str = "writer") -> None:
    """Grant anyone-with-link access (`writer` or `reader`) to the Drive folder and its Docs."""
    ensure_cli_tools()
    _run_with_backoff(
        ["gdrive", "mutate", "share", folder_id, "--type", "anyone", "--role", role, "--notify=false", "--json"]
    )
