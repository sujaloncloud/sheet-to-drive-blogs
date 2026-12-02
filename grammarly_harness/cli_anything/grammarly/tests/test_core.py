"""Unit tests for cli-anything-grammarly core and parser modules."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cli_anything.grammarly.core import document as doc_mod
from cli_anything.grammarly.core import export as export_mod
from cli_anything.grammarly.core import project as proj_mod
from cli_anything.grammarly.core.session import Session, _locked_save_json
from cli_anything.grammarly.utils import grammarly_backend as backend


def test_create_project_defaults_and_overrides():
    proj = proj_mod.create_project(name="test-blog", profile="simpleplan", max_ai_pct=8.0)
    assert proj["name"] == "test-blog"
    assert proj["profile"] == "simpleplan"
    assert proj["thresholds"]["max_ai_pct"] == 8.0
    assert proj["thresholds"]["max_plagiarism_pct"] == 10.0
    assert proj["document"]["word_count"] == 0


def test_create_project_invalid_profile():
    with pytest.raises(ValueError, match="Unknown profile"):
        proj_mod.create_project(profile="nonexistent")


def test_save_and_open_project_roundtrip(tmp_path: Path):
    proj = proj_mod.create_project(name="roundtrip", keywords=["brand strategy"])
    target = tmp_path / "proj.json"
    saved = proj_mod.save_project(proj, str(target))
    loaded = proj_mod.open_project(saved)
    assert loaded["name"] == "roundtrip"
    assert loaded["document"]["keywords"] == ["brand strategy"]


def test_evaluate_gate_boundaries(tmp_path: Path):
    shot = tmp_path / "shot.png"
    shot.write_bytes(b"\x89PNG\r\n\x1a\nfake")
    thresholds = {"max_ai_pct": 10.0, "max_plagiarism_pct": 10.0, "require_screenshot": True}

    passed = proj_mod.evaluate_gate(9.9, 0.0, thresholds, str(shot))
    assert passed["status"] == "PASS"
    assert passed["passed"] is True

    boundary_fail = proj_mod.evaluate_gate(10.0, 2.0, thresholds, str(shot))
    assert boundary_fail["status"] == "FAIL"
    assert boundary_fail["ai_passed"] is False

    missing_shot = proj_mod.evaluate_gate(4.0, 1.0, thresholds, None)
    assert missing_shot["status"] == "FAIL"
    assert missing_shot["screenshot_present"] is False

    incomplete = proj_mod.evaluate_gate(None, 2.0, thresholds, str(shot))
    assert incomplete["status"] == "INCOMPLETE"


def test_record_check_run_updates_history_and_url(tmp_path: Path):
    shot = tmp_path / "s.png"
    shot.write_bytes(b"\x89PNG\r\n\x1a\nfake")
    proj = proj_mod.create_project(name="checks")
    entry = proj_mod.record_check_run(
        proj,
        {
            "mode": "full",
            "ai_pct": 5.0,
            "plagiarism_pct": 1.0,
            "overall_score": 94,
            "screenshot": str(shot),
            "doc_url": "https://app.grammarly.com/ddocs/123",
        },
    )
    assert entry["run_id"] == 1
    assert entry["gate"]["status"] == "PASS"
    assert proj["metadata"]["grammarly_doc_url"] == "https://app.grammarly.com/ddocs/123"


def test_session_undo_redo_and_redo_clear():
    sess = Session()
    proj = proj_mod.create_project(name="sess-test")
    sess.set_project(proj, modified=False)

    sess.snapshot("set title 1")
    sess.project["document"]["title"] = "V1"
    sess.snapshot("set title 2")
    sess.project["document"]["title"] = "V2"

    assert sess.undo()["undone"] == "set title 2"
    assert sess.project["document"]["title"] == "V1"
    assert sess.redo()["redone"] == "set title 2"
    assert sess.project["document"]["title"] == "V2"

    sess.undo()
    sess.snapshot("branch edit")
    sess.project["document"]["title"] = "V3"
    with pytest.raises(RuntimeError, match="Nothing to redo"):
        sess.redo()


def test_session_errors_without_project_or_stack():
    sess = Session()
    with pytest.raises(RuntimeError, match="No project"):
        sess.snapshot("nope")
    with pytest.raises(RuntimeError, match="No project"):
        sess.undo()


def test_locked_save_json_creates_and_overwrites(tmp_path: Path):
    path = tmp_path / "nested" / "state.json"
    _locked_save_json(str(path), {"step": 1})
    _locked_save_json(str(path), {"step": 2})
    assert json.loads(path.read_text(encoding="utf-8")) == {"step": 2}


def test_strip_html_preserves_structure_and_strips_red_spans():
    raw = (
        "<html><body><h1>Why Brand Strategy Matters</h1>"
        "<p>A clear <span style=\"color:red\">brand strategy</span> wins trust.</p>"
        "<p>&nbsp;</p>"
        "<h2>Key Takeaways</h2>"
        "<ul><li><b>Clarity first:</b> Build <span style=\"color:red\">brand trust</span>.</li></ul>"
        "</body></html>"
    )
    text, title = doc_mod.strip_html_to_text(raw)
    assert title == "Why Brand Strategy Matters"
    assert "<span" not in text
    assert "&nbsp;" not in text
    assert "A clear brand strategy wins trust." in text
    assert "- Clarity first: Build brand trust." in text


def test_strip_markdown_to_text():
    md = "# My Blog\n\nThis uses **bold** and [a link](https://example.com) and <span style='color:red'>keyword</span>."
    text, title = doc_mod.strip_markdown_to_text(md)
    assert title == "My Blog"
    assert "This uses bold and a link and keyword." in text


def test_count_keywords_respects_boundaries():
    text = "Brand strategy drives growth. Good marketing needs brand strategy and brand trust."
    res = doc_mod.count_keywords(text, ["brand strategy", "good marketing", "missing kw"])
    assert res["total_mentions"] == 3
    assert res["matched_keywords"] == 2
    assert res["missing_keywords"] == ["missing kw"]


def test_audit_document_flags_em_dash_and_not_just():
    text = (
        "Title Line\n\n"
        "Intro text explaining the pattern clearly—with an em dash.\n\n"
        "It is not just branding, it's strategy."
    )
    audit = doc_mod.audit_document(
        text,
        keywords=["strategy"],
        thresholds={"target_words_min": 50, "target_words_max": 100, "min_keyword_mentions": 5},
    )
    assert audit["em_dash_count"] == 1
    assert audit["not_just_its_count"] == 1
    assert audit["ready_for_grammarly"] is False
    assert len(audit["warnings"]) >= 3


def test_export_presets_render_and_overwrite_guard(tmp_path: Path):
    proj = proj_mod.create_project(name="export-blog")
    proj["document"]["word_count"] = 1520
    proj_mod.record_check_run(
        proj,
        {"mode": "full", "ai_pct": 4.0, "plagiarism_pct": 0.0, "overall_score": 96},
    )

    for preset, ext in [("json", ".json"), ("markdown", ".md"), ("html", ".html"), ("summary", ".txt")]:
        out = tmp_path / f"report{ext}"
        res = export_mod.render(proj, out, preset=preset)
        assert res["file_size"] > 0
        assert out.is_file()

    with pytest.raises(FileExistsError):
        export_mod.render(proj, tmp_path / "report.md", preset="markdown", overwrite=False)


def test_parse_check_metrics_various_formats():
    sample_1 = (
        "Overall score 94\n"
        "12 suggestions\n"
        "AI Detector: 7% of this text appears to be AI-generated\n"
        "Plagiarism: 2% matched"
    )
    m1 = backend.parse_check_metrics(sample_1)
    assert m1["ai_pct"] == 7.0
    assert m1["plagiarism_pct"] == 2.0
    assert m1["overall_score"] == 94
    assert m1["issues_count"] == 12

    sample_2 = "No AI text detected\nLooks original\nScore: 98"
    m2 = backend.parse_check_metrics(sample_2)
    assert m2["ai_pct"] == 0.0
    assert m2["plagiarism_pct"] == 0.0
    assert m2["overall_score"] == 98

    coda_sidebar = (
        "AI Detector\n"
        "13 parts of your text contain patterns that resemble AI text\n"
        "Possible AI text detected\n27%\n"
        "Strongest AI patterns\n10\nModerate AI patterns\n3\n\n---\n\n"
        "Plagiarism Checker\n"
        "2 parts of your text match 2 external sources\n"
        "Copied text detected\n1%"
    )
    coda_body = "66\nOverall score\nWords 1579"
    m3 = backend.parse_check_metrics(coda_sidebar, full_text=coda_body)
    assert m3["ai_pct"] == 27.0
    assert m3["plagiarism_pct"] == 1.0
    assert m3["overall_score"] == 66

    m4 = backend.parse_check_metrics(
        "All clear! Nothing in your text appears to be AI generated\n"
        "No AI-generated text detected\n0%\n\n"
        "Copied text detected\n1%"
    )
    assert m4["ai_pct"] == 0.0
    assert m4["plagiarism_pct"] == 1.0


def test_dry_run_and_custom_selectors_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    sel_file = tmp_path / "selectors.json"
    sel_file.write_text(json.dumps({"editor": ["#custom-editor"]}), encoding="utf-8")
    monkeypatch.setenv("GRAMMARLY_SELECTORS_FILE", str(sel_file))

    selectors = backend.load_selectors()
    assert selectors["editor"][0] == "#custom-editor"

    dry = backend.build_dry_run("Hello brand strategy world.", title="Dry Title", mode="full")
    assert dry["dry_run"] is True
    assert dry["word_count"] == 4
    assert dry["safety"]["browser_launched"] is False


def test_list_profiles_includes_simpleplan():
    profiles = proj_mod.list_profiles()
    assert "simpleplan" in profiles
    assert profiles["simpleplan"]["max_ai_pct"] == 10.0
    assert profiles["simpleplan"]["min_keyword_mentions"] == 15
