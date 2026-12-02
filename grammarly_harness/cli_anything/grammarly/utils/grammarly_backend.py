"""Playwright persistent-profile backend for the Grammarly web application."""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Optional

APP_URL = "https://app.grammarly.com"

DEFAULT_SELECTORS: dict[str, list[str]] = {
    "new_doc_button": [
        '[data-name="new-ai-doc-add-btn"]',
        'button:text-is("New doc")',
        '[data-name="new-doc-btn"]',
        '[data-testid*="new-doc" i]',
        'button[aria-label*="New document" i]',
        'a[aria-label*="New document" i]',
        'button:text-is("New")',
        'a:text-is("New")',
        'button:text-is("New document")',
        'button:has-text("New document")',
        'a:has-text("New document")',
    ],
    "workspace_nav": [
        'a:text-is("Docs")',
        'button:text-is("Docs")',
        'a:text-is("Version history")',
        'a:text-is("Documents")',
        'button:text-is("Documents")',
        'h1:text-is("Documents")',
        'a:text-is("My Grammarly")',
        'button:text-is("Upload")',
        'a:text-is("Trash")',
        'a:text-is("Account")',
        'button:has-text("Sign out")',
        'a:has-text("Sign out")',
        '[aria-label="Account" i]',
        '[data-name="doc-list"]',
        '[data-testid*="doc-card" i]',
        '[data-testid*="document-list" i]',
    ],
    "title_input": [
        'input[aria-label="Document name"]',
        'input[placeholder="Name your doc"]',
        '[data-name="doc-title-input"]',
        'input[placeholder*="Untitled" i]',
        'input[aria-label*="Document title" i]',
        'input[aria-label*="title" i]',
        'textarea[aria-label*="title" i]',
    ],
    "editor": [
        '[role="textbox"][contenteditable="true"].kr-slate-editor',
        '[aria-label$="editor" i][contenteditable="true"]',
        '[data-name="editor-contenteditable"]',
        '.ql-editor[contenteditable="true"]',
        '.ProseMirror[contenteditable="true"]',
        '[role="textbox"][contenteditable="true"]',
        '[contenteditable="true"]',
        'textarea',
    ],
    "ai_plagiarism_tab": [
        'button:has-text("Check for AI text and plagiarism")',
        'button:has-text("AI text and plagiarism")',
        '[aria-label*="AI text and plagiarism" i]',
        '[data-name="plagiarism-btn"]',
    ],
    "ai_tab": [
        'button[aria-label="AI Detector"]',
        'button[aria-label="Open AI detector agent"]',
        'button:has-text("AI Detector")',
        'button:has-text("Check for AI text")',
        'button:has-text("AI text")',
        '[aria-label*="AI Detector" i]',
        '[aria-label*="AI text" i]',
        '[data-testid*="ai-detector" i]',
    ],
    "plagiarism_tab": [
        'button[aria-label="Plagiarism Checker"]',
        'button:has-text("Plagiarism Checker")',
        'button:has-text("Plagiarism")',
        '[aria-label*="Plagiarism" i]',
        '[data-name="plagiarism-btn"]',
        '[data-testid*="plagiarism" i]',
    ],
    "grammar_tab": [
        'button[aria-label="Grammarly"]',
        'button:has-text("All suggestions")',
        'button:has-text("Review")',
        'button:has-text("Correctness")',
        '[aria-label*="Correctness" i]',
        '[data-testid*="suggestions" i]',
    ],
    "sidebar": [
        '[data-name="sidebar"]',
        '[data-testid*="sidebar" i]',
        '[role="complementary"]',
        'aside',
        '[class*="sidebar" i]',
    ],
    "score_badge": [
        '[data-name="overall-score"]',
        '[aria-label*="Overall score" i]',
        'button:has-text("Overall score")',
        '[class*="score" i]',
    ],
    "flagged_ai": [
        '[data-purpose*="ai" i]',
        '[data-testid*="ai-highlight" i]',
        '[class*="aiDetection" i]',
        'mark[data-category="ai"]',
    ],
    "flagged_plagiarism": [
        '[data-purpose*="plagiarism" i]',
        '[data-testid*="plagiarism-highlight" i]',
        '[class*="plagiarism" i]',
        'mark[data-category="plagiarism"]',
    ],
}


def default_profile_dir() -> Path:
    """Return the persistent Playwright Chromium profile path."""
    override = os.environ.get("GRAMMARLY_PROFILE_DIR")
    if override:
        return Path(override).expanduser()
    return Path.home() / ".cli-anything-grammarly" / "profile"


def default_selectors_path() -> Path:
    """Return the optional user selector override JSON path."""
    override = os.environ.get("GRAMMARLY_SELECTORS_FILE")
    if override:
        return Path(override).expanduser()
    return Path.home() / ".cli-anything-grammarly" / "selectors.json"


def load_selectors() -> dict[str, list[str]]:
    """Return effective Grammarly selectors merged with user overrides if present."""
    merged: dict[str, list[str]] = {k: list(v) for k, v in DEFAULT_SELECTORS.items()}
    custom_path = default_selectors_path()
    if custom_path.is_file():
        data = json.loads(custom_path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            for key, value in data.items():
                if isinstance(value, list) and all(isinstance(item, str) for item in value):
                    existing = merged.get(key, [])
                    merged[key] = value + [item for item in existing if item not in value]
    return merged


def selector_report() -> dict[str, Any]:
    """Return the current URL targets and effective selector map."""
    custom_path = default_selectors_path()
    return {
        "app_url": APP_URL,
        "custom_selectors_file": str(custom_path),
        "custom_selectors_active": custom_path.is_file(),
        "selectors": load_selectors(),
    }


def doctor(profile_dir: str | Path | None = None) -> dict[str, Any]:
    """Check Playwright, Chromium binary, profile state, and pypdf readiness."""
    prof = Path(profile_dir).expanduser() if profile_dir else default_profile_dir()
    custom_sel = default_selectors_path()
    report: dict[str, Any] = {
        "app_url": APP_URL,
        "profile_dir": str(prof),
        "profile_exists": prof.exists(),
        "profile_has_session_data": any(
            (prof / "Default" / marker).exists()
            for marker in ("Cookies", "IndexedDB", "Local Storage")
        )
        if prof.exists()
        else False,
        "selectors_file": str(custom_sel),
        "selectors_override_present": custom_sel.is_file(),
        "playwright_available": False,
        "chromium_executable": None,
        "chromium_installed": False,
        "pypdf_available": False,
        "notes": [],
    }
    try:
        import pypdf  # noqa: F401

        report["pypdf_available"] = True
    except Exception as exc:
        report["notes"].append(f"pypdf missing: {exc}")

    try:
        from playwright.sync_api import sync_playwright

        report["playwright_available"] = True
        with sync_playwright() as p:
            exe = p.chromium.executable_path
            report["chromium_executable"] = exe
            report["chromium_installed"] = bool(exe and os.path.exists(exe))
            if not report["chromium_installed"]:
                report["notes"].append(
                    "Chromium binary not installed. Run: playwright install chromium"
                )
    except Exception as exc:
        report["notes"].append(f"playwright check failed: {exc}")

    return report


@contextmanager
def browser_session(
    profile_dir: str | Path | None = None,
    headless: bool = False,
    browser_channel: Optional[str] = None,
) -> Iterator[tuple[Any, Any]]:
    """Launch a persistent Playwright Chromium context and yield (page, context)."""
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError(
            "playwright is required. Install with: pip install playwright && playwright install chromium"
        ) from exc

    user_data_dir = Path(profile_dir).expanduser() if profile_dir else default_profile_dir()
    user_data_dir.mkdir(parents=True, exist_ok=True)

    pw = sync_playwright().start()
    context = None
    try:
        launch_kwargs: dict[str, Any] = {
            "headless": headless,
            "viewport": {"width": 1440, "height": 900},
            "args": ["--disable-blink-features=AutomationControlled"],
            "permissions": ["clipboard-read", "clipboard-write"],
        }
        if browser_channel:
            launch_kwargs["channel"] = browser_channel
        try:
            context = pw.chromium.launch_persistent_context(str(user_data_dir), **launch_kwargs)
        except PlaywrightError as exc:
            msg = str(exc)
            if "permissions" in msg.lower():
                launch_kwargs.pop("permissions", None)
                context = pw.chromium.launch_persistent_context(str(user_data_dir), **launch_kwargs)
            elif "Executable doesn't exist" in msg or "browserType.launch_persistent_context" in msg:
                raise RuntimeError(
                    "Playwright Chromium is not installed. Run: playwright install chromium"
                ) from exc
            else:
                raise RuntimeError(f"Failed to launch Playwright Chromium: {exc}") from exc

        page = context.pages[0] if context.pages else context.new_page()
        yield page, context
    finally:
        if context is not None:
            try:
                context.close()
            except Exception:
                pass
        pw.stop()


def detect_auth_and_challenges(page: Any) -> dict[str, Any]:
    """Inspect current page for Grammarly auth state or human-verification challenges."""
    url = (page.url or "").lower()
    title = ""
    body_text = ""
    has_password = False
    has_editor = False
    has_new_btn = False
    has_workspace_nav = False
    try:
        title = page.title() or ""
        body_text = page.evaluate("() => document.body ? document.body.innerText : ''") or ""
        has_password = page.locator('input[type="password"]').count() > 0
        selectors = load_selectors()
        has_editor = _first_visible(page, selectors["editor"]) is not None
        has_new_btn = _first_visible(page, selectors["new_doc_button"]) is not None
        has_workspace_nav = _first_visible(page, selectors.get("workspace_nav", [])) is not None
    except Exception:
        pass

    lowered_body = body_text.lower()
    challenge_markers = (
        "verify you are human",
        "checking your browser",
        "just a moment",
        "cf-turnstile",
        "complete the captcha",
        "solve the captcha",
        "access denied",
    )
    challenge_detected = (
        "challenges.cloudflare.com" in url
        or any(marker in lowered_body for marker in challenge_markers)
    )

    signin_url_markers = (
        "auth.grammarly.com",
        "/signin",
        "/signup",
        "/login",
        "/sso",
        "/verify",
        "accounts.google.com",
        "www.grammarly.com",
    )
    signin_text_markers = (
        "sign in to grammarly",
        "log in to grammarly",
        "continue with google",
        "sign in with google",
        "i don't have an account",
        "can't sign in?",
        "enter your email",
        "verification code",
        "check your email",
        "sign up it's free",
    )
    on_signin = (
        any(m in url for m in signin_url_markers)
        or has_password
        or any(m in lowered_body for m in signin_text_markers)
    )
    is_grammarly_app = (
        ("app.grammarly.com" in url)
        or ("docs.grammarly.com" in url)
        or ("coda.grammarly.com" in url)
    )
    authenticated = (
        (not challenge_detected)
        and (not on_signin)
        and (
            (has_editor or has_new_btn)
            or (is_grammarly_app and has_workspace_nav)
        )
    )

    return {
        "url": page.url,
        "title": title,
        "authenticated": bool(authenticated),
        "on_signin": bool(on_signin),
        "challenge_detected": bool(challenge_detected),
        "has_editor": has_editor,
        "has_new_doc_button": has_new_btn,
    }


def auth_login(
    url: str = APP_URL,
    profile_dir: str | Path | None = None,
    timeout_sec: int = 180,
    browser_channel: Optional[str] = None,
    wait_for_auth: bool = True,
) -> dict[str, Any]:
    """Open Grammarly in a headed persistent Chromium window so the user can sign in."""
    with browser_session(
        profile_dir=profile_dir,
        headless=False,
        browser_channel=browser_channel,
    ) as (page, _ctx):
        page.goto(url, wait_until="domcontentloaded", timeout=30_000)
        try:
            page.bring_to_front()
            if platform.system() == "Darwin":
                subprocess.run(
                    [
                        "osascript",
                        "-e",
                        'tell application "Google Chrome for Testing" to activate',
                    ],
                    capture_output=True,
                    timeout=3,
                )
        except Exception:
            pass
        time.sleep(2.5)
        if not wait_for_auth:
            state = detect_auth_and_challenges(page)
            state["profile_dir"] = str(Path(profile_dir).expanduser() if profile_dir else default_profile_dir())
            return state

        deadline = time.time() + max(timeout_sec, 5)
        state = detect_auth_and_challenges(page)
        stable_hits = 0
        while time.time() < deadline:
            if page.is_closed():
                break
            try:
                state = detect_auth_and_challenges(page)
            except Exception:
                break
            if state["authenticated"]:
                stable_hits += 1
                if stable_hits >= 3:
                    time.sleep(2.0)
                    break
            else:
                stable_hits = 0
            time.sleep(1.5)

        state["timed_out"] = not state["authenticated"]
        state["profile_dir"] = str(Path(profile_dir).expanduser() if profile_dir else default_profile_dir())
        return state


def auth_status(
    url: str = APP_URL,
    profile_dir: str | Path | None = None,
    headless: bool = False,
    browser_channel: Optional[str] = None,
) -> dict[str, Any]:
    """Check whether the persistent profile is currently authenticated in Grammarly."""
    with browser_session(
        profile_dir=profile_dir,
        headless=headless,
        browser_channel=browser_channel,
    ) as (page, _ctx):
        page.goto(url, wait_until="domcontentloaded", timeout=30_000)
        try:
            page.wait_for_load_state("networkidle", timeout=8_000)
        except Exception:
            pass
        state = detect_auth_and_challenges(page)
        state["profile_dir"] = str(Path(profile_dir).expanduser() if profile_dir else default_profile_dir())
        return state


def auth_logout(profile_dir: str | Path | None = None, confirm: bool = False) -> dict[str, Any]:
    """Remove the persistent Playwright browser profile directory."""
    if not confirm:
        raise RuntimeError("auth logout requires --confirm to delete the local browser profile.")
    prof = Path(profile_dir).expanduser() if profile_dir else default_profile_dir()
    existed = prof.exists()
    if existed:
        shutil.rmtree(prof)
    return {
        "profile_dir": str(prof),
        "removed": existed,
    }


def inspect_url(
    url: str = APP_URL,
    profile_dir: str | Path | None = None,
    headless: bool = False,
    screenshot_path: Optional[str | Path] = None,
    browser_channel: Optional[str] = None,
) -> dict[str, Any]:
    """Inspect live page state, matching Grammarly selectors, and visible sidebar controls."""
    selectors = load_selectors()
    with browser_session(
        profile_dir=profile_dir,
        headless=headless,
        browser_channel=browser_channel,
    ) as (page, _ctx):
        page.goto(url, wait_until="domcontentloaded", timeout=30_000)
        try:
            page.wait_for_load_state("networkidle", timeout=8_000)
        except Exception:
            pass
        state = detect_auth_and_challenges(page)
        matched: dict[str, list[str]] = {}
        for group, candidates in selectors.items():
            hits: list[str] = []
            for sel in candidates:
                try:
                    if page.locator(sel).count() > 0:
                        hits.append(sel)
                except Exception:
                    continue
            matched[group] = hits

        buttons = page.evaluate(
            """() => Array.from(document.querySelectorAll('button, [role="button"], a'))
                .slice(0, 60)
                .map(el => (el.innerText || el.getAttribute('aria-label') || '').trim())
                .filter(Boolean)"""
        )
        saved_shot = None
        if screenshot_path:
            out = Path(screenshot_path).expanduser().resolve()
            out.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(out), full_page=False)
            saved_shot = str(out)

        state.update(
            {
                "matched_selectors": matched,
                "visible_controls": buttons[:30],
                "screenshot": saved_shot,
            }
        )
        return state


def capture_screenshot(
    url: str,
    output: str | Path,
    profile_dir: str | Path | None = None,
    headless: bool = False,
    full_page: bool = False,
    browser_channel: Optional[str] = None,
) -> dict[str, Any]:
    """Capture a PNG screenshot of any Grammarly or local URL."""
    out = Path(output).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    with browser_session(
        profile_dir=profile_dir,
        headless=headless,
        browser_channel=browser_channel,
    ) as (page, _ctx):
        page.goto(url, wait_until="domcontentloaded", timeout=30_000)
        try:
            page.wait_for_load_state("networkidle", timeout=8_000)
        except Exception:
            pass
        page.screenshot(path=str(out), full_page=full_page)
        return {
            "url": page.url,
            "title": page.title(),
            "screenshot": str(out),
            "file_size": out.stat().st_size,
        }


def parse_check_metrics(sidebar_text: str, full_text: str = "") -> dict[str, Any]:
    """Extract AI %, Plagiarism %, overall score, and issue counts from Grammarly text."""
    combined = f"{sidebar_text}\n{full_text}".strip()

    ai_pct: Optional[float] = None
    ai_patterns = [
        r"(?:Possible\s+AI\s+text\s+detected|No\s+AI(?:-generated)?\s+text\s+detected|AI(?:-generated)?\s+text\s+detected)\s*[:\-]?\s*(\d+(?:\.\d+)?)\s*%",
        r"(\d+(?:\.\d+)?)\s*%\s*(?:of\s+this\s+text\s+(?:appears|seems)\s+to\s+be\s+AI(?:-generated)?|AI[- ]generated|AI\s+text|AI\b)",
        r"AI(?:\s+text|\s+detection|\s+score)?\s*[:\-]?\s*(\d+(?:\.\d+)?)\s*%",
    ]
    for pat in ai_patterns:
        m = re.search(pat, combined, flags=re.IGNORECASE)
        if m:
            ai_pct = float(m.group(1))
            break
    if ai_pct is None and re.search(
        r"\b(?:no\s+AI(?:-generated)?\s+text\s+detected|0\s*%\s*AI|0\s*%\s*of\s+this\s+text)\b",
        combined,
        flags=re.IGNORECASE,
    ):
        ai_pct = 0.0

    plagiarism_pct: Optional[float] = None
    plag_patterns = [
        r"(?:Copied\s+text\s+detected|Plagiarism\s+detected|Plagiarism\s+score)\s*[:\-]?\s*(\d+(?:\.\d+)?)\s*%",
        r"(\d+(?:\.\d+)?)\s*%\s*(?:plagiarism|plagiarized|matched|of\s+your\s+text\s+matches|unoriginal)",
        r"Plagiarism(?:\s+score|\s+check)?\s*[:\-]\s*(\d+(?:\.\d+)?)\s*%",
    ]
    for pat in plag_patterns:
        m = re.search(pat, combined, flags=re.IGNORECASE)
        if m:
            plagiarism_pct = float(m.group(1))
            break
    if plagiarism_pct is None and re.search(
        r"\b(?:no\s+plagiarism\s+found|no\s+copied\s+text\s+detected|looks\s+original|0\s*%\s*plagiarism|0\s*%\s*copied)\b",
        combined,
        flags=re.IGNORECASE,
    ):
        plagiarism_pct = 0.0

    overall_score: Optional[int] = None
    for score_pat in (
        r"\b(\d{1,3})\s+Overall\s+score\b",
        r"(?:Overall\s+score|Writing\s+quality|Writing\s+score|Score)\s*[:\-]?\s*(\d{1,3})\b",
    ):
        m_score = re.search(score_pat, combined, flags=re.IGNORECASE)
        if m_score:
            val = int(m_score.group(1))
            if 0 <= val <= 100:
                overall_score = val
                break

    issues_count: Optional[int] = None
    m_issues = re.search(
        r"\b(\d+)\s+(?:suggestions?|issues?|alerts?)\b",
        combined,
        flags=re.IGNORECASE,
    )
    if m_issues:
        issues_count = int(m_issues.group(1))

    return {
        "ai_pct": ai_pct,
        "plagiarism_pct": plagiarism_pct,
        "overall_score": overall_score,
        "issues_count": issues_count,
    }


def build_dry_run(
    text: str,
    title: str = "Untitled Blog",
    mode: str = "full",
    url: str = APP_URL,
    doc_url: Optional[str] = None,
    screenshot_path: Optional[str] = None,
) -> dict[str, Any]:
    """Build a dry-run browser execution plan without launching Chromium."""
    return {
        "dry_run": True,
        "mode": mode,
        "target_url": doc_url or url,
        "title": title,
        "character_count": len(text),
        "word_count": len(re.findall(r"\b\w+\b", text)),
        "screenshot": screenshot_path,
        "selectors": load_selectors(),
        "safety": {
            "browser_launched": False,
            "project_saved": False,
        },
    }


def run_check(
    text: str,
    title: str = "Untitled Blog",
    mode: str = "full",
    url: str = APP_URL,
    doc_url: Optional[str] = None,
    screenshot_path: Optional[str | Path] = None,
    profile_dir: str | Path | None = None,
    headless: bool = False,
    scan_timeout_sec: int = 60,
    browser_channel: Optional[str] = None,
) -> dict[str, Any]:
    """Run Grammarly check in real Chromium via persistent profile and capture screenshot."""
    if not text.strip():
        raise ValueError("Cannot check empty text in Grammarly.")
    if mode not in {"full", "ai", "plagiarism", "grammar"}:
        raise ValueError(f"Unsupported check mode: {mode}")

    selectors = load_selectors()
    notes: list[str] = []

    with browser_session(
        profile_dir=profile_dir,
        headless=headless,
        browser_channel=browser_channel,
    ) as (page, _ctx):
        target = doc_url or url
        page.goto(target, wait_until="domcontentloaded", timeout=30_000)
        try:
            page.wait_for_load_state("networkidle", timeout=10_000)
        except Exception:
            pass

        auth_info = detect_auth_and_challenges(page)
        if auth_info["challenge_detected"]:
            raise RuntimeError(
                "Grammarly presented a human-verification/CAPTCHA challenge. "
                "Run `cli-anything-grammarly auth login` and complete verification manually."
            )
        if not auth_info["authenticated"]:
            raise RuntimeError(
                "Not signed into Grammarly. Run `cli-anything-grammarly auth login` first."
            )

        editor_loc = _first_visible(page, selectors["editor"])
        if editor_loc is None and not doc_url:
            new_btn = _wait_for_first_visible(
                page, selectors["new_doc_button"], timeout_ms=45_000
            )
            if new_btn is not None:
                new_btn.click()
                editor_loc = _wait_for_first_visible(page, selectors["editor"], timeout_ms=45_000)
            else:
                editor_loc = _first_visible(page, selectors["editor"])

        if editor_loc is None:
            raise RuntimeError(
                f"Grammarly document editor not found at {page.url}. "
                "Run `cli-anything-grammarly browser inspect` to inspect current DOM selectors."
            )

        title_loc = _first_visible(page, selectors["title_input"])
        if title_loc is not None and title:
            try:
                is_inert = title_loc.evaluate(
                    "el => Boolean(el.disabled || el.closest('[inert]'))"
                )
                if not is_inert:
                    title_loc.click(timeout=2000)
                    title_loc.fill(title, timeout=2000)
                    try:
                        page.keyboard.press("Enter")
                    except Exception:
                        pass
            except Exception as exc:
                notes.append(f"Could not set title input: {exc}")
        try:
            page_name_loc = _first_visible(page, ['textarea[aria-label="Page name"]'])
            if (
                page_name_loc is not None
                and title
                and not page_name_loc.evaluate("el => Boolean(el.disabled || el.closest('[inert]'))")
                and not (page_name_loc.input_value() or "").strip()
            ):
                page_name_loc.click(timeout=2000)
                page_name_loc.fill(title, timeout=2000)
                page.keyboard.press("Enter")
        except Exception:
            pass

        _populate_editor(page, editor_loc, text)
        is_live_grammarly = "grammarly.com" in (getattr(page, "url", "") or "").lower()
        if is_live_grammarly:
            time.sleep(4.0)

        initial_body_text = ""
        try:
            initial_body_text = page.evaluate("() => document.body ? document.body.innerText : ''") or ""
        except Exception:
            pass

        # Trigger requested check panel(s)
        triggers_clicked: list[str] = []
        panel_texts: list[str] = []
        flagged_ai: list[str] = []
        flagged_plag: list[str] = []
        ai_shot: Optional[str] = None
        plag_shot: Optional[str] = None

        out_path: Optional[Path] = (
            Path(screenshot_path).expanduser().resolve() if screenshot_path else None
        )
        if out_path is not None:
            out_path.parent.mkdir(parents=True, exist_ok=True)

        if mode == "full":
            combined_btn = _first_visible(page, selectors["ai_plagiarism_tab"])
            if combined_btn is not None:
                combined_btn.click()
                triggers_clicked.append("ai_plagiarism_tab")
                _wait_for_scan_settle(page, timeout_sec=scan_timeout_sec)
                panel_texts.append(_extract_sidebar_text(page, selectors["sidebar"]))
                flagged_ai.extend(_collect_texts(page, selectors["flagged_ai"]))
                flagged_plag.extend(_collect_texts(page, selectors["flagged_plagiarism"]))
            else:
                for key in ("ai_tab", "plagiarism_tab"):
                    btn = _first_visible(page, selectors[key])
                    if btn is not None:
                        btn.click()
                        triggers_clicked.append(key)
                        _wait_for_scan_settle(page, timeout_sec=scan_timeout_sec)
                        panel_texts.append(_extract_sidebar_text(page, selectors["sidebar"]))
                        if key == "ai_tab":
                            flagged_ai.extend(_collect_texts(page, selectors["flagged_ai"]))
                            if not flagged_ai and is_live_grammarly:
                                flagged_ai.extend(_collect_editor_highlights(page))
                            if out_path is not None:
                                ai_out = out_path.with_name(f"{out_path.stem}_ai{out_path.suffix}")
                                page.screenshot(path=str(ai_out), full_page=False)
                                ai_shot = str(ai_out)
                        else:
                            flagged_plag.extend(_collect_texts(page, selectors["flagged_plagiarism"]))
                            if out_path is not None:
                                plag_out = out_path.with_name(
                                    f"{out_path.stem}_plagiarism{out_path.suffix}"
                                )
                                page.screenshot(path=str(plag_out), full_page=False)
                                plag_shot = str(plag_out)
        elif mode == "ai":
            btn = _first_visible(page, selectors["ai_tab"]) or _first_visible(
                page, selectors["ai_plagiarism_tab"]
            )
            if btn is not None:
                btn.click()
                triggers_clicked.append("ai_tab")
                _wait_for_scan_settle(page, timeout_sec=scan_timeout_sec)
                panel_texts.append(_extract_sidebar_text(page, selectors["sidebar"]))
                flagged_ai.extend(_collect_texts(page, selectors["flagged_ai"]))
                if not flagged_ai and is_live_grammarly:
                    flagged_ai.extend(_collect_editor_highlights(page))
        elif mode == "plagiarism":
            btn = _first_visible(page, selectors["plagiarism_tab"]) or _first_visible(
                page, selectors["ai_plagiarism_tab"]
            )
            if btn is not None:
                btn.click()
                triggers_clicked.append("plagiarism_tab")
                _wait_for_scan_settle(page, timeout_sec=scan_timeout_sec)
                panel_texts.append(_extract_sidebar_text(page, selectors["sidebar"]))
                flagged_plag.extend(_collect_texts(page, selectors["flagged_plagiarism"]))
        elif mode == "grammar":
            btn = _first_visible(page, selectors["grammar_tab"])
            if btn is not None:
                btn.click()
                triggers_clicked.append("grammar_tab")
            _wait_for_scan_settle(page, timeout_sec=min(scan_timeout_sec, 20))
            panel_texts.append(_extract_sidebar_text(page, selectors["sidebar"]))

        if not triggers_clicked:
            notes.append(
                "No AI/Plagiarism/Grammar sidebar trigger button matched; reading visible page state."
            )

        sidebar_text = "\n\n---\n\n".join(t for t in panel_texts if t) or _extract_sidebar_text(
            page, selectors["sidebar"]
        )
        full_text = ""
        try:
            current_body = page.evaluate("() => document.body ? document.body.innerText : ''") or ""
            full_text = "\n".join(part for part in (initial_body_text, current_body) if part)
        except Exception:
            full_text = initial_body_text

        metrics = parse_check_metrics(sidebar_text, full_text=full_text)
        flagged_ai = list(dict.fromkeys(flagged_ai or _collect_texts(page, selectors["flagged_ai"])))
        flagged_plag = list(
            dict.fromkeys(flagged_plag or _collect_texts(page, selectors["flagged_plagiarism"]))
        )

        saved_shot: Optional[str] = None
        if out_path is not None:
            page.screenshot(path=str(out_path), full_page=False)
            saved_shot = str(out_path)

        return {
            "mode": mode,
            "doc_url": page.url,
            "title": title,
            "ai_pct": metrics["ai_pct"],
            "plagiarism_pct": metrics["plagiarism_pct"],
            "overall_score": metrics["overall_score"],
            "issues_count": metrics["issues_count"],
            "flagged_ai_segments": flagged_ai,
            "flagged_plagiarism_segments": flagged_plag,
            "triggers_clicked": triggers_clicked,
            "screenshot": saved_shot,
            "ai_screenshot": ai_shot,
            "plagiarism_screenshot": plag_shot,
            "raw_sidebar_excerpt": sidebar_text[:1500],
            "notes": notes,
        }


def _first_visible(page: Any, candidate_selectors: list[str]) -> Optional[Any]:
    for sel in candidate_selectors:
        try:
            loc = page.locator(sel)
            if loc.count() > 0 and loc.first.is_visible():
                return loc.first
        except Exception:
            continue
    return None


def _wait_for_first_visible(
    page: Any, candidate_selectors: list[str], timeout_ms: int = 15_000
) -> Optional[Any]:
    deadline = time.time() + timeout_ms / 1000.0
    while time.time() < deadline:
        found = _first_visible(page, candidate_selectors)
        if found is not None:
            return found
        time.sleep(0.3)
    return None


def _populate_editor(page: Any, editor_loc: Any, text: str) -> None:
    """Insert text into contenteditable / textarea editor cleanly."""
    select_all = "Meta+a" if platform.system() == "Darwin" else "Control+a"
    paste_key = "Meta+v" if platform.system() == "Darwin" else "Control+v"

    editor_loc.click()
    page.keyboard.press(select_all)
    page.keyboard.press("Backspace")

    tag_name = ""
    try:
        tag_name = editor_loc.evaluate("el => el.tagName.toLowerCase()")
    except Exception:
        pass

    if tag_name == "textarea":
        editor_loc.fill(text)
        return

    # Attempt clipboard paste first (fastest & cleanest for ProseMirror/Quill)
    pasted = False
    try:
        page.evaluate(
            "async txt => { if (navigator.clipboard) { await navigator.clipboard.writeText(txt); } }",
            text,
        )
        page.keyboard.press(paste_key)
        time.sleep(0.4)
        current_len = editor_loc.evaluate("el => (el.innerText || '').trim().length")
        if current_len >= min(len(text.strip()), 20):
            pasted = True
    except Exception:
        pasted = False

    if not pasted:
        page.keyboard.insert_text(text)
        time.sleep(0.5)


def _wait_for_scan_settle(page: Any, timeout_sec: int = 60) -> None:
    """Wait until Grammarly scanning/loading indicators disappear or timeout."""
    is_live = "grammarly.com" in (getattr(page, "url", "") or "").lower()
    deadline = time.time() + max(timeout_sec, 5)
    time.sleep(1.5 if is_live else 0.5)
    clean_streak = 0
    needed_streak = 2 if is_live else 1
    while time.time() < deadline:
        try:
            scanning = page.evaluate(
                """() => {
                    const txt = (document.body ? document.body.innerText : '').toLowerCase();
                    const markers = [
                        'checking for',
                        'scanning...',
                        'analyzing...',
                        'analyzing your text',
                        'searching through websites',
                        'checking academic publications',
                        'identifying copied text',
                    ];
                    return markers.some(m => txt.includes(m));
                }"""
            )
            if not scanning:
                clean_streak += 1
                if clean_streak >= needed_streak:
                    if is_live:
                        time.sleep(1.0)
                    return
            else:
                clean_streak = 0
        except Exception:
            return
        time.sleep(1.0)


def _extract_sidebar_text(page: Any, sidebar_selectors: list[str]) -> str:
    for sel in sidebar_selectors:
        try:
            loc = page.locator(sel)
            if loc.count() > 0:
                txt = loc.first.inner_text()
                if txt and txt.strip():
                    return txt.strip()
        except Exception:
            continue

    try:
        panel_text = page.evaluate(
            """() => {
                const vw = window.innerWidth || 1440;
                let best = '';
                let bestArea = 0;
                for (const el of document.querySelectorAll('aside, section, div')) {
                    const r = el.getBoundingClientRect();
                    if (
                        r.left >= vw * 0.58 &&
                        r.right <= vw - 45 &&
                        r.width >= 200 &&
                        r.height >= 150 &&
                        r.top >= 30
                    ) {
                        const style = window.getComputedStyle(el);
                        if (style.display === 'none' || style.visibility === 'hidden') continue;
                        const txt = (el.innerText || '').trim();
                        if (!txt) continue;
                        const area = r.width * r.height;
                        if (area > bestArea) {
                            bestArea = area;
                            best = txt;
                        }
                    }
                }
                return best;
            }"""
        )
        if panel_text and str(panel_text).strip():
            return str(panel_text).strip()
    except Exception:
        pass
    return ""


def _collect_editor_highlights(page: Any, limit: int = 30) -> list[str]:
    """Collect highlighted spans inside the Coda/Grammarly Slate editor canvas."""
    try:
        items = page.evaluate(
            """(limit) => {
                const root = document.querySelector(
                    'div[role="textbox"][contenteditable="true"].kr-slate-editor, div[role="textbox"][contenteditable="true"]'
                );
                if (!root) return [];
                const out = [];
                for (const el of root.querySelectorAll('mark, span, [data-highlighted]')) {
                    const txt = (el.innerText || '').trim();
                    if (txt.length < 12) continue;
                    const bg = window.getComputedStyle(el).backgroundColor || '';
                    const isColored = bg && bg !== 'rgba(0, 0, 0, 0)' && bg !== 'transparent' && bg !== 'rgb(255, 255, 255)';
                    const cls = (el.className || '').toString().toLowerCase();
                    if (el.tagName === 'MARK' || el.hasAttribute('data-highlighted') || cls.includes('highlight') || isColored) {
                        if (!out.includes(txt)) out.push(txt);
                        if (out.length >= limit) break;
                    }
                }
                return out;
            }""",
            limit,
        )
        return [str(x).strip() for x in (items or []) if str(x).strip()]
    except Exception:
        return []


def _collect_texts(page: Any, selectors: list[str], limit: int = 20) -> list[str]:
    results: list[str] = []
    for sel in selectors:
        try:
            loc = page.locator(sel)
            count = min(loc.count(), limit)
            for idx in range(count):
                txt = (loc.nth(idx).inner_text() or "").strip()
                if txt and txt not in results:
                    results.append(txt)
        except Exception:
            continue
    return results


def _split_paragraphs_balanced(text: str, max_chunk_words: int = 750) -> list[str]:
    """Split text along paragraph boundaries so each chunk stays within max_chunk_words."""
    paras = [p.strip() for p in re.split(r"\n\s*\n+", text.strip()) if p.strip()]
    if not paras:
        return [text.strip()]
    chunks: list[list[str]] = []
    current: list[str] = []
    current_words = 0
    for para in paras:
        pw = len(re.findall(r"\b\w+\b", para))
        if current and current_words + pw > max_chunk_words:
            chunks.append(current)
            current = [para]
            current_words = pw
        else:
            current.append(para)
            current_words += pw
    if current:
        chunks.append(current)
    return ["\n\n".join(c) for c in chunks]


def _reset_editor_scroll(page: Any) -> None:
    """Scroll editor and its scrollable ancestors back to the very top."""
    try:
        page.evaluate(
            """() => {
                const ed = document.querySelector(
                    'div[role="textbox"][contenteditable="true"].kr-slate-editor, div[role="textbox"][contenteditable="true"]'
                );
                if (!ed) return;
                let cur = ed;
                while (cur && cur !== document.body) {
                    cur.scrollTop = 0;
                    cur = cur.parentElement;
                }
                window.scrollTo(0, 0);
            }"""
        )
    except Exception:
        pass


def _humanize_active_page(page: Any, scan_timeout_sec: int = 60) -> dict[str, Any]:
    """Trigger Grammarly Pro's The Humanizer agent on the active Coda doc and accept suggestions."""
    top_key = "Meta+ArrowUp" if platform.system() == "Darwin" else "Control+Home"
    page.keyboard.press(top_key)
    _reset_editor_scroll(page)
    time.sleep(2.5)

    selectors = load_selectors()
    humanizer_card = page.locator('button:has-text("The Humanizer"):visible')
    if humanizer_card.count() == 0:
        humanizer_icon = page.locator('button[aria-label="Humanizer"]:visible').first
        if humanizer_icon.count() > 0:
            humanizer_icon.click()
            time.sleep(2.0)

    target_card = page.locator('button:has-text("The Humanizer"):visible').first
    if target_card.count() == 0 or not target_card.is_visible():
        raise RuntimeError("Grammarly Humanizer control ('The Humanizer') is not visible on page.")

    if target_card.get_attribute("aria-pressed") == "true":
        # Already selected and enabled/disabled for this document; no toggle needed.
        pass
    else:
        target_card.click()

    prev_left = -1
    stable = 0
    for idx in range(25):
        time.sleep(2.0)
        state = page.evaluate(
            """() => {
                const acc = Array.from(document.querySelectorAll('button')).filter(b => {
                    const r = b.getBoundingClientRect();
                    return r.width > 0 && r.height > 0 && (b.innerText || '').trim() === 'Accept';
                }).length;
                const left = Array.from(document.querySelectorAll('button')).filter(el => {
                    const r = el.getBoundingClientRect();
                    const t = (el.innerText || '').trim().toLowerCase();
                    return (
                        r.width > 80 &&
                        r.height > 20 &&
                        r.left < 60 &&
                        r.top > 60 &&
                        t.length > 5 &&
                        !t.includes('resemblance to ai') &&
                        !t.includes('ai patterns')
                    );
                }).length;
                const hBtn = Array.from(document.querySelectorAll('button')).find(
                    b => b.offsetParent && (b.innerText || '').includes('The Humanizer')
                );
                const hTxt = hBtn ? (hBtn.innerText || '').trim() : '';
                const hasBadge = /\\b\\d+\\s*$/.test(hTxt);
                const spin = hBtn ? Boolean(hBtn.querySelector('[role="progressbar"], [class*="spin"], [class*="Spinner"], [class*="progress"]')) : false;
                return {acc, left, spin, hasBadge};
            }"""
        )
        if state["acc"] > 0 and state["hasBadge"] and not state["spin"]:
            break
        if (state["acc"] > 0 or state["left"] > 0) and not state["spin"] and state["left"] == prev_left and idx >= 3:
            stable += 1
            if stable >= 2:
                break
        else:
            stable = 0
        prev_left = state["left"]

    _reset_editor_scroll(page)
    time.sleep(0.5)

    accepted = 0
    for _pass in range(18):
        clicked_here = 0
        for _step in range(60):
            dismissed = page.evaluate(
                """() => {
                    const btns = Array.from(document.querySelectorAll('button')).filter(b => {
                        const r = b.getBoundingClientRect();
                        return r.width > 0 && r.height > 0;
                    });
                    const launch = btns.find(b => (b.innerText || '').trim() === 'Launch AI Detector');
                    const dismiss = btns.find(b => (b.innerText || '').trim() === 'Dismiss');
                    if (launch && dismiss) {
                        dismiss.click();
                        return true;
                    }
                    return false;
                }"""
            )
            if dismissed:
                time.sleep(0.5)
                continue

            acc_box = page.evaluate(
                """() => {
                    const b = Array.from(document.querySelectorAll('button')).find(x => {
                        const r = x.getBoundingClientRect();
                        return r.width > 0 && r.height > 0 && (x.innerText || '').trim() === 'Accept';
                    });
                    if (!b) return null;
                    const r = b.getBoundingClientRect();
                    return {x: r.left + r.width / 2, y: r.top + r.height / 2};
                }"""
            )
            if acc_box:
                page.mouse.click(acc_box["x"], acc_box["y"])
                accepted += 1
                clicked_here += 1
                time.sleep(0.55)
                continue

            g_box = page.evaluate(
                """() => {
                    const b = Array.from(document.querySelectorAll('button')).find(x => {
                        const r = x.getBoundingClientRect();
                        const t = (x.innerText || '').trim();
                        const low = t.toLowerCase();
                        return (
                            r.width > 80 &&
                            r.height > 20 &&
                            r.left < 60 &&
                            r.top > 70 &&
                            r.top < window.innerHeight - 40 &&
                            t.length > 8 &&
                            !low.includes('resemblance to ai') &&
                            !low.includes('ai patterns')
                        );
                    });
                    if (!b) return null;
                    const r = b.getBoundingClientRect();
                    return {x: r.left + r.width / 2, y: r.top + r.height / 2};
                }"""
            )
            if g_box:
                page.mouse.click(g_box["x"], g_box["y"])
                time.sleep(0.5)
                acc2 = page.evaluate(
                    """() => {
                        const b = Array.from(document.querySelectorAll('button')).find(x => {
                            const r = x.getBoundingClientRect();
                            return r.width > 0 && r.height > 0 && (x.innerText || '').trim() === 'Accept';
                        });
                        if (!b) return null;
                        const r = b.getBoundingClientRect();
                        return {x: r.left + r.width / 2, y: r.top + r.height / 2};
                    }"""
                )
                if acc2:
                    page.mouse.click(acc2["x"], acc2["y"])
                    accepted += 1
                    clicked_here += 1
                    time.sleep(0.55)
                    continue
            break

        scrolled = page.evaluate(
            """() => {
                const ed = document.querySelector('div[role="textbox"][contenteditable="true"].kr-slate-editor');
                if (!ed) return false;
                let cur = ed.parentElement;
                while (cur && cur !== document.body) {
                    if (
                        cur.scrollHeight > cur.clientHeight + 50 &&
                        ['auto', 'scroll', 'overlay'].includes(getComputedStyle(cur).overflowY)
                    ) {
                        const before = cur.scrollTop;
                        cur.scrollTop += 450;
                        return cur.scrollTop > before;
                    }
                    cur = cur.parentElement;
                }
                return false;
            }"""
        )
        if not scrolled and clicked_here == 0:
            break
        time.sleep(0.7)

    humanized_text = page.evaluate(
        """() => {
            const ed = document.querySelector(
                'div[role="textbox"][contenteditable="true"].kr-slate-editor, div[role="textbox"][contenteditable="true"]'
            );
            return ed ? (ed.innerText || '').trim() : '';
        }"""
    )

    ai_btn = _first_visible(page, selectors["ai_tab"])
    ai_pct: Optional[float] = None
    ai_excerpt = ""
    if ai_btn is not None:
        ai_btn.click()
        _wait_for_scan_settle(page, timeout_sec=scan_timeout_sec)
        ai_excerpt = _extract_sidebar_text(page, selectors["sidebar"])
        ai_pct = parse_check_metrics(ai_excerpt).get("ai_pct")

    return {
        "accepted": accepted,
        "text": str(humanized_text or "").strip(),
        "ai_pct": ai_pct,
        "doc_url": page.url,
        "ai_excerpt": ai_excerpt[:600],
    }


def run_humanize(
    text: str,
    title: str = "Humanize Draft",
    url: str = APP_URL,
    doc_url: Optional[str] = None,
    output_text_path: Optional[str | Path] = None,
    screenshot_path: Optional[str | Path] = None,
    profile_dir: str | Path | None = None,
    headless: bool = False,
    scan_timeout_sec: int = 60,
    browser_channel: Optional[str] = None,
    max_chunk_words: int = 750,
) -> dict[str, Any]:
    """Run Grammarly Pro's The Humanizer across text (auto-chunked) and extract revised text."""
    if not text.strip():
        raise ValueError("Cannot humanize empty text.")

    selectors = load_selectors()
    chunks = [text.strip()] if doc_url else _split_paragraphs_balanced(text, max_chunk_words=max_chunk_words)
    chunk_results: list[dict[str, Any]] = []
    humanized_parts: list[str] = []
    total_accepted = 0

    with browser_session(
        profile_dir=profile_dir,
        headless=headless,
        browser_channel=browser_channel,
    ) as (page, _ctx):
        for idx, chunk in enumerate(chunks):
            target = doc_url if (idx == 0 and doc_url) else url
            page.goto(target, wait_until="domcontentloaded", timeout=30_000)
            try:
                page.wait_for_load_state("networkidle", timeout=10_000)
            except Exception:
                pass

            auth_info = detect_auth_and_challenges(page)
            if auth_info["challenge_detected"]:
                raise RuntimeError(
                    "Grammarly presented a human-verification/CAPTCHA challenge. "
                    "Run `cli-anything-grammarly auth login` first."
                )
            if not auth_info["authenticated"]:
                raise RuntimeError(
                    "Not signed into Grammarly. Run `cli-anything-grammarly auth login` first."
                )

            editor_loc = _first_visible(page, selectors["editor"])
            if editor_loc is None and not (idx == 0 and doc_url):
                new_btn = _wait_for_first_visible(page, selectors["new_doc_button"], timeout_ms=45_000)
                if new_btn is not None:
                    new_btn.click()
                    editor_loc = _wait_for_first_visible(page, selectors["editor"], timeout_ms=45_000)
                else:
                    editor_loc = _first_visible(page, selectors["editor"])

            if editor_loc is None:
                raise RuntimeError(f"Grammarly document editor not found at {page.url}.")

            time.sleep(1.5)
            _populate_editor(page, editor_loc, chunk)
            time.sleep(3.5)
            chunk_res = _humanize_active_page(page, scan_timeout_sec=scan_timeout_sec)
            if chunk_res["accepted"] == 0:
                time.sleep(2.0)
                chunk_res = _humanize_active_page(page, scan_timeout_sec=scan_timeout_sec)
            total_accepted += chunk_res["accepted"]
            humanized_parts.append(chunk_res["text"] or chunk)
            chunk_results.append(
                {
                    "chunk": idx + 1,
                    "accepted": chunk_res["accepted"],
                    "ai_pct": chunk_res["ai_pct"],
                    "doc_url": chunk_res["doc_url"],
                }
            )
            if screenshot_path and idx == len(chunks) - 1:
                out_shot = Path(screenshot_path).expanduser().resolve()
                out_shot.parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(out_shot), full_page=False)

    merged_text = "\n\n".join(part for part in humanized_parts if part).strip()
    saved_out: Optional[str] = None
    if output_text_path:
        out_p = Path(output_text_path).expanduser().resolve()
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(merged_text, encoding="utf-8")
        saved_out = str(out_p)

    return {
        "title": title,
        "chunks_count": len(chunks),
        "total_accepted": total_accepted,
        "chunk_results": chunk_results,
        "word_count": len(re.findall(r"\b\w+\b", merged_text)),
        "output_text_path": saved_out,
        "screenshot": str(Path(screenshot_path).expanduser().resolve()) if screenshot_path else None,
        "humanized_text": merged_text,
    }
