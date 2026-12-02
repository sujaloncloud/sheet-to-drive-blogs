"""Project creation, persistence, profiles, and SimplePlan QA gate logic."""

from __future__ import annotations

import builtins
import json
import os
from datetime import datetime, timezone
from typing import Any, Optional

from cli_anything.grammarly.core.session import _locked_save_json

PROFILES: dict[str, dict[str, Any]] = {
    "simpleplan": {
        "description": "SimplePlan Media blog QA profile (<10% AI, <10% plagiarism, ~1500 words, >=15 keywords)",
        "max_ai_pct": 10.0,
        "max_plagiarism_pct": 10.0,
        "target_words_min": 1350,
        "target_words_max": 1700,
        "intro_words_min": 70,
        "intro_words_max": 100,
        "min_keyword_mentions": 15,
        "require_screenshot": True,
    },
    "strict": {
        "description": "Strict editorial QA profile (<5% AI, <5% plagiarism)",
        "max_ai_pct": 5.0,
        "max_plagiarism_pct": 5.0,
        "target_words_min": 1200,
        "target_words_max": 2000,
        "intro_words_min": 60,
        "intro_words_max": 120,
        "min_keyword_mentions": 15,
        "require_screenshot": True,
    },
    "standard": {
        "description": "General Grammarly document check (<15% AI, <10% plagiarism)",
        "max_ai_pct": 15.0,
        "max_plagiarism_pct": 10.0,
        "target_words_min": 300,
        "target_words_max": 10000,
        "intro_words_min": 30,
        "intro_words_max": 200,
        "min_keyword_mentions": 0,
        "require_screenshot": False,
    },
}


def list_profiles() -> dict[str, dict[str, Any]]:
    """Return all available QA threshold profiles."""
    return {name: dict(cfg) for name, cfg in PROFILES.items()}


def create_project(
    name: str = "untitled-blog",
    profile: str = "simpleplan",
    max_ai_pct: Optional[float] = None,
    max_plagiarism_pct: Optional[float] = None,
    keywords: Optional[list[str]] = None,
    sheet_url: Optional[str] = None,
    doc_url: Optional[str] = None,
) -> dict[str, Any]:
    """Create a new Grammarly QA project structure."""
    if profile not in PROFILES:
        valid = ", ".join(sorted(PROFILES))
        raise ValueError(f"Unknown profile '{profile}'. Valid profiles: {valid}")

    base_profile = dict(PROFILES[profile])
    if max_ai_pct is not None:
        base_profile["max_ai_pct"] = float(max_ai_pct)
    if max_plagiarism_pct is not None:
        base_profile["max_plagiarism_pct"] = float(max_plagiarism_pct)

    now = datetime.now(timezone.utc).isoformat()
    return {
        "schema_version": "1.0",
        "name": name,
        "profile": profile,
        "thresholds": base_profile,
        "metadata": {
            "sheet_url": sheet_url,
            "google_doc_url": doc_url,
            "grammarly_doc_url": None,
        },
        "document": {
            "title": name,
            "source_path": None,
            "source_format": None,
            "plain_text": "",
            "word_count": 0,
            "keywords": list(keywords or []),
            "local_audit": None,
        },
        "checks": [],
        "created_at": now,
        "updated_at": now,
    }


def open_project(path: str) -> dict[str, Any]:
    """Load an existing Grammarly QA project JSON file."""
    abs_path = os.path.abspath(os.path.expanduser(path))
    if not os.path.exists(abs_path):
        raise FileNotFoundError(f"Project file not found: {path}")
    with builtins.open(abs_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict) or "thresholds" not in data or "document" not in data:
        raise ValueError(f"Invalid Grammarly project file: {path}")
    return data


def save_project(project: dict[str, Any], path: str) -> str:
    """Persist a Grammarly QA project JSON file safely with exclusive locking."""
    project["updated_at"] = datetime.now(timezone.utc).isoformat()
    abs_path = os.path.abspath(os.path.expanduser(path))
    _locked_save_json(abs_path, project)
    return abs_path


def evaluate_gate(
    ai_pct: Optional[float],
    plagiarism_pct: Optional[float],
    thresholds: dict[str, Any],
    screenshot_path: Optional[str] = None,
) -> dict[str, Any]:
    """Evaluate AI detection and plagiarism percentages against configured limits."""
    max_ai = float(thresholds.get("max_ai_pct", 10.0))
    max_plag = float(thresholds.get("max_plagiarism_pct", 10.0))
    require_shot = bool(thresholds.get("require_screenshot", True))

    ai_ok = ai_pct is not None and ai_pct < max_ai
    plag_ok = plagiarism_pct is not None and plagiarism_pct < max_plag
    shot_ok = (not require_shot) or (bool(screenshot_path) and os.path.exists(str(screenshot_path)))

    reasons: list[str] = []
    if ai_pct is None:
        reasons.append("AI detection percentage not captured")
    elif not ai_ok:
        reasons.append(f"AI detection {ai_pct}% is not below {max_ai}%")

    if plagiarism_pct is None:
        reasons.append("Plagiarism percentage not captured")
    elif not plag_ok:
        reasons.append(f"Plagiarism {plagiarism_pct}% is not below {max_plag}%")

    if require_shot and not shot_ok:
        reasons.append("Verification screenshot missing")

    if ai_pct is None or plagiarism_pct is None:
        status = "INCOMPLETE"
    elif ai_ok and plag_ok and shot_ok:
        status = "PASS"
    else:
        status = "FAIL"

    return {
        "status": status,
        "passed": status == "PASS",
        "ai_pct": ai_pct,
        "max_ai_pct": max_ai,
        "ai_passed": ai_ok,
        "plagiarism_pct": plagiarism_pct,
        "max_plagiarism_pct": max_plag,
        "plagiarism_passed": plag_ok,
        "screenshot_present": shot_ok,
        "reasons": reasons,
    }


def record_check_run(project: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    """Append a Grammarly check run to project history and update gate evaluation."""
    thresholds = project.get("thresholds", PROFILES["simpleplan"])
    gate = evaluate_gate(
        ai_pct=result.get("ai_pct"),
        plagiarism_pct=result.get("plagiarism_pct"),
        thresholds=thresholds,
        screenshot_path=result.get("screenshot"),
    )
    entry = {
        "run_id": len(project.get("checks", [])) + 1,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "mode": result.get("mode", "full"),
        "grammarly_doc_url": result.get("doc_url"),
        "ai_pct": result.get("ai_pct"),
        "plagiarism_pct": result.get("plagiarism_pct"),
        "overall_score": result.get("overall_score"),
        "issues_count": result.get("issues_count"),
        "flagged_ai_segments": result.get("flagged_ai_segments", []),
        "flagged_plagiarism_segments": result.get("flagged_plagiarism_segments", []),
        "suggestions": result.get("suggestions", []),
        "screenshot": result.get("screenshot"),
        "gate": gate,
        "notes": result.get("notes", []),
    }
    project.setdefault("checks", []).append(entry)
    if result.get("doc_url"):
        project.setdefault("metadata", {})["grammarly_doc_url"] = result["doc_url"]
    return entry


def get_project_info(project: dict[str, Any]) -> dict[str, Any]:
    """Return a structured summary of project configuration, document, and latest check."""
    doc = project.get("document", {})
    checks = project.get("checks", [])
    latest = checks[-1] if checks else None
    return {
        "name": project.get("name"),
        "profile": project.get("profile"),
        "thresholds": project.get("thresholds"),
        "metadata": project.get("metadata"),
        "document": {
            "title": doc.get("title"),
            "source_path": doc.get("source_path"),
            "source_format": doc.get("source_format"),
            "word_count": doc.get("word_count", 0),
            "keyword_count": len(doc.get("keywords", [])),
            "has_text": bool(doc.get("plain_text")),
        },
        "total_checks": len(checks),
        "latest_check": latest,
        "created_at": project.get("created_at"),
        "updated_at": project.get("updated_at"),
    }


# Convenience aliases aligned with validation conventions
create = create_project
open = open_project
save = save_project
info = get_project_info
