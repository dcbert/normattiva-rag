"""Akoma Ntoso (AKN) XML parser for Normattiva acts.

Improved v2:
- Better namespace handling (common AKN 3.0 namespaces)
- Richer metadata extraction (FRBRWork/Expression, dates, publication info)
- Proper article-level structure extraction
- More robust and documented

Test locally by downloading one act and running parse_akn_file()
"""

import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional
import yaml
import re


# Common Akoma Ntoso namespaces used by Normattiva
AKN_NS = {
    'akn': 'http://docs.oasis-open.org/legaldocml/akn-core/v3.0/os',
    '': 'http://docs.oasis-open.org/legaldocml/akn-core/v3.0/os',  # default
}


def _get_text(element: Optional[ET.Element]) -> str:
    """Safely get text content from an element."""
    if element is not None and element.text:
        return element.text.strip()
    return ""


def _find_any(root: ET.Element, paths: List[str], ns: Dict = None) -> Optional[ET.Element]:
    """Try multiple XPath paths until one succeeds."""
    for path in paths:
        el = root.find(path, ns) if ns else root.find(path)
        if el is not None:
            return el
    return None


def parse_akn_file(xml_path: Path) -> Dict:
    """
    Parse a single Normattiva AKN XML file.
    Returns a rich dict with metadata + structured articles when possible.
    """
    try:
        tree = ET.parse(xml_path)
        root = tree.getroot()
    except ET.ParseError as e:
        return {"error": f"XML parse error: {e}", "source_file": str(xml_path)}

    # Register namespaces for easier searching
    for prefix, uri in AKN_NS.items():
        ET.register_namespace(prefix, uri)

    ns = AKN_NS

    # Root can be <akomantoso> containing <act>, <bill>, etc.
    act = root.find('.//akn:act', ns) or root.find('.//act') or root

    metadata = {
        "source_file": str(xml_path),
        "urn": None,
        "tipo": None,
        "numero": None,
        "data_emanazione": None,
        "titolo": None,
        "vigente": True,
        "gazzetta_ufficiale": None,
        "data_pubblicazione": None,
    }

    articles: List[Dict] = []

    # === 1. Identification / FRBR (most reliable source of URN and basic info) ===
    identification = _find_any(act, [
        './/akn:identification',
        './/identification',
        './/akn:FRBRWork',
        './/FRBRWork'
    ], ns)

    if identification is not None:
        # FRBRthis usually contains the canonical URN
        frbr_this = _find_any(identification, [
            './/akn:FRBRthis',
            './/FRBRthis',
            './/akn:FRBRuri',
            './/FRBRuri'
        ], ns)
        if frbr_this is not None:
            metadata["urn"] = frbr_this.get("value") or _get_text(frbr_this)

        # Author / type
        author = _find_any(identification, ['.//akn:FRBRauthor', './/FRBRauthor'], ns)
        if author is not None:
            metadata["tipo"] = author.get("as") or author.get("href", "").split("/")[-1].upper()

        # Date of the work
        frbr_date = _find_any(identification, ['.//akn:FRBRdate', './/FRBRdate'], ns)
        if frbr_date is not None:
            metadata["data_emanazione"] = frbr_date.get("date")

    # === 2. Publication info (Gazzetta Ufficiale) ===
    publication = _find_any(act, ['.//akn:publication', './/publication'], ns)
    if publication is not None:
        metadata["gazzetta_ufficiale"] = publication.get("name") or publication.get("showAs")
        metadata["data_pubblicazione"] = publication.get("date") or publication.get("showAs")

    # === 3. Title / Heading ===
    title_el = _find_any(act, [
        './/akn:title',
        './/title',
        './/akn:heading',
        './/heading',
        './/akn:preface//akn:p'
    ], ns)
    if title_el is not None:
        metadata["titolo"] = _get_text(title_el)

    # === 4. Extract structured articles (best case) ===
    article_elements = act.findall('.//akn:article', ns) or act.findall('.//article')

    for art_el in article_elements:
        num_el = _find_any(art_el, ['.//akn:num', './/num'], ns)
        heading_el = _find_any(art_el, ['.//akn:heading', './/heading'], ns)

        article_num = _get_text(num_el) if num_el is not None else ""
        article_heading = _get_text(heading_el) if heading_el is not None else ""

        # Get all text content inside the article
        article_text_parts = []
        for p in art_el.iter():
            if p.text and p.text.strip():
                article_text_parts.append(p.text.strip())

        article_text = "\n".join(article_text_parts)

        if article_num or article_text:
            articles.append({
                "num": article_num,
                "heading": article_heading,
                "text": article_text,
            })

    # === 5. Fallback body text if no structured articles found ===
    body_text = ""
    if not articles:
        # Get substantial text content
        for elem in act.iter():
            if elem.tag.endswith('p') or elem.tag.endswith('content'):
                txt = _get_text(elem)
                if len(txt) > 20:  # avoid tiny fragments
                    body_text += txt + "\n\n"

    metadata["articles"] = articles
    metadata["body_text"] = body_text.strip() if body_text else ""
    metadata["has_structured_articles"] = len(articles) > 0

    return metadata


def convert_to_markdown_with_frontmatter(parsed: Dict, output_path: Optional[Path] = None) -> str:
    """Convert parsed act to high-quality Markdown + YAML frontmatter."""
    frontmatter = {
        "urn": parsed.get("urn"),
        "tipo": parsed.get("tipo"),
        "numero": parsed.get("numero"),
        "data_emanazione": parsed.get("data_emanazione"),
        "titolo": parsed.get("titolo"),
        "vigente": parsed.get("vigente", True),
        "gazzetta_ufficiale": parsed.get("gazzetta_ufficiale"),
        "data_pubblicazione": parsed.get("data_pubblicazione"),
        "source": "dati.normattiva.it / Normattiva (CC-BY 4.0)",
    }
    frontmatter = {k: v for k, v in frontmatter.items() if v is not None}

    md_lines = [
        "---",
        yaml.dump(frontmatter, allow_unicode=True, sort_keys=False).strip(),
        "---",
        "",
        f"# {parsed.get('titolo', 'Untitled Legislative Act')}",
        "",
    ]

    if parsed.get("has_structured_articles") and parsed.get("articles"):
        for art in parsed["articles"]:
            heading = f"**{art['num']}**"
            if art.get("heading"):
                heading += f" — {art['heading']}"
            md_lines.append(heading)
            md_lines.append("")
            md_lines.append(art["text"])
            md_lines.append("")
    else:
        md_lines.append(parsed.get("body_text", ""))

    md_content = "\n".join(md_lines)

    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(md_content, encoding="utf-8")

    return md_content


if __name__ == "__main__":
    print("Improved akn_parser ready.")
    print("Usage: from ingestion.akn_parser import parse_akn_file, convert_to_markdown_with_frontmatter")
