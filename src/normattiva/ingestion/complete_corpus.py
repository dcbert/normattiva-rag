"""End-to-end pipeline to build a complete, searchable Normattiva corpus.

Runs ingestion, reprocessing of consolidated codes, API backfills, cleanup,
and a full FTS rebuild. Designed as a single entry point for production setup.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from .build_search_index import build_search_index
from .cleanup_duplicates import cleanup_duplicates
from .fetch_missing_act import fetch_default_missing_acts
from .pipeline import (
    DATA_DIR,
    PROCESSED_DIR,
    run_all_collections,
    run_collection_ingestion,
)
from .progress import emit, format_duration
from .recover_truncated import recover_collection
from .strip_index_bodies import strip_collection_index


# Collections that must be re-parsed so consolidated codes and ZIP gaps are fixed.
DEFAULT_REPROCESS_COLLECTIONS = (
    "Codici",
    "DL e leggi di conversione",
)

# Optional second pass for 1 MB-truncated XML (can take hours on large collections).
DEFAULT_TRUNCATED_RECOVERY_COLLECTIONS = (
    "DPR",
    "Decreti Legislativi",
)


@dataclass
class PhaseResult:
    name: str
    ok: bool
    elapsed_s: float
    detail: str = ""


@dataclass
class CompleteCorpusReport:
    phases: List[PhaseResult] = field(default_factory=list)
    verification_ok: bool = False
    verification_notes: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(p.ok for p in self.phases) and self.verification_ok


def _run_phase(name: str, fn) -> PhaseResult:
    emit(f"\n{'=' * 72}")
    emit(f"Phase: {name}")
    emit(f"{'=' * 72}")
    t0 = time.perf_counter()
    try:
        detail = fn() or ""
        elapsed = time.perf_counter() - t0
        emit(f"✓ {name} ({format_duration(elapsed)})")
        return PhaseResult(name=name, ok=True, elapsed_s=elapsed, detail=str(detail))
    except Exception as exc:
        elapsed = time.perf_counter() - t0
        emit(f"✗ {name} failed: {exc}")
        return PhaseResult(name=name, ok=False, elapsed_s=elapsed, detail=str(exc))


def _verify_corpus(processed_dir: Path) -> tuple[bool, List[str]]:
    notes: List[str] = []
    ok = True

    manifest_path = processed_dir / "manifest.json"
    if not manifest_path.exists():
        ok = False
        notes.append("manifest.json missing")
        return ok, notes

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    total_acts = manifest.get("total_acts", 0)
    notes.append(f"manifest acts: {total_acts:,}")
    if total_acts <= 0:
        ok = False

    search_db = processed_dir / "search.db"
    if not search_db.exists():
        ok = False
        notes.append("search.db missing")
    else:
        notes.append(f"search.db size: {search_db.stat().st_size / (1024 * 1024):.1f} MB")

    cc_candidates = list(processed_dir.glob("Codici/acts/**/1942-03-16_n262.md"))
    if not cc_candidates:
        ok = False
        notes.append("Codice Civile markdown not found")
    else:
        cc_size = cc_candidates[0].stat().st_size
        notes.append(f"Codice Civile size: {cc_size:,} bytes")
        if cc_size < 100_000:
            ok = False
            notes.append("Codice Civile appears truncated (< 100 KB)")

    legge_220 = list(processed_dir.glob("**/2012-12-11_n220.md"))
    if legge_220:
        notes.append(f"Legge 220/2012: {legge_220[0].relative_to(processed_dir)}")
    else:
        ok = False
        notes.append("Legge 220/2012 not found (run fetch-missing phase)")

    codici_index = processed_dir / "Codici" / "index.json"
    if codici_index.exists():
        index = json.loads(codici_index.read_text(encoding="utf-8"))
        bodies = sum(1 for act in index.get("acts", []) if act.get("body"))
        notes.append(f"Codici index.json: {codici_index.stat().st_size:,} bytes, bodies embedded: {bodies}")
        if bodies:
            ok = False
            notes.append("Codici index.json still embeds body text (run strip-bodies)")

    try:
        from normattiva.core.retrieval.filesystem import search_filesystem

        hits = search_filesystem("Codice civile condominio", limit=3)
        if hits and "codice civile" in (hits[0].get("titolo") or "").lower():
            notes.append("smoke search: Codice Civile ranks first for condominium query")
        else:
            ok = False
            notes.append("smoke search: Codice Civile not top hit for condominium query")
    except Exception as exc:
        ok = False
        notes.append(f"smoke search failed: {exc}")

    return ok, notes


def complete_corpus(
    *,
    processed_dir: Path = PROCESSED_DIR,
    update_zips: bool = False,
    skip_ingest: bool = False,
    reprocess_collections: Optional[List[str]] = None,
    skip_reprocess: bool = False,
    fetch_missing: bool = True,
    strip_bodies: bool = True,
    cleanup_dupes: bool = True,
    build_index: bool = True,
    recover_truncated: bool = False,
    truncated_collections: Optional[List[str]] = None,
    ingest_limit: Optional[int] = None,
    exclude_collections: Optional[List[str]] = None,
    include_collections: Optional[List[str]] = None,
    verify: bool = True,
) -> CompleteCorpusReport:
    """Run the full corpus build pipeline."""
    processed_dir.mkdir(parents=True, exist_ok=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("PROCESSED_DIR", str(processed_dir))
    os.environ.setdefault("DATA_DIR", str(DATA_DIR))

    reprocess = list(reprocess_collections or DEFAULT_REPROCESS_COLLECTIONS)
    truncated_targets = list(truncated_collections or DEFAULT_TRUNCATED_RECOVERY_COLLECTIONS)
    report = CompleteCorpusReport()

    if not skip_ingest:
        def ingest_all() -> str:
            run_all_collections(
                limit=ingest_limit,
                skip_existing=True,
                exclude=exclude_collections,
                include=include_collections,
                update=update_zips,
            )
            return "all collections ingested (skip existing)"

        report.phases.append(_run_phase("Ingest all collections", ingest_all))

    if not skip_reprocess:
        def reprocess_priority() -> str:
            done = []
            logged_validation_warnings: set[str] = set()
            for collection in reprocess:
                run_collection_ingestion(
                    collection,
                    skip_existing=False,
                    update=update_zips,
                    logged_validation_warnings=logged_validation_warnings,
                )
                done.append(collection)
            return ", ".join(done)

        report.phases.append(_run_phase("Reprocess priority collections", reprocess_priority))

    if fetch_missing:
        def fetch_missing_acts() -> str:
            results = fetch_default_missing_acts(
                processed_dir=processed_dir,
                skip_existing=False,
            )
            return json.dumps(results, ensure_ascii=False)

        report.phases.append(_run_phase("Fetch missing acts (API)", fetch_missing_acts))

    if recover_truncated:
        def recover_all_truncated() -> str:
            summaries = []
            for collection in truncated_targets:
                result = recover_collection(
                    collection,
                    skip_existing=False,
                    update_zip=update_zips,
                )
                summaries.append(
                    f"{collection}: +{result.processed} new, {result.errors} errors"
                )
            return "; ".join(summaries)

        report.phases.append(_run_phase("Recover truncated XML (API)", recover_all_truncated))

    if strip_bodies:
        def strip_all_bodies() -> str:
            total = 0
            for collection_dir in sorted(processed_dir.iterdir()):
                if collection_dir.is_dir():
                    total += strip_collection_index(collection_dir)
            return f"stripped {total} embedded bodies"

        report.phases.append(_run_phase("Strip index.json bodies", strip_all_bodies))

    if cleanup_dupes:
        def cleanup() -> str:
            renamed, removed = cleanup_duplicates(dry_run=False)
            return f"{renamed} renamed, {removed} duplicates removed"

        report.phases.append(_run_phase("Cleanup duplicate markdown files", cleanup))

    if build_index:
        def rebuild_index() -> str:
            count = build_search_index(processed_dir=processed_dir)
            return f"{count:,} acts indexed"

        report.phases.append(_run_phase("Rebuild FTS search index", rebuild_index))

    if verify:
        emit(f"\n{'=' * 72}")
        emit("Verification")
        emit(f"{'=' * 72}")
        ok, notes = _verify_corpus(processed_dir)
        report.verification_ok = ok
        report.verification_notes = notes
        for line in notes:
            prefix = "✓" if ok else "•"
            emit(f"  {prefix} {line}")

    return report


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build a complete searchable Normattiva corpus (ingest + fixups + index)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Full corpus (skip existing acts, refresh Codici + missing laws, rebuild index)
  python -m ingestion.complete_corpus

  # Refresh ZIPs and re-download everything first
  python -m ingestion.complete_corpus --update

  # Only run fixups on an already-ingested tree (no --all ingest pass)
  python -m ingestion.complete_corpus --skip-ingest

  # Also recover 1MB-truncated acts (slow — hours on DPR)
  python -m ingestion.complete_corpus --recover-truncated

  # Quick path: priority collections + index only
  python -m ingestion.complete_corpus --skip-ingest --reprocess-only
        """,
    )
    parser.add_argument(
        "--processed-dir",
        default=os.getenv("PROCESSED_DIR", "./data/processed"),
        help="Output directory (default: PROCESSED_DIR or ./data/processed)",
    )
    parser.add_argument(
        "--update",
        action="store_true",
        help="Re-download collection ZIPs from Normattiva before ingesting",
    )
    parser.add_argument(
        "--skip-ingest",
        action="store_true",
        help="Skip the initial --all ingestion pass (fixups + index only)",
    )
    parser.add_argument(
        "--reprocess-only",
        action="store_true",
        help="Alias for --skip-ingest (reprocess priority collections + index)",
    )
    parser.add_argument(
        "--skip-reprocess",
        action="store_true",
        help="Do not force re-parse of Codici / DL e leggi di conversione",
    )
    parser.add_argument(
        "--reprocess",
        nargs="*",
        default=None,
        help="Collections to force re-parse (default: Codici, DL e leggi di conversione)",
    )
    parser.add_argument(
        "--no-fetch-missing",
        action="store_true",
        help="Skip API fetch for acts missing from bulk ZIP exports",
    )
    parser.add_argument(
        "--no-strip-bodies",
        action="store_true",
        help="Keep legacy embedded bodies inside index.json",
    )
    parser.add_argument(
        "--no-cleanup",
        action="store_true",
        help="Skip removal of duplicate __N markdown files",
    )
    parser.add_argument(
        "--no-build-index",
        action="store_true",
        help="Skip SQLite FTS rebuild",
    )
    parser.add_argument(
        "--recover-truncated",
        action="store_true",
        help="Recover 1MB-truncated ZIP members via API (slow)",
    )
    parser.add_argument(
        "--truncated-collection",
        nargs="*",
        default=None,
        help="Collections for truncated recovery (default: DPR, Decreti Legislativi)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Limit acts per collection during the initial --all ingest pass",
    )
    parser.add_argument(
        "--exclude",
        nargs="*",
        default=None,
        help="Extra collections to exclude from --all ingest (added to defaults)",
    )
    parser.add_argument(
        "--include",
        nargs="*",
        default=None,
        help="Re-include default-excluded historical/repealed collections",
    )
    parser.add_argument(
        "--no-verify",
        action="store_true",
        help="Skip post-run verification checks",
    )
    args = parser.parse_args()

    skip_ingest = args.skip_ingest or args.reprocess_only
    report = complete_corpus(
        processed_dir=Path(args.processed_dir),
        update_zips=args.update,
        skip_ingest=skip_ingest,
        reprocess_collections=args.reprocess,
        skip_reprocess=args.skip_reprocess,
        fetch_missing=not args.no_fetch_missing,
        strip_bodies=not args.no_strip_bodies,
        cleanup_dupes=not args.no_cleanup,
        build_index=not args.no_build_index,
        recover_truncated=args.recover_truncated,
        truncated_collections=args.truncated_collection,
        ingest_limit=args.limit,
        exclude_collections=args.exclude,
        include_collections=args.include,
        verify=not args.no_verify,
    )

    emit(f"\n{'=' * 72}")
    if report.ok:
        emit("✓ Corpus build complete — data is ready for MCP search")
    else:
        emit("✗ Corpus build finished with issues — review phases and verification above")
    emit(f"{'=' * 72}")

    failed = [p for p in report.phases if not p.ok]
    if failed:
        for phase in failed:
            emit(f"  failed phase: {phase.name} — {phase.detail}")
        sys.exit(1)
    if not report.verification_ok and not args.no_verify:
        sys.exit(2)


if __name__ == "__main__":
    main()