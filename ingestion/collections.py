"""Helpers for Normattiva predefined collections."""

from collections import defaultdict
from typing import Dict, List


def pick_formato_richiesta(codes: set[str]) -> str:
    """Prefer vigente (V), then originale (O), then multivigente (M)."""
    if "V" in codes:
        return "V"
    if "O" in codes:
        return "O"
    if "M" in codes:
        return "M"
    return "V"


def merge_collections_by_name(rows: List[Dict]) -> List[Dict]:
    """One entry per collection name with the best available formato."""
    by_name: Dict[str, List[Dict]] = defaultdict(list)
    for row in rows:
        nome = (row.get("nomeCollezione") or row.get("nome") or "").strip()
        if nome:
            by_name[nome].append(row)

    order: List[str] = []
    seen: set[str] = set()
    for row in rows:
        nome = (row.get("nomeCollezione") or row.get("nome") or "").strip()
        if nome and nome not in seen:
            seen.add(nome)
            order.append(nome)

    merged: List[Dict] = []
    for nome in order:
        group = by_name[nome]
        codes = {
            (r.get("formatoCollezione") or "").strip().upper()
            for r in group
        } & {"O", "M", "V"}
        chosen = pick_formato_richiesta(codes)
        pick = next(
            (
                r
                for r in group
                if (r.get("formatoCollezione") or "").strip().upper() == chosen
            ),
            group[0],
        )
        merged.append({
            "nomeCollezione": nome,
            "formatoCollezione": chosen,
            "numeroAtti": pick.get("numeroAtti"),
            "dataCreazione": pick.get("dataCreazione"),
        })
    return merged