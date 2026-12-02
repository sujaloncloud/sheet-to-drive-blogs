# cli-anything-grammarly

Agent-native CLI harness for **Grammarly Web** (`https://app.grammarly.com`) built using the CLI-Anything methodology. Automates Grammarly AI Detection, Plagiarism Checks, screenshot capture, and SimplePlan blog QA verification through a persistent Playwright Chromium profile.

## Prerequisites

- Python 3.10+
- Playwright Chromium browser (`playwright install chromium`)
- Active Grammarly account (Pro/Teams/Edu required on `app.grammarly.com` for AI Detector & Plagiarism Checker)

## Installation

```bash
cd agent-harness
pip install -e .
playwright install chromium
```

Verify installation:

```bash
cli-anything-grammarly --help
cli-anything-grammarly auth doctor --json
```

## Quick Start

### 1. Sign into Grammarly Once (Persistent Profile)

```bash
cli-anything-grammarly auth login
```

This opens a headed Chromium window at `https://app.grammarly.com` using `~/.cli-anything-grammarly/profile`. Sign in manually once; subsequent runs reuse your authenticated session. Verify anytime with:

```bash
cli-anything-grammarly --json auth status
```

### 2. Run the SimplePlan Blog QA Workflow

```bash
# Create QA project with SimplePlan thresholds (<10% AI, <10% plagiarism, >=15 keywords)
cli-anything-grammarly project create -o blog_qa.json --profile simpleplan \
  --keywords "brand strategy,brand consistency,brand trust"

# Load drafted blog HTML/Markdown/PDF and audit local SimplePlan rules
cli-anything-grammarly --project blog_qa.json doc load draft.html

# Preview browser action without launching Chromium
cli-anything-grammarly --project blog_qa.json --dry-run --json check run

# Run live AI Detection + Plagiarism check on app.grammarly.com and save screenshot
cli-anything-grammarly --project blog_qa.json --json check run \
  --screenshot blog_qa_scores.png

# Export Markdown QA report
cli-anything-grammarly --project blog_qa.json export render blog_qa_report.md -p markdown --overwrite
```

### 3. Interactive REPL Mode

Run without subcommands to enter the interactive REPL:

```bash
cli-anything-grammarly
```

## Command Reference

| Group | Command | Description |
|-------|---------|-------------|
| `auth` | `doctor`, `login`, `status`, `logout` | Check runtime and manage persistent Grammarly login |
| `project` | `create`, `open`, `save`, `info`, `profiles` | Manage QA project files and thresholds |
| `doc` | `load`, `audit`, `show` | Normalize HTML/MD/TXT/PDF drafts and check SimplePlan criteria |
| `check` | `run`, `ai`, `plagiarism`, `grammar`, `record` | Run Grammarly Web checks, capture screenshot, evaluate `<10%` gate |
| `browser` | `inspect`, `selectors`, `screenshot` | Inspect live DOM controls and override selectors if UI changes |
| `export` | `presets`, `render` | Export `json`, `markdown`, `html`, or `summary` verification reports |
| `session` | `status`, `history`, `undo`, `redo`, `save` | Undo/redo mutations and save with exclusive file locking |

## Selector Overrides

If Grammarly updates UI labels on `app.grammarly.com`, run `cli-anything-grammarly --json browser inspect --screenshot inspect.png` and place custom prioritized CSS selectors in `~/.cli-anything-grammarly/selectors.json` (or `GRAMMARLY_SELECTORS_FILE`).

## Running Tests

```bash
CLI_ANYTHING_FORCE_INSTALLED=1 python3 -m pytest cli_anything/grammarly/tests/ -v -s
```

To also run the live authenticated Grammarly test (requires prior `auth login`):

```bash
GRAMMARLY_LIVE_E2E=1 CLI_ANYTHING_FORCE_INSTALLED=1 python3 -m pytest cli_anything/grammarly/tests/ -v -s
```
