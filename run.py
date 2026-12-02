#!/usr/bin/env python3
"""Zero-install runner: `python run.py "<SHEET_LINK>" "<BATCH_OR_PAGE>"`."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from sheet2blogs.cli import main

if __name__ == "__main__":
    main()
