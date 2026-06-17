"""Fix or remove markdown files with __N suffixes from failed reorganize runs."""

import argparse
import os
import re
from pathlib import Path

PROCESSED_DIR = Path(os.getenv("PROCESSED_DIR", "./data/processed"))
_SUFFIX_RE = re.compile(r"__(\d+)(\.md)$")


def cleanup_duplicates(*, dry_run: bool = False) -> tuple[int, int]:
    renamed = 0
    removed = 0

    for path in sorted(PROCESSED_DIR.rglob("*.md")):
        match = _SUFFIX_RE.search(path.name)
        if not match:
            continue

        canonical = path.parent / f"{path.name[:match.start()]}.md"
        if canonical.exists():
            if dry_run:
                print(f"would remove duplicate: {path}")
            else:
                path.unlink()
            removed += 1
        else:
            if dry_run:
                print(f"would rename: {path} -> {canonical.name}")
            else:
                path.rename(canonical)
            renamed += 1

    return renamed, removed


def main():
    parser = argparse.ArgumentParser(description="Fix __N suffix markdown files")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    renamed, removed = cleanup_duplicates(dry_run=args.dry_run)
    label = "Would fix" if args.dry_run else "Fixed"
    print(f"{label}: {renamed} renamed, {removed} duplicate(s) removed.")


if __name__ == "__main__":
    main()