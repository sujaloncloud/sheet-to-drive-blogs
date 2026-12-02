# sheet-to-drive-blogs

Pass **only two inputs** — a **Google Sheet link** and a **batch / page specification** — and get back a shared **Google Drive folder link** containing all blogs drafted, humanized in Grammarly Pro (`< 10%` AI Detection & Plagiarism), formatted, and styled as native Google Docs.

## Minimal Usage (2 Inputs Only)

```bash
sheet2blogs "https://docs.google.com/spreadsheets/d/YOUR_SHEET_ID/edit" "Batch 2"
```

Or without installing globally:

```bash
python run.py "https://docs.google.com/spreadsheets/d/YOUR_SHEET_ID/edit" "Batch 2"
```

Or run `sheet2blogs` with no arguments and enter the 2 prompts interactively:
1. `Google Sheet link or ID` (supports tab `#gid=...` URLs too)
2. `Batch or page spec` — accepts a batch (`"Batch 2"`, `"2"`), a row range (`"rows 2-7"`), or `"all"` for the whole sheet/tab

## Output

Prints the shared **Google Drive folder link** (with editor access enabled by default) plus every Google Doc link and its Grammarly AI % / Plagiarism %.

## Setup (One-Time)

```bash
git clone https://github.com/sujaloncloud/sheet-to-drive-blogs.git
cd sheet-to-drive-blogs
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]" && playwright install chromium
cp .env.example .env  # set GEMINI_API_KEY or OPENAI_API_KEY
```

Sign in once to Grammarly Pro and ensure `gdrive` / `gdocs` CLIs are connected:
```bash
PYTHONPATH=grammarly_harness python3 -m cli_anything.grammarly.grammarly_cli auth login --manual
```

## Optional Flags
- Preview topics first: `sheet2blogs inspect-sheet "<SHEET_LINK>" "Batch 2"`
- Add brand/product facts: `--brand configs/orbe.example.yaml`
- Change Drive sharing: `--share reader` or `--share none`

## Using With an AI Agent

Point your agent to [SKILL.md](SKILL.md) and give it just the **Sheet link** and **batch / page spec**.
