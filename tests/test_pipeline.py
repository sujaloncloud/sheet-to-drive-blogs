"""Unit tests for sheet2blogs (Sheet parsing, batch/page filtering, HTML formatting, minimal CLI)."""

from __future__ import annotations

import json
import re
from pathlib import Path

from click.testing import CliRunner

from sheet2blogs import cli, pipeline
from sheet2blogs.drive_publisher import PublishedDoc
from sheet2blogs.formatter import BlogDraft, apply_humanized_blocks, draft_to_plain_blocks, render_html
from sheet2blogs.sheet_reader import extract_gid, extract_sheet_id, filter_batch_rows, parse_csv_rows


def test_extract_sheet_id_and_gid() -> None:
    url = "https://docs.google.com/spreadsheets/d/1PQkYpdeZdVIddxyCB733Ht-6zKn2KCn7IopqugBhyYc/edit#gid=123456"
    assert extract_sheet_id(url) == "1PQkYpdeZdVIddxyCB733Ht-6zKn2KCn7IopqugBhyYc"
    assert extract_gid(url) == "123456"
    assert extract_sheet_id("1PQkYpdeZdVIddxyCB733Ht-6zKn2KCn7IopqugBhyYc") == "1PQkYpdeZdVIddxyCB733Ht-6zKn2KCn7IopqugBhyYc"
    assert extract_gid("1PQkYpdeZdVIddxyCB733Ht-6zKn2KCn7IopqugBhyYc") is None


def test_filter_batch_rows_and_page_specs() -> None:
    csv_text = (
        "Batch,Topic,Subtopics,Keywords\n"
        'Batch 1,"Topic A","Sub 1","kw1"\n'
        'Batch 2,"Topic B1","Sub B1, Sub B2","iron deficiency, magnesium bisglycinate"\n'
        ',"Topic B2","Sub B3","chelated minerals; zinc citrate"\n'
    )
    rows = parse_csv_rows(csv_text)
    batch2 = filter_batch_rows(rows, "2")
    assert [t.title for t in batch2] == ["Topic B1", "Topic B2"]
    assert batch2[0].keywords == ["iron deficiency", "magnesium bisglycinate"]
    assert [t.title for t in filter_batch_rows(rows, "rows 2-3")] == ["Topic A", "Topic B1"]
    assert len(filter_batch_rows(rows, "all")) == 3


def test_render_html_rules_no_em_dash_and_no_span_in_headings_or_bold() -> None:
    draft = BlogDraft(
        title="Iron Deficiency in Women",
        intro_paragraphs=["Iron deficiency causes fatigue — and many women miss it."],
        key_takeaways=["Check ferritin alongside hemoglobin for iron deficiency."],
        sections=[
            {
                "heading": "Iron Deficiency Causes",
                "paragraphs": ["Low ferritin impacts energy — even before anemia."],
                "bullets": [],
                "subsections": [],
            }
        ],
        conclusion_heading="Conclusion: Support Iron Deficiency Recovery",
        conclusion_paragraphs=["Track iron deficiency with annual lab work."],
        faqs=[("What causes iron deficiency?", "Heavy cycles often drive iron deficiency in women.")],
    )
    html = render_html(draft, ["iron deficiency"])
    assert "—" not in html
    assert "<p>&nbsp;</p>" in html
    assert '<span style="color:red">' in html
    for match in re.findall(r"<(?:h[1-6]|b)[^>]*>.*?</(?:h[1-6]|b)>", html, flags=re.S | re.I):
        assert "color:red" not in match


def test_apply_humanized_blocks_roundtrip() -> None:
    draft = BlogDraft(
        title="Sample Title",
        intro_paragraphs=["Intro one."],
        key_takeaways=["Takeaway one."],
        sections=[{"heading": "Sec One", "paragraphs": ["Body one."], "bullets": ["Bullet one."], "subsections": []}],
        conclusion_heading="Conclusion",
        conclusion_paragraphs=["Conc one."],
        faqs=[("Q1?", "Ans one.")],
    )
    blocks = draft_to_plain_blocks(draft)
    assert len(blocks) == 6
    updated = apply_humanized_blocks(draft, [f"{b} Humanized." for b in blocks])
    assert updated.intro_paragraphs == ["Intro one. Humanized."]
    assert updated.key_takeaways == ["Takeaway one. Humanized."]
    assert updated.faqs == [("Q1?", "Ans one. Humanized.")]


def test_minimal_two_arg_cli_invocation(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        cli,
        "run_pipeline",
        lambda **kwargs: {
            "sheet_id": "abc",
            "sheet_title": "Orbe",
            "batch": kwargs["batch"],
            "drive_folder_id": "folder123",
            "drive_folder_url": "https://drive.google.com/drive/folders/folder123",
            "share_role": "writer",
            "blogs": [
                {
                    "index": 1,
                    "title": "Sample Topic",
                    "ai_pct": 4.0,
                    "plagiarism_pct": 1.0,
                    "doc_url": "https://docs.google.com/document/d/doc123/edit",
                }
            ],
        },
    )
    runner = CliRunner()
    res = runner.invoke(
        cli.main,
        ["https://docs.google.com/spreadsheets/d/1PQkYpdeZdVIddxyCB733Ht-6zKn2KCn7IopqugBhyYc/edit", "Batch 2"],
    )
    assert res.exit_code == 0, res.output
    assert "https://drive.google.com/drive/folders/folder123" in res.output
    assert "Sample Topic" in res.output


def test_pipeline_end_to_end_mocked(tmp_path: Path, monkeypatch) -> None:
    csv_text = (
        "Batch,Topic,Subtopics,Keywords\n"
        'Batch 2,"Sample Topic","Sub A","sample keyword"\n'
    )
    monkeypatch.setattr(
        "sheet2blogs.sheet_reader.fetch_sheet_title_and_csv",
        lambda sid, cache_dir, gid=None: ("Orbe Sheet", csv_text),
    )
    monkeypatch.setattr(
        pipeline,
        "draft_blog",
        lambda topic, brand=None, provider="auto", model=None: BlogDraft(
            title=topic.title,
            intro_paragraphs=["Intro with sample keyword."],
            key_takeaways=["Takeaway sample keyword."],
            sections=[{"heading": "Body", "paragraphs": ["Paragraph."], "bullets": [], "subsections": []}],
            conclusion_heading="Conclusion",
            conclusion_paragraphs=["Done."],
            faqs=[("FAQ?", "Answer with sample keyword.")],
        ),
    )
    monkeypatch.setattr(
        pipeline,
        "process_draft_with_grammarly",
        lambda draft, keywords, out_dir, slug, max_ai_pct=10.0, max_plag_pct=10.0, skip_humanize=False: (
            out_dir / f"{slug}.html",
            {"ai_pct": 4.0, "plagiarism_pct": 1.0, "overall_score": 68, "gate": {"status": "PASS"}},
        ),
    )
    monkeypatch.setattr(
        pipeline,
        "create_drive_folder",
        lambda name, parent_id=None: ("folder123", "https://drive.google.com/drive/folders/folder123"),
    )
    monkeypatch.setattr(
        pipeline,
        "upload_html_as_styled_doc",
        lambda html_path, title, folder_id: PublishedDoc(
            title=title,
            doc_id="doc123",
            url="https://docs.google.com/document/d/doc123/edit",
            html_path=html_path,
        ),
    )
    shared = {}
    monkeypatch.setattr(
        pipeline,
        "share_folder_anyone",
        lambda folder_id, role="writer": shared.update({"folder_id": folder_id, "role": role}),
    )

    manifest = pipeline.run_pipeline(
        sheet_url_or_id="https://docs.google.com/spreadsheets/d/1PQkYpdeZdVIddxyCB733Ht-6zKn2KCn7IopqugBhyYc/edit",
        batch="Batch 2",
        out_dir=tmp_path / "out",
        share_role="writer",
    )
    assert manifest["drive_folder_url"] == "https://drive.google.com/drive/folders/folder123"
    assert shared == {"folder_id": "folder123", "role": "writer"}
    assert len(manifest["blogs"]) == 1
    assert manifest["blogs"][0]["ai_pct"] == 4.0
    assert (tmp_path / "out" / "manifest.json").exists()
    saved = json.loads((tmp_path / "out" / "manifest.json").read_text())
    assert saved["batch"] == "Batch 2"
