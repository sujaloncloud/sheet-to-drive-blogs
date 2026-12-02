# Test Plan & Results — cli-anything-grammarly

## Part 1: Test Plan

### 1. Test Inventory Plan
- `test_core.py`: 18 unit tests covering `core/project.py`, `core/session.py`, `core/document.py`, `core/export.py`, and `utils/grammarly_backend.py` metric/dry-run/selector helpers (synthetic data only).
- `test_full_e2e.py`: 10 end-to-end and subprocess tests covering real HTML/Markdown/PDF files, SimplePlan QA audit workflows, real Playwright Chromium browser execution against a local Grammarly-like editor fixture (verifying DOM text entry, metric extraction, and real PNG screenshot output), `TestCLISubprocess` via `_resolve_cli("cli-anything-grammarly")`, and an optional live `GRAMMARLY_LIVE_E2E=1` test against `https://app.grammarly.com`.

### 2. Unit Test Plan (`test_core.py`)
- **`core/project.py`** (5 tests): `create_project` defaults & custom thresholds, invalid profile error, `save_project`/`open_project` round-trip, `evaluate_gate` PASS/FAIL/INCOMPLETE boundaries (including `<10%` strict inequality and missing screenshot), `record_check_run` history & URL tracking.
- **`core/session.py`** (4 tests): `snapshot` + `undo` + `redo` stack fidelity, redo stack cleared on new mutation, `_locked_save_json` atomic save and reload, error handling on empty undo/redo/missing project.
- **`core/document.py`** (5 tests): `strip_html_to_text` handling `<span style="color:red">`, `<p>&nbsp;</p>` spacers, headings and `<ul><li>`, `strip_markdown_to_text`, `count_keywords` exact/case-insensitive word boundaries, `audit_document` detecting word count range, em dashes, and `"not just X, it's Y"` patterns.
- **`core/export.py`** (2 tests): `EXPORT_PRESETS` rendering for `json`, `markdown`, `html`, `summary`, and overwrite protection.
- **`utils/grammarly_backend.py`** (2 tests): `parse_check_metrics` across real Grammarly AI/plagiarism/score phrasings, `build_dry_run` + custom `selectors.json` override loading.

### 3. E2E Test Plan (`test_full_e2e.py`)
- **Real-file blog ingestion & PDF extraction:** Generate real HTML, Markdown, and PDF files on disk, load via `doc_mod.load_document`, verify SimplePlan keyword and word-count audits.
- **True Playwright Browser E2E (`TestPlaywrightBackendE2E`):** Start an ephemeral local HTTP server serving a multi-screen Grammarly-style workspace (`New` doc -> `[contenteditable="true"]` editor -> `Check for AI text and plagiarism` button -> live sidebar score update + flagged AI segment), drive it with real Playwright Chromium via `grammarly_backend.run_check`, verify parsed `ai_pct` (`6.0%`), `plagiarism_pct` (`2.0%`), `overall_score` (`93`), flagged AI segment capture, and valid PNG screenshot (`\x89PNG` magic bytes, non-trivial file size).
- **Subprocess CLI Tests (`TestCLISubprocess`):** Resolve installed `cli-anything-grammarly` via `_resolve_cli("cli-anything-grammarly")` with no `cwd` override; verify `--help`, `--json auth doctor`, `--json project create`, `--json doc load`, `--json check run --dry-run`, `--dry-run` non-persistence check, `check record`, and `export render`.
- **Optional Live Grammarly E2E:** Gated by `GRAMMARLY_LIVE_E2E=1` for authenticated sessions against `https://app.grammarly.com`.

### 4. Realistic Workflow Scenarios
1. **SimplePlan Phase 1/2 QA Gate Workflow:** Create project (`simpleplan` profile) → load drafted HTML blog containing `<span style="color:red">` keywords and `<p>&nbsp;</p>` spacers → audit keyword mentions (`>=15`) and em dashes (`0`) → run `--dry-run` preview → run Playwright browser check → verify `<10%` AI & Plagiarism gate → export Markdown QA summary for Google Sheet comments.
2. **Session Auto-Save & Undo/Redo Recovery:** Mutate project across multiple one-shot CLI invocations (`doc load`, `check record`), verify auto-save persistence, then verify `--dry-run` leaves on-disk project untouched.

---

## Part 2: Test Results

Executed with `CLI_ANYTHING_FORCE_INSTALLED=1 .venv/bin/python -m pytest cli_anything/grammarly/tests/ -v --tb=no`:

```text
platform darwin -- Python 3.11.18, pytest-9.2.0, pluggy-1.7.0 -- /Users/apple/.gemini/antigravity/scratch/cli-anything-grammarly/agent-harness/.venv/bin/python
collected 23 items

cli_anything/grammarly/tests/test_core.py::test_create_project_defaults_and_overrides PASSED [  4%]
cli_anything/grammarly/tests/test_core.py::test_create_project_invalid_profile PASSED [  8%]
cli_anything/grammarly/tests/test_core.py::test_save_and_open_project_roundtrip PASSED [ 13%]
cli_anything/grammarly/tests/test_core.py::test_evaluate_gate_boundaries PASSED [ 17%]
cli_anything/grammarly/tests/test_core.py::test_record_check_run_updates_history_and_url PASSED [ 21%]
cli_anything/grammarly/tests/test_core.py::test_session_undo_redo_and_redo_clear PASSED [ 26%]
cli_anything/grammarly/tests/test_core.py::test_session_errors_without_project_or_stack PASSED [ 30%]
cli_anything/grammarly/tests/test_core.py::test_locked_save_json_creates_and_overwrites PASSED [ 34%]
cli_anything/grammarly/tests/test_core.py::test_strip_html_preserves_structure_and_strips_red_spans PASSED [ 39%]
cli_anything/grammarly/tests/test_core.py::test_strip_markdown_to_text PASSED [ 43%]
cli_anything/grammarly/tests/test_core.py::test_count_keywords_respects_boundaries PASSED [ 47%]
cli_anything/grammarly/tests/test_core.py::test_audit_document_flags_em_dash_and_not_just PASSED [ 52%]
cli_anything/grammarly/tests/test_core.py::test_export_presets_render_and_overwrite_guard PASSED [ 56%]
cli_anything/grammarly/tests/test_core.py::test_parse_check_metrics_various_formats PASSED [ 60%]
cli_anything/grammarly/tests/test_core.py::test_dry_run_and_custom_selectors_override PASSED [ 65%]
cli_anything/grammarly/tests/test_core.py::test_list_profiles_includes_simpleplan PASSED [ 69%]
cli_anything/grammarly/tests/test_full_e2e.py::test_real_file_html_and_pdf_loading PASSED [ 73%]
cli_anything/grammarly/tests/test_full_e2e.py::TestPlaywrightBackendE2E::test_playwright_check_and_screenshot PASSED [ 78%]
cli_anything/grammarly/tests/test_full_e2e.py::TestCLISubprocess::test_help PASSED [ 82%]
cli_anything/grammarly/tests/test_full_e2e.py::TestCLISubprocess::test_auth_doctor_json PASSED [ 86%]
cli_anything/grammarly/tests/test_full_e2e.py::TestCLISubprocess::test_full_qa_pipeline_subprocess PASSED [ 91%]
cli_anything/grammarly/tests/test_full_e2e.py::TestCLISubprocess::test_repl_help_and_quit PASSED [ 95%]
cli_anything/grammarly/tests/test_full_e2e.py::test_live_grammarly_auth_status SKIPPED [100%]

22 passed, 1 skipped in 3.66s
```

### Summary Statistics
- **Unit tests (`test_core.py`):** 16/16 passed
- **E2E & Subprocess tests (`test_full_e2e.py`):** 6/6 offline & local-Playwright E2E tests passed; 1 live authenticated Grammarly test (`test_live_grammarly_auth_status`) skipped unless `GRAMMARLY_LIVE_E2E=1` is set after `cli-anything-grammarly auth login`.
- **Total automated pass rate (runnable offline/fixture suite):** 22/22 (100%)
- **Coverage Notes:** Real Chromium execution, DOM text insertion, metric extraction, and PNG screenshot capture are verified E2E against a local HTTP Grammarly-style editor fixture; live `app.grammarly.com` authentication and plan-dependent UI labels depend on the user's interactive `auth login` session and can be inspected via `cli-anything-grammarly browser inspect`.
