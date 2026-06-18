"""Recover acts whose AKN XML is truncated at 1MB inside Normattiva ZIP exports."""

from __future__ import annotations

import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from tqdm import tqdm

from .akn_parser import convert_to_markdown_with_frontmatter, parse_akn_bytes
from .normattiva_client import NormattivaClient
from .paths import act_output_path, unique_path
from .truncated_fallback import (
    ZIP_XML_TRUNCATION_BYTES,
    extract_act_identifiers,
    extract_urn_from_raw,
    is_truncated_parse_error,
    is_zip_xml_truncated,
    parse_dettaglio_atto,
)


@dataclass(frozen=True)
class TruncatedAct:
    member_name: str
    raw_xml: bytes
    codice_redazionale: str
    data_gu: str
    source_label: str


@dataclass
class RecoveryResult:
    processed: int = 0
    skipped: int = 0
    errors: int = 0
    recovered: List[Tuple[Dict, Path]] = None  # type: ignore[assignment]
    error_messages: List[str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.recovered is None:
            self.recovered = []
        if self.error_messages is None:
            self.error_messages = []


def worker_count() -> int:
    raw = os.getenv("TRUNCATED_FALLBACK_WORKERS", "4")
    try:
        return max(1, min(int(raw), 16))
    except ValueError:
        return 4


def is_truncated_payload(raw: bytes, parsed: Dict) -> bool:
    return is_zip_xml_truncated(raw) or is_truncated_parse_error(parsed.get("error"))


def truncated_act_from_member(
    member_name: str,
    raw_xml: bytes,
    *,
    zip_path: Path,
) -> Optional[TruncatedAct]:
    if len(raw_xml) != ZIP_XML_TRUNCATION_BYTES:
        return None
    parsed = parse_akn_bytes(raw_xml, member_name)
    if not is_truncated_payload(raw_xml, parsed):
        return None
    ids = extract_act_identifiers(member_name, raw_xml)
    if not ids:
        return None
    return TruncatedAct(
        member_name=member_name,
        raw_xml=raw_xml,
        codice_redazionale=ids["codice_redazionale"],
        data_gu=ids["data_gu"],
        source_label=f"{zip_path.name}:{member_name}",
    )


def _recover_one(
    act: TruncatedAct,
    *,
    collection_id: str,
    collection_dir: Path,
    tipo: str,
    skip_existing: bool,
) -> Tuple[str, Optional[Dict], Optional[Path], Optional[str]]:
    client = NormattivaClient()
    try:
        atto = client.fetch_dettaglio_atto(
            act.codice_redazionale,
            act.data_gu,
            formato_richiesta=tipo,
        )
        parsed = parse_dettaglio_atto(
            atto,
            f"{act.source_label}#api",
            urn=extract_urn_from_raw(act.raw_xml),
        )
    except Exception as exc:
        return "error", None, None, f"{act.member_name}: {exc}"

    md_path = unique_path(act_output_path(collection_dir, parsed))
    if skip_existing and md_path.exists():
        return "skipped", parsed, md_path, None

    try:
        convert_to_markdown_with_frontmatter(
            parsed,
            md_path,
            collection=collection_id,
            formato_richiesta=tipo,
        )
    except Exception as exc:
        return "error", None, None, f"{act.member_name}: {exc}"

    return "processed", parsed, md_path, None


def recover_truncated_acts(
    acts: List[TruncatedAct],
    *,
    collection_id: str,
    collection_dir: Path,
    tipo: str,
    skip_existing: bool = True,
    workers: Optional[int] = None,
    on_error: Optional[Callable[[str], None]] = None,
) -> RecoveryResult:
    """Recover truncated acts in parallel via Normattiva dettaglio-atto API."""
    result = RecoveryResult()
    if not acts:
        return result

    pool_size = workers or worker_count()
    print(
        f"Recovering {len(acts):,} truncated acts via Normattiva API "
        f"({pool_size} workers; cache: data/cache/atto_detail/)..."
    )
    t0 = time.perf_counter()

    with ThreadPoolExecutor(max_workers=pool_size) as pool:
        futures = [
            pool.submit(
                _recover_one,
                act,
                collection_id=collection_id,
                collection_dir=collection_dir,
                tipo=tipo,
                skip_existing=skip_existing,
            )
            for act in acts
        ]
        with tqdm(total=len(futures), desc="API recovery", unit="act") as bar:
            for future in as_completed(futures):
                status, parsed, md_path, err = future.result()
                if status == "processed" and parsed is not None and md_path is not None:
                    result.processed += 1
                    result.recovered.append((parsed, md_path))
                elif status == "skipped" and parsed is not None and md_path is not None:
                    result.skipped += 1
                    result.recovered.append((parsed, md_path))
                else:
                    result.errors += 1
                    if err:
                        result.error_messages.append(err)
                        if on_error:
                            on_error(err)
                bar.update(1)

    elapsed = time.perf_counter() - t0
    rate = len(acts) / elapsed if elapsed > 0 else 0.0
    print(
        f"API recovery done: {result.processed:,} new, {result.skipped:,} skipped, "
        f"{result.errors:,} errors in {elapsed / 60:.1f} min ({rate:.1f} acts/s)"
    )
    return result