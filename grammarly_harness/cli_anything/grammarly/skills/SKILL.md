---
name: "cli-anything-grammarly"
description: "Agent-native CLI harness for Grammarly Web (https://app.grammarly.com) to run AI detection, plagiarism checks, grammar checks, screenshot capture, and SimplePlan blog QA gates."
---

# cli-anything-grammarly

Agent-native CLI harness for **Grammarly Web** (`https://app.grammarly.com`) built using the CLI-Anything methodology. Automates Grammarly AI Detection, Plagiarism Checks, screenshot capture, and SimplePlan blog QA verification through a persistent Playwright Chromium profile.

## Installation & Prerequisites

```bash
cd agent-harness
pip install -e .
playwright install chromium
```

**Prerequisites:**
- Python 3.10+
- Playwright Chromium (`playwright install chromium`)
- Active Grammarly account signed into `https://app.grammarly.com` via `cli-anything-grammarly auth login` (Pro/Teams/Edu required for AI Detector & Plagiarism Checker)

## Usage

### Basic Commands

```bash
# Show help
cli-anything-grammarly --help

# Start interactive REPL mode
cli-anything-grammarly

# Check runtime & persistent profile readiness
cli-anything-grammarly --json auth doctor

# Sign into Grammarly once in headed Chromium
cli-anything-grammarly auth login

# Create a SimplePlan QA project
cli-anything-grammarly --json project create -o qa_project.json --profile simpleplan \
  --keywords "brand strategy,brand consistency,brand trust"

# Load a blog (.html, .md, .txt, or .pdf) and audit local rules
cli-anything-grammarly --project qa_project.json --json doc load draft.html

# Preview check without launching Chromium
cli-anything-grammarly --project qa_project.json --dry-run --json check run

# Run live Grammarly AI + Plagiarism check and capture screenshot
cli-anything-grammarly --project qa_project.json --json check run \
  --screenshot grammarly_scores.png

# Export verification report
cli-anything-grammarly --project qa_project.json --json export render report.md -p markdown --overwrite
```

## Command Groups

### Auth

Manage Playwright runtime and persistent Grammarly browser login.

| Command | Description |
|---------|-------------|
| `doctor` | Check Playwright, Chromium binary, profile state, and pypdf. |
| `login` | Open `https://app.grammarly.com` in headed Chromium for manual sign-in. |
| `status` | Verify whether the persistent profile is signed into Grammarly. |
| `logout` | Delete the local persistent browser profile directory (requires `--confirm`). |

### Project

Create, open, inspect, and manage Grammarly QA project files.

| Command | Description |
|---------|-------------|
| `profiles` | List built-in QA threshold profiles (`simpleplan`, `strict`, `standard`). |
| `create` | Create a new Grammarly QA project JSON file. |
| `open` | Open an existing Grammarly QA project JSON file. |
| `save` | Save the active project JSON to disk. |
| `info` | Display active project configuration, loaded document, and latest check. |

### Doc

Load, normalize, and audit blog documents before Grammarly submission.

| Command | Description |
|---------|-------------|
| `load` | Load an HTML, Markdown, TXT, or PDF draft into the active project. |
| `audit` | Audit SimplePlan constraints (word count, intro length, keywords, em dashes). |
| `show` | Show the normalized plain text queued for Grammarly submission. |

### Check

Execute real Grammarly AI detection, plagiarism, and grammar checks.

| Command | Description |
|---------|-------------|
| `run` | Run full AI Detection + Plagiarism check on Grammarly Web and capture screenshot. |
| `ai` | Run focused AI Detection check on Grammarly Web. |
| `plagiarism` | Run focused Plagiarism check on Grammarly Web. |
| `grammar` | Run grammar, spelling, and clarity check on Grammarly Web. |
| `record` | Record verified Grammarly percentages and screenshot into project history. |

### Browser

Inspect live Grammarly DOM selectors and capture browser screenshots.

| Command | Description |
|---------|-------------|
| `selectors` | Show the active Grammarly CSS/role selector map and override file location. |
| `inspect` | Inspect live page state, matched Grammarly selectors, and visible controls. |
| `screenshot` | Capture a PNG screenshot of a Grammarly or local URL. |

### Export

Render QA verification reports in JSON, Markdown, HTML, or summary format.

| Command | Description |
|---------|-------------|
| `presets` | List available export presets (`json`, `markdown`, `html`, `summary`). |
| `render` | Render the active project QA report to disk. |

### Session

Inspect session state and run undo/redo/save operations.

| Command | Description |
|---------|-------------|
| `status` | Show current session status, project path, and undo/redo depth. |
| `history` | List recorded project mutations in this session. |
| `undo` | Undo the last project mutation. |
| `redo` | Redo the last undone mutation. |
| `save` | Persist the active session project to disk. |

## For AI Agents

When using this CLI programmatically:

1. **Always use `--json` flag** for parseable output (`ai_pct`, `plagiarism_pct`, `gate.status`, `screenshot`).
2. **Use `--dry-run`** to validate input text and execution plan before launching Chromium.
3. **Check `auth status` first**; if `authenticated: false`, stop and ask the user to sign in via `cli-anything-grammarly auth login`.
4. **Never fabricate scores**; if Grammarly presents a CAPTCHA or UI selector change, inspect with `browser inspect --screenshot inspect.png` and adapt `~/.cli-anything-grammarly/selectors.json`.
5. **Verify outputs exist** (especially PNG screenshot and exported report files).

## Version

1.0.0
