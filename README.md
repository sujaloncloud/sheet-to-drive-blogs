# sheet-to-drive-blogs

Share a **Google Sheet link** and specify a **batch** — get back a **Google Drive folder link** containing formatted, Grammarly Pro humanized & verified (`< 10%` AI Detection, `< 10%` Plagiarism) native Google Docs.

## What It Does

1. **Reads your Google Sheet** (`gdrive` CLI or public CSV export) and filters topics, subtopics, and target keywords by `--batch` (handles merged/forward-filled `Batch` cells).
2. **Drafts SEO-structured blogs** (Gemini or OpenAI) following SimplePlan Media rules:
   - 70–100 word intro answering the title directly
   - Key Takeaways + 6 H2 sections + Conclusion + 5–7 FAQs
   - Active voice, zero em dashes (`—`), zero `"not just X, it's Y"` constructions
3. **Humanizes & Verifies in Grammarly Pro** (via bundled `grammarly_harness` Playwright automation):
   - Runs **The Humanizer** in balanced chunks on `coda.grammarly.com`
   - Runs **AI Detector** (`< 10%`) and **Plagiarism Checker** (`< 10%`)
   - Saves `_ai.png` / `_plagiarism.png` screenshots and Markdown QA reports
4. **Formats Clean HTML & Publishes to Google Drive**:
   - Wraps keywords in `<span style="color:red">...</span>` in body/list text only (never inside headings or `<b>`)
   - Uses `<p>&nbsp;</p>` spacers
   - Uploads native Google Docs into one Drive folder with `H1` 23pt, `H2` 17pt, `H3` 13pt, and normal `11pt` Arial styling
   - Optionally grants editor (`anyoneWithLink`) access and prints the Drive folder URL

## Quickstart

```bash
git clone <YOUR_GITHUB_REPO_URL>
cd sheet-to-drive-blogs
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
playwright install chromium
```

### 1. One-time Auth Setup
- **LLM key:** Copy `.env.example` to `.env` and set `GEMINI_API_KEY` (or `OPENAI_API_KEY`).
- **Grammarly Pro:** Sign in once to the dedicated Playwright profile:
  ```bash
  PYTHONPATH=grammarly_harness python3 -m cli_anything.grammarly.grammarly_cli auth login --manual
  ```
- **Google Drive & Docs:** Ensure `gdrive` and `gdocs` CLIs are authenticated (`gdrive readonly quota`).

### 2. Run a Batch

```bash
sheet2blogs run \
  --sheet "https://docs.google.com/spreadsheets/d/YOUR_SHEET_ID/edit" \
  --batch "Batch 2" \
  --brand configs/orbe.example.yaml \
  --share writer
```

Preview a sheet batch without generating anything:

```bash
sheet2blogs inspect-sheet \
  --sheet "https://docs.google.com/spreadsheets/d/YOUR_SHEET_ID/edit" \
  --batch "Batch 2"
```

## Using With an AI Agent

Drop this repo into your workspace or point your agent at [SKILL.md](SKILL.md). A user only has to give:
- the Google Sheet link
- the batch name/number (e.g. `Batch 3`)

and the agent executes `sheet2blogs` / `grammarly_harness` end-to-end and returns the shared Google Drive folder URL.
