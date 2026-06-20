"""Legal reference resolution, amendments, and related norms."""

from .amendments import AmendmentRecord, extract_amendments_from_act
from .reference import resolve_legal_reference
from .related import get_related_norms

__all__ = [
    "AmendmentRecord",
    "extract_amendments_from_act",
    "get_related_norms",
    "resolve_legal_reference",
]