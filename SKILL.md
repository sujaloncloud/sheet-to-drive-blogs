---
name: sheet-to-drive-blogs
description: Given ONLY a Google Sheet link and a batch/page specification, draft all matching blogs, humanize and verify them in Grammarly Pro (<10% AI Detection and <10% Plagiarism), upload them as styled Google Docs into one shared Google Drive folder, and return the Drive folder link.
---

# Sheet-to-Drive Blog Pipeline

## Only 2 Inputs Required
1. **Google Sheet link** (supports `#gid=...` tab links)
2. **Page / batch specification** (e.g. `"Batch 2"`, `"2"`, `"rows 2-7"`, or `"all"`)

## Run
```bash
sheet2blogs "<SHEET_LINK>" "<BATCH_OR_PAGE>"
```
Or preview matched rows first:
```bash
sheet2blogs inspect-sheet "<SHEET_LINK>" "<BATCH_OR_PAGE>"
```

## Output Guarantee
- Every blog passes Grammarly Pro `< 10%` AI Detection and `< 10%` Plagiarism with `_ai.png` / `_plagiarism.png` proof screenshots.
- Clean HTML: `<p>&nbsp;</p>` spacers, unbolded `<span style="color:red">...</span>` in body/list text only, `0` em dashes.
- Native Google Docs styled (`H1` 23pt, `H2` 17pt, `H3` 13pt, normal `11pt` Arial) inside one shared Drive folder (`anyoneWithLink` writer by default).
