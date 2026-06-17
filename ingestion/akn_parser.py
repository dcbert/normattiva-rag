"""Akoma Ntoso (AKN) XML parser for Normattiva acts.

Starts simple (metadata + body text). Can be extended for full hierarchical parsing.
Inspired by italia-corpus-script but kept modular and documented.
"""

import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, Optional, List
import yaml


def parse_akn_file(xml_path: Path) -> Dict:
    """
    Parse a single AKN XML file and return structured dict.
    Returns metadata + plain text body (for now).
    """
    tree = ET.parse(xml_path)
    root = tree.getroot()

    # Akoma Ntoso namespace handling (common in Normattiva exports)
    ns = {'akn': 'http://docs.oasis-open.org/legaldocml/akn-core/v3.0/os'}

    # Try to find the main act element (act, bill, etc.)
    act = root.find('.//akn:act', ns) or root.find('.//act') or root

    metadata = {
        "source_file": str(xml_path),
        "urn": None,
        "tipo": None,
        "numero": None,
        "data": None,
        "titolo": None,
        "vigente": True,
    }

    # Extract identification / FRBRWork info (common pattern)
    identification = act.find('.//akn:identification', ns) or act.find('.//identification')
    if identification is not None:
        frbr_work = identification.find('.//akn:FRBRWork', ns) or identification.find('.//FRBRWork')
        if frbr_work is not None:
            this_uri = frbr_work.find('.//akn:FRBRthis', ns) or frbr_work.find('.//FRBRthis')
            if this_uri is not None:
                metadata["urn"] = this_uri.get("value")

            author = frbr_work.find('.//akn:FRBRauthor', ns) or frbr_work.find('.//FRBRauthor')
            if author is not None:
                metadata["tipo"] = author.get("as") or author.get("href", "").split("/")[-1]

    # Try common Normattiva metadata fields
    # Many exports put key info in <meta> or specific elements
    meta = act.find('.//akn:meta', ns) or act.find('.//meta')
    if meta is not None:
        # Look for publication or other identification
        pass  # Extend here with real examples

    # Extract title (very important)
    title_el = act.find('.//akn:title', ns) or act.find('.//title') or act.find('.//akn:heading', ns)
    if title_el is not None and title_el.text:
        metadata["titolo"] = title_el.text.strip()

    # Extract body text (simplified - gets all text content)
    body_text = ""
    for elem in act.iter():
        if elem.text and elem.text.strip():
            body_text += elem.text.strip() + "\n"

    metadata["body_text"] = body_text.strip()

    # TODO: Much richer parsing possible:
    # - Hierarchical structure (book, title, chapter, article, paragraph)
    # - Temporal data / lifecycle
    # - References and amendments
    # - Proper article extraction with numbers

    return metadata


def convert_to_markdown_with_frontmatter(parsed: Dict, output_path: Optional[Path] = None) -> str:
    """Convert parsed act to Markdown + YAML frontmatter (like italia-corpus)."""
    frontmatter = {
        "urn": parsed.get("urn"),
        "tipo": parsed.get("tipo"),
        "numero": parsed.get("numero"),
        "data": parsed.get("data"),
        "titolo": parsed.get("titolo"),
        "vigente": parsed.get("vigente", True),
        "source": "normattiva.it / dati.normattiva.it",
    }

    # Remove None values
    frontmatter = {k: v for k, v in frontmatter.items() if v is not None}

    md_content = f"""---
{yaml.dump(frontmatter, allow_unicode=True, sort_keys=False)}---

# {parsed.get('titolo', 'Untitled Act')}

{parsed.get('body_text', '')}
"""

    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(md_content, encoding="utf-8")

    return md_content


if __name__ == "__main__":
    # Quick test on a sample file (user can provide path)
    print("akn_parser ready. Use parse_akn_file(path) in pipeline.")
