"""End-to-end and subprocess tests for cli-anything-grammarly."""

from __future__ import annotations

import http.server
import json
import os
import shutil
import socketserver
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from cli_anything.grammarly.core import document as doc_mod
from cli_anything.grammarly.core import export as export_mod
from cli_anything.grammarly.core import project as proj_mod
from cli_anything.grammarly.utils import grammarly_backend as backend


def _resolve_cli(name: str) -> list[str]:
    """Resolve installed CLI command; falls back to python -m for dev.

    Set env CLI_ANYTHING_FORCE_INSTALLED=1 to require the installed command.
    """
    force = os.environ.get("CLI_ANYTHING_FORCE_INSTALLED", "").strip() == "1"
    path = shutil.which(name)
    if path:
        print(f"[_resolve_cli] Using installed command: {path}")
        return [path]
    if force:
        raise RuntimeError(f"{name} not found in PATH. Install with: pip install -e .")
    module = name.replace("cli-anything-", "cli_anything.") + "." + name.split("-")[-1] + "_cli"
    print(f"[_resolve_cli] Falling back to: {sys.executable} -m {module}")
    return [sys.executable, "-m", module]


def _write_minimal_pdf(path: Path, line: str) -> None:
    """Create a real, valid single-page PDF file containing readable text."""
    escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT\n/F1 12 Tf\n72 720 Td\n({escaped}) Tj\nET\n".encode("latin-1")
    objs = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>\nendobj\n"
        ),
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        (
            f"5 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode("latin-1")
            + stream
            + b"endstream\nendobj\n"
        ),
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.extend(
        f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "latin-1"
        )
    )
    path.write_bytes(bytes(out))


def _make_sample_blog_html(path: Path) -> None:
    paragraphs = [
        "<h1>Why Marketing Fails Without a Clear Brand Strategy</h1>",
        "<p>Marketing fails without a clear <span style=\"color:red\">brand strategy</span> because "
        "<span style=\"color:red\">brand consistency</span> and <span style=\"color:red\">brand trust</span> "
        "determine whether attention turns into durable revenue.</p>",
        "<p>&nbsp;</p>",
        "<h2>The Illusion of Good Marketing</h2>",
        "<ul><li><b>Short-term spikes:</b> Teams run <span style=\"color:red\">good marketing</span> campaigns without positioning.</li></ul>",
    ]
    body_sentence = (
        "Strong <span style=\"color:red\">brand strategy</span> aligns "
        "<span style=\"color:red\">brand consistency</span> across every touchpoint so customers "
        "build <span style=\"color:red\">brand trust</span> over time. "
    )
    paragraphs.append("<p>" + (body_sentence * 60) + "</p>")
    html_doc = f"<html><body>{''.join(paragraphs)}</body></html>"
    path.write_text(html_doc, encoding="utf-8")


_FIXTURE_HTML = """<!DOCTYPE html>
<html>
<head><meta charset="utf-8"><title>Grammarly Editor</title></head>
<body style="font-family: sans-serif; display: flex; gap: 24px; padding: 20px;">
  <main style="flex: 2;">
    <div id="workspace">
      <button data-name="new-doc-btn" onclick="openEditor()">New</button>
    </div>
    <div id="editor-wrap" style="display: none;">
      <input data-name="doc-title-input" placeholder="Untitled document" style="width: 100%; margin-bottom: 12px;" />
      <div data-name="editor-contenteditable" contenteditable="true"
           style="min-height: 240px; border: 1px solid #ccc; padding: 12px;"></div>
    </div>
  </main>
  <aside data-name="sidebar" style="flex: 1; border-left: 1px solid #ddd; padding-left: 16px;">
    <div id="score-box">Overall score 93 | 4 suggestions</div>
    <button data-name="plagiarism-btn" onclick="runScan()">Check for AI text and plagiarism</button>
    <div id="scan-results" style="margin-top: 16px;"></div>
    <mark data-category="ai" style="display: none;" id="ai-flag">Repeated generic transition sentence.</mark>
  </aside>
  <script>
    function openEditor() {
      document.getElementById('workspace').style.display = 'none';
      document.getElementById('editor-wrap').style.display = 'block';
      history.replaceState({}, '', '/ddocs/fixture-101');
    }
    function runScan() {
      const box = document.getElementById('scan-results');
      box.innerText = 'Checking for AI text and plagiarism...';
      setTimeout(() => {
        box.innerText = '6% of this text appears to be AI-generated\\n2% plagiarism';
        document.getElementById('ai-flag').style.display = 'block';
      }, 250);
    }
  </script>
</body>
</html>
"""


def test_real_file_html_and_pdf_loading(tmp_path: Path):
    html_file = tmp_path / "blog.html"
    _make_sample_blog_html(html_file)
    loaded_html = doc_mod.load_document(html_file)
    assert loaded_html["source_format"] == "html"
    assert loaded_html["word_count"] > 1000
    audit = doc_mod.audit_document(
        loaded_html["plain_text"],
        keywords=["brand strategy", "brand consistency", "brand trust", "good marketing"],
    )
    assert audit["keywords"]["total_mentions"] >= 15
    assert audit["em_dash_count"] == 0

    pdf_file = tmp_path / "humanized.pdf"
    _write_minimal_pdf(pdf_file, "Humanized brand strategy paragraph without em dashes.")
    assert pdf_file.read_bytes()[:5] == b"%PDF-"
    loaded_pdf = doc_mod.load_document(pdf_file)
    assert loaded_pdf["source_format"] == "pdf"
    assert "Humanized brand strategy paragraph" in loaded_pdf["plain_text"]


class TestPlaywrightBackendE2E:
    """Real Playwright Chromium E2E test against a local Grammarly-like web fixture."""

    def test_playwright_check_and_screenshot(self, tmp_path: Path):
        fixture_dir = tmp_path / "site"
        fixture_dir.mkdir()
        (fixture_dir / "index.html").write_text(_FIXTURE_HTML, encoding="utf-8")

        class QuietHandler(http.server.SimpleHTTPRequestHandler):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, directory=str(fixture_dir), **kwargs)

            def log_message(self, format, *args):
                pass

        with socketserver.TCPServer(("127.0.0.1", 0), QuietHandler) as httpd:
            port = httpd.server_address[1]
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                shot = tmp_path / "grammarly_fixture_scores.png"
                profile = tmp_path / "pw_profile"
                result = backend.run_check(
                    text="Clear brand strategy builds durable customer trust.",
                    title="Fixture Blog",
                    mode="full",
                    url=f"http://127.0.0.1:{port}/index.html",
                    screenshot_path=str(shot),
                    profile_dir=profile,
                    headless=True,
                    scan_timeout_sec=15,
                )
            finally:
                httpd.shutdown()

        assert result["ai_pct"] == 6.0
        assert result["plagiarism_pct"] == 2.0
        assert result["overall_score"] == 93
        assert result["issues_count"] == 4
        assert "Repeated generic transition sentence." in result["flagged_ai_segments"]
        assert result["doc_url"].endswith("/ddocs/fixture-101")
        assert shot.is_file()
        raw_shot = shot.read_bytes()
        assert raw_shot[:8] == b"\x89PNG\r\n\x1a\n"
        assert len(raw_shot) > 5000
        print(f"\n  Screenshot PNG: {shot} ({len(raw_shot):,} bytes)")


class TestCLISubprocess:
    """Subprocess tests invoking the installed cli-anything-grammarly command."""

    CLI_BASE = _resolve_cli("cli-anything-grammarly")

    def _run(self, args: list[str], check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            self.CLI_BASE + args,
            capture_output=True,
            text=True,
            check=check,
        )

    def test_help(self):
        result = self._run(["--help"])
        assert result.returncode == 0
        assert "Grammarly CLI" in result.stdout

    def test_auth_doctor_json(self):
        result = self._run(["--json", "auth", "doctor"])
        assert result.returncode == 0
        data = json.loads(result.stdout)
        assert data["playwright_available"] is True
        assert data["chromium_installed"] is True

    def test_full_qa_pipeline_subprocess(self, tmp_path: Path):
        proj_path = tmp_path / "qa.json"
        blog_path = tmp_path / "blog.html"
        shot_path = tmp_path / "scores.png"
        report_path = tmp_path / "report.md"

        _make_sample_blog_html(blog_path)
        shot_path.write_bytes(b"\x89PNG\r\n\x1a\nplaceholder")

        res_create = self._run(
            [
                "--json",
                "project",
                "create",
                "-o",
                str(proj_path),
                "--profile",
                "simpleplan",
                "--keywords",
                "brand strategy,brand consistency,brand trust,good marketing",
            ]
        )
        assert json.loads(res_create.stdout)["info"]["profile"] == "simpleplan"

        res_load = self._run(["--project", str(proj_path), "--json", "doc", "load", str(blog_path)])
        load_data = json.loads(res_load.stdout)
        assert load_data["local_audit"]["keywords"]["total_mentions"] >= 15

        # --dry-run must NOT persist changes to disk
        res_dry = self._run(
            [
                "--project",
                str(proj_path),
                "--dry-run",
                "--json",
                "check",
                "run",
                "--screenshot",
                str(shot_path),
            ]
        )
        dry_data = json.loads(res_dry.stdout)
        assert dry_data["dry_run"] is True
        assert dry_data["safety"]["browser_launched"] is False
        assert len(json.loads(proj_path.read_text(encoding="utf-8"))["checks"]) == 0

        # Record verified scores & auto-save via one-shot mutation
        res_rec = self._run(
            [
                "--project",
                str(proj_path),
                "--json",
                "check",
                "record",
                "--ai-pct",
                "4.5",
                "--plagiarism-pct",
                "1.0",
                "--overall-score",
                "95",
                "--screenshot",
                str(shot_path),
            ]
        )
        rec_data = json.loads(res_rec.stdout)
        assert rec_data["gate"]["status"] == "PASS"

        # Verify auto-save persisted the recorded check
        persisted = json.loads(proj_path.read_text(encoding="utf-8"))
        assert len(persisted["checks"]) == 1

        res_export = self._run(
            [
                "--project",
                str(proj_path),
                "--json",
                "export",
                "render",
                str(report_path),
                "-p",
                "markdown",
                "--overwrite",
            ]
        )
        export_data = json.loads(res_export.stdout)
        assert export_data["file_size"] > 0
        report_text = report_path.read_text(encoding="utf-8")
        assert "`PASS`" in report_text
        assert "4.5%" in report_text
        print(f"\n  QA Report: {report_path} ({export_data['file_size']:,} bytes)")

    def test_repl_help_and_quit(self):
        result = subprocess.run(
            self.CLI_BASE,
            input="help\nquit\n",
            capture_output=True,
            text=True,
            check=True,
        )
        assert "cli-anything" in result.stdout
        assert "Grammarly" in result.stdout
        assert "Goodbye!" in result.stdout


@pytest.mark.skipif(
    os.environ.get("GRAMMARLY_LIVE_E2E") != "1",
    reason="requires an authenticated Grammarly session via `cli-anything-grammarly auth login`",
)
def test_live_grammarly_auth_status():
    cli_base = _resolve_cli("cli-anything-grammarly")
    result = subprocess.run(cli_base + ["--json", "auth", "status"], capture_output=True, text=True, check=True)
    data = json.loads(result.stdout)
    assert "url" in data
    assert data["authenticated"] is True
