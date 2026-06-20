"""Recover acts whose AKN XML is truncated at 1MB inside Normattiva ZIP exports."""

from __future__ import annotations

import os
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from .akn_parser import convert_to_markdown_with_frontmatter, parse_akn_bytes
from .progress import act_bar, log_info, update_act_stats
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

ZIP_HEADER_PROBE_BYTES = 512_000
_thread_local = threading.local()


@dataclass(frozen=True)
class TruncatedAct:
    """Lightweight descriptor for a 1MB-truncated ZIP member (no raw XML stored)."""

    member_name: str
    codice_redazionale: str
    data_gu: str
    source_label: str
    urn_hint: Optional[str] = None


@dataclass
class RecoveryResult:
    processed: int = 0
    skipped: int = 0
    errors: int = 0
    recovered: List[Tuple[dict, Path]] = None  # type: ignore[assignment]
    newly_recovered: List[Tuple[dict, Path]] = None  # type: ignore[assignment]
    error_messages: List[str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.recovered is None:
            self.recovered = []
        if self.newly_recovered is None:
            self.newly_recovered = []
        if self.error_messages is None:
            self.error_messages = []


def worker_count() -> int:
    raw = os.getenv("TRUNCATED_FALLBACK_WORKERS", "2")
    try:
        return max(1, min(int(raw), 8))
    except ValueError:
        return 2


def recovery_batch_size() -> int:
    raw = os.getenv("TRUNCATED_RECOVERY_BATCH", "200")
    try:
        return max(25, min(int(raw), 1000))
    except ValueError:
        return 200


def _client() -> NormattivaClient:
    """Reuse one HTTP session per worker thread."""
    client = getattr(_thread_local, "client", None)
    if client is None:
        client = NormattivaClient()
        _thread_local.client = client
    return client


def is_truncated_payload(raw: bytes, parsed: dict) -> bool:
    return is_zip_xml_truncated(raw) or is_truncated_parse_error(parsed.get("error"))


def _make_truncated_act(
    member_name: str,
    *,
    zip_path: Path,
    codice_redazionale: str,
    data_gu: str,
    urn_hint: Optional[str] = None,
) -> TruncatedAct:
    return TruncatedAct(
        member_name=member_name,
        codice_redazionale=codice_redazionale,
        data_gu=data_gu,
        source_label=f"{zip_path.name}:{member_name}",
        urn_hint=urn_hint,
    )


def truncated_act_from_zip_member(
    member_name: str,
    *,
    zip_path: Path,
    file_size: int,
    zip_file: Optional[zipfile.ZipFile] = None,
) -> Optional[TruncatedAct]:
    """Detect a truncated act from ZIP metadata without reading the full 1MB payload."""
    if file_size != ZIP_XML_TRUNCATION_BYTES:
        return None

    ids = extract_act_identifiers(member_name)
    urn_hint: Optional[str] = None
    if not ids and zip_file is not None:
        with zip_file.open(member_name) as handle:
            head = handle.read(ZIP_HEADER_PROBE_BYTES)
        ids = extract_act_identifiers(member_name, head)
        urn_hint = extract_urn_from_raw(head) if head else None

    if not ids:
        return None

    return _make_truncated_act(
        member_name,
        zip_path=zip_path,
        codice_redazionale=ids["codice_redazionale"],
        data_gu=ids["data_gu"],
        urn_hint=urn_hint,
    )


def truncated_act_from_member(
    member_name: str,
    raw_xml: bytes,
    *,
    zip_path: Path,
) -> Optional[TruncatedAct]:
    """Build a truncated-act descriptor from an already-read ZIP payload."""
    if len(raw_xml) != ZIP_XML_TRUNCATION_BYTES:
        return None
    parsed = parse_akn_bytes(raw_xml, member_name)
    if not is_truncated_payload(raw_xml, parsed):
        return None
    ids = extract_act_identifiers(member_name, raw_xml)
    if not ids:
        return None
    head = raw_xml[:ZIP_HEADER_PROBE_BYTES]
    return _make_truncated_act(
        member_name,
        zip_path=zip_path,
        codice_redazionale=ids["codice_redazionale"],
        data_gu=ids["data_gu"],
        urn_hint=extract_urn_from_raw(head),
    )


def _recover_one(
    act: TruncatedAct,
    *,
    collection_id: str,
    collection_dir: Path,
    tipo: str,
    skip_existing: bool,
    max_retries: int = 6,
) -> Tuple[str, Optional[dict], Optional[Path], Optional[str]]:
    client = _client()
    try:
        atto = client.fetch_dettaglio_atto(
            act.codice_redazionale,
            act.data_gu,
            formato_richiesta=tipo,
            max_retries=max_retries,
        )
        parsed = parse_dettaglio_atto(
            atto,
            f"{act.source_label}#api",
            urn=act.urn_hint,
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


def _recover_batch(
    batch: List[TruncatedAct],
    *,
    collection_id: str,
    collection_dir: Path,
    tipo: str,
    skip_existing: bool,
    pool_size: int,
    on_error: Optional[Callable[[str, str], None]],
    max_retries: int = 6,
) -> Tuple[RecoveryResult, List[TruncatedAct]]:
    result = RecoveryResult()
    failed: List[TruncatedAct] = []
    with ThreadPoolExecutor(max_workers=pool_size) as pool:
        futures: Dict = {
            pool.submit(
                _recover_one,
                act,
                collection_id=collection_id,
                collection_dir=collection_dir,
                tipo=tipo,
                skip_existing=skip_existing,
                max_retries=max_retries,
            ): act
            for act in batch
        }
        for future in as_completed(futures):
            act = futures[future]
            status, parsed, md_path, err = future.result()
            if status == "processed" and parsed is not None and md_path is not None:
                result.processed += 1
                pair = (parsed, md_path)
                result.recovered.append(pair)
                result.newly_recovered.append(pair)
            elif status == "skipped" and parsed is not None and md_path is not None:
                result.skipped += 1
                result.recovered.append((parsed, md_path))
            else:
                result.errors += 1
                failed.append(act)
                if err:
                    result.error_messages.append(err)
                    if on_error:
                        on_error(act.member_name, err)
    return result, failed


def _merge_recovery(target: RecoveryResult, batch_result: RecoveryResult) -> None:
    target.processed += batch_result.processed
    target.skipped += batch_result.skipped
    target.errors += batch_result.errors
    target.recovered.extend(batch_result.recovered)
    target.newly_recovered.extend(batch_result.newly_recovered)
    target.error_messages.extend(batch_result.error_messages)


def recover_truncated_acts(
    acts: List[TruncatedAct],
    *,
    collection_id: str,
    collection_dir: Path,
    tipo: str,
    skip_existing: bool = True,
    workers: Optional[int] = None,
    on_error: Optional[Callable[[str, str], None]] = None,
    show_progress: bool = True,
    progress_position: Optional[int] = None,
) -> RecoveryResult:
    """Recover truncated acts in parallel via Normattiva dettaglio-atto API."""
    result = RecoveryResult()
    if not acts:
        return result

    pool_size = workers or worker_count()
    batch_size = recovery_batch_size()
    log_info(f"Using {pool_size} parallel workers (batch size {batch_size:,})", indent=1)

    bar = (
        act_bar(
            desc="API recovery",
            total=len(acts),
            leave=progress_position is None,
            position=progress_position,
        )
        if show_progress
        else None
    )
    failed_acts: List[TruncatedAct] = []
    try:
        for offset in range(0, len(acts), batch_size):
            batch = acts[offset : offset + batch_size]
            batch_result, batch_failed = _recover_batch(
                batch,
                collection_id=collection_id,
                collection_dir=collection_dir,
                tipo=tipo,
                skip_existing=skip_existing,
                pool_size=pool_size,
                on_error=on_error,
            )
            _merge_recovery(result, batch_result)
            failed_acts.extend(batch_failed)
            if bar is not None:
                bar.update(len(batch))
                update_act_stats(
                    bar,
                    new=result.processed,
                    skipped=result.skipped,
                    errors=result.errors,
                )
    finally:
        if bar is not None:
            bar.close()

    if failed_acts:
        retry_count = len(failed_acts)
        log_info(
            f"Retrying {retry_count:,} acts sequentially after transient API errors",
            indent=1,
        )
        result.errors -= retry_count
        for act in failed_acts:
            status, parsed, md_path, err = _recover_one(
                act,
                collection_id=collection_id,
                collection_dir=collection_dir,
                tipo=tipo,
                skip_existing=skip_existing,
                max_retries=8,
            )
            if status == "processed" and parsed is not None and md_path is not None:
                result.processed += 1
                pair = (parsed, md_path)
                result.recovered.append(pair)
                result.newly_recovered.append(pair)
            elif status == "skipped" and parsed is not None and md_path is not None:
                result.skipped += 1
                result.recovered.append((parsed, md_path))
            else:
                result.errors += 1
                if err:
                    result.error_messages.append(err)
                    if on_error:
                        on_error(act.member_name, err)
            time.sleep(float(os.getenv("NORMATTIVA_API_RETRY_INTERVAL", "0.5")))

    return result