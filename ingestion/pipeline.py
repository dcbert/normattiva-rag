"""Main ingestion pipeline orchestrator.

Current v1: Download a collection → extract AKN → parse → convert to Markdown + frontmatter.
Next versions: incremental DB upsert + vector embedding + delta detection.

Run example:
    python -m ingestion.pipeline --collection "Codici" --tipo V
"""

import argparse
import os
from pathlib import Path
from typing import Optional

from tqdm import tqdm

from .normattiva_client import NormattivaClient
from .akn_parser import parse_akn_file, convert_to_markdown_with_frontmatter
from .chunker import chunk_by_article


def run_collection_ingestion(
    collection_id: str,
    tipo: str = "V",
    output_dir: Optional[Path] = None,
    limit: Optional[int] = None   # For testing: process only N files
):
    """
    Full pipeline for one collection.
    """
    if output_dir is None:
        output_dir = Path(os.getenv("PROCESSED_DIR", "./data/processed"))

    client = NormattivaClient()

    # 1. Download
    zip_path = client.download_collection(collection_id, formato="AKN", tipo=tipo)

    # 2. Extract
    print("Extracting AKN XML files...")
    xml_files = client.extract_akn_files(zip_path)
    print(f"Found {len(xml_files)} XML files")

    if limit:
        xml_files = xml_files[:limit]

    processed_dir = output_dir / collection_id.replace(" ", "_")
    processed_dir.mkdir(parents=True, exist_ok=True)

    # 3. Parse + Convert
    print("Parsing and converting acts...")
    for xml_file in tqdm(xml_files, desc="Processing acts"):
        try:
            parsed = parse_akn_file(xml_file)

            # Generate nice filename from URN or title
            safe_name = (parsed.get("urn") or parsed.get("titolo") or xml_file.stem)
            safe_name = safe_name.replace("/", "_").replace(":", "_")[:150]

            md_path = processed_dir / f"{safe_name}.md"
            convert_to_markdown_with_frontmatter(parsed, md_path)

            # Optional: also generate chunks (for future vector phase)
            # chunks = chunk_by_article(parsed)
            # You can save chunks to JSONL here later

        except Exception as e:
            print(f"Error processing {xml_file.name}: {e}")
            continue

    print(f"\nDone! Processed files saved to: {processed_dir}")
    return processed_dir


def main():
    parser = argparse.ArgumentParser(description="Normattiva RAG Ingestion Pipeline")
    parser.add_argument("--collection", required=True, help="Collection ID or name (e.g. 'Codici', 'Decreti Legislativi')")
    parser.add_argument("--tipo", default="V", choices=["V", "O", "M"], help="V=vigente, O=originale, M=multivigente")
    parser.add_argument("--limit", type=int, default=None, help="Process only first N acts (for testing)")
    args = parser.parse_args()

    run_collection_ingestion(
        collection_id=args.collection,
        tipo=args.tipo,
        limit=args.limit
    )


if __name__ == "__main__":
    main()
