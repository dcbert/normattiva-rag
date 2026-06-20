"""Filesystem layout helpers for processed legislation.

Layout:
  <collection>/acts/<emettitore>/<tipo>/<year>/<date>_n<numero>.md

Examples:
  Codici/acts/stato/decreto_legislativo/2016/2016-04-18_n50.md
  .../acts/ministero/agricoltura_e_foreste/decreto/1987/1987-03-17_n229.md
"""

import hashlib
import re
from pathlib import Path
from typing import Dict, List, Optional


def collection_slug(name: str) -> str:
    """Stable folder name for a Normattiva collection."""
    slug = (name or "").strip()
    slug = re.sub(r'[\\/:*?"<>|]', "", slug)
    slug = slug.replace(" ", "_")
    slug = re.sub(r"_+", "_", slug).strip("_")
    return slug or "collezione"


def tipo_slug(tipo: Optional[str]) -> str:
    slug = (tipo or "unknown").strip().lower()
    slug = slug.replace("-", "_").replace(" ", "_")
    slug = re.sub(r"_+", "_", slug)
    return slug or "unknown"


def emettitore_parts(urn: Optional[str]) -> List[str]:
    """Split URN issuer into path segments (stato | ministero/<name> | ...)."""
    match = re.match(r"urn:nir:([^:]+):", urn or "")
    if not match:
        return ["unknown"]

    emettitore = match.group(1)
    if emettitore == "stato":
        return ["stato"]
    if "." in emettitore:
        prefix, rest = emettitore.split(".", 1)
        return [prefix, rest.replace(".", "_")]
    return [emettitore]


def emettitore_label(urn: Optional[str]) -> str:
    parts = emettitore_parts(urn)
    if len(parts) == 1:
        return parts[0]
    return f"{parts[0]}.{parts[1].replace('_', '.')}"


def act_year(data_emanazione: Optional[str]) -> str:
    if data_emanazione and len(data_emanazione) >= 4:
        return data_emanazione[:4]
    return "unknown"


def act_filename(
    *,
    data_emanazione: Optional[str],
    numero: Optional[str],
    codice_redazionale: Optional[str],
    urn: Optional[str],
) -> str:
    date = (data_emanazione or "unknown-date").strip()
    numero = str(numero).strip() if numero is not None else ""

    if numero:
        stem = f"{date}_n{numero}"
    elif codice_redazionale:
        stem = f"{date}_{codice_redazionale}"
    elif urn:
        stem = urn_to_filename(urn)
    else:
        stem = "unknown"

    return f"{stem}.md"


def act_output_path(collection_dir: Path, metadata: Dict) -> Path:
    """Compute the canonical markdown path for an act."""
    urn = metadata.get("urn")
    parts = (
        emettitore_parts(urn)
        + [tipo_slug(metadata.get("tipo"))]
        + [act_year(metadata.get("data_emanazione"))]
    )
    filename = act_filename(
        data_emanazione=metadata.get("data_emanazione"),
        numero=metadata.get("numero"),
        codice_redazionale=metadata.get("codice_redazionale"),
        urn=urn,
    )
    return collection_dir / "acts" / Path(*parts) / filename


def act_path_from_frontmatter(collection_dir: Path, frontmatter: Dict) -> Path:
    """Same as act_output_path but accepts saved frontmatter keys."""
    return act_output_path(collection_dir, frontmatter)


def urn_to_filename(urn: str, max_stem: int = 180) -> str:
    stem = (urn or "").strip()
    stem = stem.replace(":", "_").replace("/", "_").replace(";", "_").replace("#", "_")
    stem = re.sub(r"[^\w.\-]+", "_", stem)
    stem = re.sub(r"_+", "_", stem).strip("._")
    if not stem:
        return "unknown"
    if len(stem.encode("utf-8")) <= max_stem:
        return stem
    digest = hashlib.sha256(urn.encode("utf-8")).hexdigest()[:12]
    budget = max_stem - len(digest) - 1
    return f"{stem[:budget]}_{digest}"


def resolve_act_path(path: Path, *, overwrite: bool = False) -> Path:
    """Return output path; overwrite canonical file when requested."""
    if overwrite or not path.exists():
        return path
    return unique_path(path)


def unique_path(path: Path) -> Path:
    """Avoid collisions by appending a numeric suffix before the extension."""
    if not path.exists():
        return path
    stem = path.stem
    suffix = path.suffix
    parent = path.parent
    n = 2
    while True:
        candidate = parent / f"{stem}__{n}{suffix}"
        if not candidate.exists():
            return candidate
        n += 1