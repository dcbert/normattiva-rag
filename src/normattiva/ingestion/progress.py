"""Console progress and stage logging for the ingestion pipeline."""

from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Iterator, Optional

from tqdm import tqdm


_BAR = "{desc}: {percentage:3.0f}%|{bar}| {n_fmt}/{total_fmt} [{elapsed}<{remaining}, {rate_fmt}]{postfix}"
_nested_progress = False


def set_nested_progress(enabled: bool) -> None:
    """Route log lines through tqdm.write so nested bars do not overlap."""
    global _nested_progress
    _nested_progress = enabled


def emit(message: str) -> None:
    """Print a log line without breaking active tqdm bars."""
    if _nested_progress:
        tqdm.write(message)
    else:
        print(message)


_emit = emit  # backwards-compatible alias


def format_duration(seconds: float) -> str:
    if seconds < 1:
        return f"{seconds * 1000:.0f}ms"
    if seconds < 60:
        return f"{seconds:.1f}s"
    if seconds < 3600:
        mins = int(seconds // 60)
        secs = int(seconds % 60)
        return f"{mins}m {secs}s"
    hours = int(seconds // 3600)
    mins = int((seconds % 3600) // 60)
    return f"{hours}h {mins}m"


def format_count(n: int) -> str:
    return f"{n:,}"


def log_stage(step: int, total: int, message: str) -> None:
    emit(f"\n[{step}/{total}] {message}")


def log_info(message: str, *, indent: int = 1) -> None:
    emit(f"{'  ' * indent}{message}")


def log_done(message: str, elapsed: Optional[float] = None, *, indent: int = 1) -> None:
    suffix = f" ({format_duration(elapsed)})" if elapsed is not None else ""
    emit(f"{'  ' * indent}✓ {message}{suffix}")


def log_warn(message: str, *, indent: int = 1) -> None:
    emit(f"{'  ' * indent}⚠ {message}")


def act_bar(
    iterable=None,
    *,
    desc: str = "Acts",
    total: Optional[int] = None,
    unit: str = "act",
    leave: bool = True,
    indent: int = 1,
    position: Optional[int] = None,
    mininterval: float = 0.2,
):
    prefix = "  " * indent
    return tqdm(
        iterable if iterable is not None else [],
        total=total,
        desc=f"{prefix}{desc}",
        unit=unit,
        bar_format=_BAR,
        dynamic_ncols=True,
        leave=leave,
        position=position,
        mininterval=mininterval,
    )


def task_bar(
    iterable,
    *,
    desc: str,
    unit: str = "item",
    leave: bool = True,
    indent: int = 1,
    position: Optional[int] = None,
):
    prefix = "  " * indent
    return tqdm(
        iterable,
        desc=f"{prefix}{desc}",
        unit=unit,
        bar_format=_BAR,
        dynamic_ncols=True,
        leave=leave,
        position=position,
    )


def update_act_stats(
    bar: tqdm,
    *,
    new: int = 0,
    skipped: int = 0,
    errors: int = 0,
    truncated: int = 0,
) -> None:
    bar.set_postfix(
        new=format_count(new),
        skip=format_count(skipped),
        err=format_count(errors),
        trunc=format_count(truncated),
        refresh=False,
    )


@contextmanager
def timed_stage(step: int, total: int, message: str) -> Iterator[float]:
    """Log a pipeline stage header. Yields perf_counter start time for sub-timing."""
    log_stage(step, total, message)
    t0 = time.perf_counter()
    try:
        yield t0
    finally:
        pass