"""Main ingestion pipeline orchestrator.

Saves processed acts as Markdown + YAML frontmatter files in the filesystem.
Location: data/processed/<collection>/
"""

import argparse
import os
from pathlib import Path
from typing import Optional

from tqdm import tqdm

from .normattiva_client import NormattivaClient
from .akn_parser import parse_akn_file, convert_to_markdown_with_frontmatter


PROCESSED_DIR = Path(os.getenv("PROCESSED_DIR", "./data/processed"))


def run_collection_ingestion(
    collection_id: str,
    tipo: str = "V",
    limit: Optional[int] = None
):
    """
    Download a collection, parse AKN, and save as Markdown files.
    """
    client = NormattivaClient()

    print(f"Starting ingestion for collection: {collection_id} (tipo={tipo})")

    # 1. Download ZIP
    zip_path = client.download_collection(collection_id, formato="AKN", tipo=tipo)

    # 2. Extract XML files
    print("Extracting AKN files...")
    xml_files = client.extract_akn_files(zip_path)
    print(f"Found {len(xml_files)} acts")

    if limit:
        xml_files = xml_files[:limit]
        print(f"Limiting to first {limit} acts for testing")

    # 3. Create output directory
    collection_folder = collection_id.replace(" ", "_").replace("/", "_")
    output_dir = PROCESSED_DIR / collection_folder
    output_dir.mkdir(parents=True, exist_ok=True)

    processed_count = 0

    for xml_file in tqdm(xml_files, desc="Processing acts"):
        try:
            parsed = parse_akn_file(xml_file)

            # Create safe filename from URN or title
            urn = parsed.get("urn") or "unknown"
            safe_name = urn.replace(":", "_").replace("/", "_")[:180]

            md_path = output_dir / f"{safe_name}.md"

            convert_to_markdown_with_frontmatter(parsed, md_path)
            processed_count += 1

        except Exception as e:
            print(f"\nError processing {xml_file.name}: {e}")
            continue

    print(f"\n✓ Ingestion complete. {processed_count} acts saved to: {output_dir}")
    return output_dir


def main():
    parser = argparse.ArgumentParser(description="Normattiva RAG Filesystem Ingestion")
    parser.add_argument("--collection", required=True, help="Collection name (e.g. 'Codici', 'Decreti Legislativi')")
    parser.add_argument("--tipo", default="V", choices=["V", "O", "M"])
    parser.add_argument("--limit", type=int, default=None, help="Process only first N acts (testing)")
    args = parser.parse_args()

    run_collection_ingestion(
        collection_id=args.collection,
        tipo=args.tipo,
        limit=args.limit
    )


if __name__ == "__main__":
    main()
