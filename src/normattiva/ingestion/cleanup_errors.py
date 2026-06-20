"""Remove resolved entries from data/ingestion_errors.jsonl."""

import argparse
import json
from pathlib import Path


ERRORS_LOG = Path(__file__).resolve().parents[1] / "data" / "ingestion_errors.jsonl"


def main() -> None:
    parser = argparse.ArgumentParser(description="Filter ingestion error log")
    parser.add_argument("--collection", help="Drop errors for this collection only")
    parser.add_argument(
        "--drop-truncated",
        action="store_true",
        help="Drop 1MB truncation errors (after API fallback re-ingest)",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if not ERRORS_LOG.exists():
        print("No error log found.")
        return

    kept = []
    dropped = 0
    with ERRORS_LOG.open(encoding="utf-8") as f:
        for line in f:
            entry = json.loads(line)
            if args.collection and entry.get("collection") != args.collection:
                kept.append(entry)
                continue
            if args.drop_truncated and "truncated at 1MB" in entry.get("error", ""):
                dropped += 1
                continue
            if args.collection and not args.drop_truncated:
                dropped += 1
                continue
            kept.append(entry)

    print(f"Keeping {len(kept)}, dropping {dropped}")
    if args.dry_run:
        return

    ERRORS_LOG.write_text(
        "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in kept),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()