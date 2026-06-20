"""Package-wide paths and environment configuration."""

from __future__ import annotations

import os
from pathlib import Path

_PACKAGE_ROOT = Path(__file__).resolve().parent

RAW_DATA_DIR = Path(os.getenv("RAW_DATA_DIR", "./data/raw"))
PROCESSED_DIR = Path(os.getenv("PROCESSED_DIR", "./data/processed"))
DATA_DIR = Path(os.getenv("DATA_DIR", "./data"))
RESOURCES_DIR = Path(os.getenv("NORMATTIVA_RESOURCES_DIR", str(_PACKAGE_ROOT / "resources")))

MANIFEST_FILE = "manifest.json"
INDEX_FILE = "index.json"
SEARCH_DB_FILE = "search.db"