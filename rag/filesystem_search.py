"""Filesystem-based search over saved Markdown + YAML frontmatter files."""

import json
import os
from glob import glob
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml


PROCESSED_DIR = Path(os.getenv("PROCESSED_DIR", "./data/processed"))
MANIFEST_FILE = "manifest.json"
INDEX_FILE = "index.json"


def _parse_frontmatter_and_content(file_path: Path) -> Dict[str, Any]:
    """Parse YAML frontmatter + Markdown content from a file."""
    try:
        content = file_path.read_text(encoding="utf-8")
        if content.startswith("---"):
            parts = content.split("---", 2)
            if len(parts) >= 3:
                frontmatter = yaml.safe_load(parts[1]) or {}
                body = parts[2].strip()
                return {**frontmatter, "body": body, "file_path": str(file_path)}
        return {"body": content, "file_path": str(file_path)}
    except Exception as e:
        return {"error": str(e), "file_path": str(file_path)}


def load_manifest() -> Dict[str, Any]:
    manifest_path = PROCESSED_DIR / MANIFEST_FILE
    if not manifest_path.exists():
        return {}
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def list_ingested_collections() -> List[Dict[str, Any]]:
    """Return collection metadata from manifest.json, with directory fallback."""
    manifest = load_manifest()
    collections = manifest.get("collections") or {}
    if collections:
        return [
            {
                "slug": slug,
                "display_name": meta.get("display_name", slug),
                "path": str(PROCESSED_DIR / slug),
                "act_count": meta.get("act_count", 0),
                "formato_richiesta": meta.get("formato_richiesta"),
                "index_file": str(PROCESSED_DIR / meta.get("index_file", f"{slug}/{INDEX_FILE}")),
            }
            for slug, meta in sorted(collections.items())
        ]

    if not PROCESSED_DIR.exists():
        return []

    results = []
    for entry in sorted(PROCESSED_DIR.iterdir()):
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        act_count = len(list(entry.rglob("*.md")))
        results.append({
            "slug": entry.name,
            "display_name": entry.name.replace("_", " "),
            "path": str(entry),
            "act_count": act_count,
            "formato_richiesta": None,
            "index_file": str(entry / INDEX_FILE),
        })
    return results


def load_collection_index(collection: str) -> Optional[Dict[str, Any]]:
    """Load index.json for a collection (by slug or display name)."""
    collection_lower = collection.lower()
    for meta in list_ingested_collections():
        if (
            meta["slug"].lower() == collection_lower
            or meta["display_name"].lower() == collection_lower
        ):
            index_path = Path(meta["index_file"])
            if index_path.exists():
                return json.loads(index_path.read_text(encoding="utf-8"))
    return None


def _collection_matches(parsed: Dict[str, Any], file_path: str, collection: str) -> bool:
    collection_lower = collection.lower()
    if (parsed.get("collection") or "").lower().find(collection_lower) >= 0:
        return True

    parts = Path(file_path).parts
    for part in parts:
        if collection_lower in part.lower().replace("_", " "):
            return True
    return False


def search_filesystem(
    query: str,
    limit: int = 10,
    vigente_only: bool = True,
    collection: Optional[str] = None,
    after_date: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Search over saved .md files in data/processed/."""
    results = []
    query_lower = query.lower()
    pattern = str(PROCESSED_DIR / "**" / "*.md")
    md_files = glob(pattern, recursive=True)

    for file_path in md_files:
        if file_path.endswith(f"/{INDEX_FILE}") or file_path.endswith(f"\\{INDEX_FILE}"):
            continue

        parsed = _parse_frontmatter_and_content(Path(file_path))
        if "error" in parsed:
            continue

        if vigente_only and not parsed.get("vigente", True):
            continue

        if collection and not _collection_matches(parsed, file_path, collection):
            continue

        if after_date:
            date = parsed.get("data_emanazione") or parsed.get("data")
            if date and date < after_date:
                continue

        title = (parsed.get("titolo") or "").lower()
        body = parsed.get("body", "").lower()
        urn = (parsed.get("urn") or "").lower()

        title_match = query_lower in title
        body_match = query_lower in body
        urn_match = query_lower in urn

        if not (title_match or body_match or urn_match):
            continue

        score = 0.0
        if title_match:
            score += 0.6
        if urn_match:
            score += 0.5
        if body_match:
            score += 0.4
        if query_lower == title:
            score += 0.3

        parts = Path(file_path).parts
        collection_guess = parsed.get("collection")
        if not collection_guess:
            for i, part in enumerate(parts):
                if part == "acts" and i > 0:
                    collection_guess = parts[i - 1].replace("_", " ")
                    break

        results.append({
            "file_path": parsed["file_path"],
            "urn": parsed.get("urn"),
            "titolo": parsed.get("titolo"),
            "tipo": parsed.get("tipo"),
            "emettitore": parsed.get("emettitore"),
            "year": parsed.get("year"),
            "numero": parsed.get("numero"),
            "data": parsed.get("data_emanazione") or parsed.get("data"),
            "vigente": parsed.get("vigente", True),
            "collection": collection_guess,
            "score": round(score, 3),
            "snippet": (parsed.get("body", "")[:300] + "...") if parsed.get("body") else "",
        })

    results.sort(key=lambda x: x["score"], reverse=True)
    return results[:limit]


def get_file_by_urn(urn: str) -> Optional[Dict[str, Any]]:
    """Find and return a full document by its URN."""
    pattern = str(PROCESSED_DIR / "**" / "*.md")
    for file_path in glob(pattern, recursive=True):
        if INDEX_FILE in file_path:
            continue
        parsed = _parse_frontmatter_and_content(Path(file_path))
        if parsed.get("urn") == urn:
            return parsed
    return None