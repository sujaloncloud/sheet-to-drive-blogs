---
name: sheet-to-drive-blogs
description: Given a Google Sheet URL and a batch name/number, draft all blogs in that batch, humanize and verify them in Grammarly Pro (<10% AI Detection and <10% Plagiarism), upload them as styled Google Docs into one Google Drive folder, grant edit access if requested, and return the Drive folder URL.
---

# Sheet-to-Drive Blog Pipeline Skill

## Inputs Required From User
1. **Google Sheet link or ID** containing columns like `Batch`, `Topic`, `Subtopics`, `Keywords`.
2. **Batch identifier** (e.g. `Batch 2`, `3`).
3. Optional: brand/product YAML file (see `configs/orbe.example.yaml`), target Drive folder permissions (`writer`/`reader`/`none`).

## Execution Steps
1. Preview topics cleanly:
   ```bash
   sheet2blogs inspect-sheet --sheet "<SHEET_URL>" --batch "<BATCH>"
   ```
2. Run the full pipeline:
   ```bash
   sheet2blogs run --sheet "<SHEET_URL>" --batch "<BATCH>" --share writer
   ```
3. Verify `manifest.json` in `output/`:
   - Every blog has `gate_status == "PASS"` (`ai_pct < 10.0` and `plagiarism_pct < 10.0`).
   - Every blog has `_ai.png` and `_plagiarism.png` proof screenshots.
   - Return `drive_folder_url`, individual `doc_url` links, and AI/Plagiarism percentages to the user.

## Critical Guardrails
- Never manually rewrite Grammarly Humanizer prose inside passing sections; re-run Humanizer only on flagged sections if AI % >= 10%.
- Keep `<span style="color:red">...</span>` strictly inside `<p>` and `<li>`, never inside `<h1>`/`<h2>`/`<h3>` or `<b>`.
- Keep `0` em dashes (`—`) and `0` `"not just X, it's Y"` constructions.
- Pace Google Drive/Docs API calls (`>= 2s` apart with `65s` retry on `RATE_LIMIT_EXCEEDED`).
