"""Akoma Ntoso (AKN) XML parser for Normattiva acts."""

import base64
import binascii
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import yaml

from .chunker import ARTICLE_HEADING_RE, parse_articles_from_text
from .paths import act_year, emettitore_label, tipo_slug


AKN_NS = "http://docs.oasis-open.org/legaldocml/ns/akn/3.0"
NRDFA_NS = "http://www.normattiva.it/rdfa/"


def _q(ns: str, tag: str) -> str:
    return f"{{{ns}}}{tag}"


def _local(tag: str) -> str:
    return tag.split("}")[-1] if "}" in tag else tag


def _get_text(element: Optional[ET.Element]) -> str:
    if element is not None:
        text = "".join(element.itertext()).strip()
        if text:
            return text
        if element.text:
            return element.text.strip()
    return ""


def _find_first(root: ET.Element, local_name: str) -> Optional[ET.Element]:
    for el in root.iter():
        if _local(el.tag) == local_name:
            return el
    return None


def _find_all_local(root: ET.Element, local_name: str) -> List[ET.Element]:
    return [el for el in root.iter() if _local(el.tag) == local_name]


def _parse_tipo_from_akn_uri(uri: str) -> Optional[str]:
    if not uri:
        return None
    match = re.search(r"/act/([^/]+)/", uri)
    if not match:
        return None
    return match.group(1).replace("_", " ").upper()


def _parse_numero_from_akn_uri(uri: str) -> Optional[str]:
    if not uri:
        return None
    parts = [p for p in uri.strip("/").split("/") if p]
    if len(parts) >= 2 and re.fullmatch(r"\d+", parts[-1]):
        return parts[-1]
    return None


def _load_xml_bytes(raw: bytes) -> Tuple[bytes, Optional[str]]:
    """Decode Normattiva XML payload (plain or base64-encoded)."""
    stripped = raw.strip()
    if stripped.startswith(b"<?xml") or stripped.startswith(b"<"):
        return stripped, None

    try:
        decoded = base64.b64decode(stripped, validate=False)
    except (binascii.Error, ValueError):
        decoded = b""

    if decoded and (
        decoded.lstrip().startswith(b"<?xml") or decoded.lstrip().startswith(b"<")
    ):
        return decoded, "base64"

    return stripped, None


def _parse_akn_root(
    raw: bytes, source_file: str, xml_bytes: bytes, encoding: Optional[str]
) -> Dict:
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as e:
        if len(raw) == 1048576:
            return {
                "error": f"XML appears truncated at 1MB (source export limit): {e}",
                "source_file": source_file,
            }
        if encoding == "base64":
            return {
                "error": f"Base64-encoded XML could not be parsed: {e}",
                "source_file": source_file,
            }
        return {"error": f"XML parse error: {e}", "source_file": source_file}

    return _parse_akn_root_element(root, source_file)


def parse_akn_bytes(raw: bytes, source_file: str = "") -> Dict:
    """Parse AKN XML from raw bytes (plain or base64-encoded)."""
    xml_bytes, encoding = _load_xml_bytes(raw)
    result = _parse_akn_root(raw, source_file, xml_bytes, encoding)
    if "error" in result:
        return result
    return result


def parse_akn_file(xml_path: Path) -> Dict:
    """Parse a single Normattiva AKN XML file."""
    return parse_akn_bytes(xml_path.read_bytes(), str(xml_path))


def _extract_article_body_text(art_el: ET.Element) -> str:
    """Collect article body text from AKN paragraph and p elements."""
    paragraphs = [el for el in art_el if _local(el.tag) == "paragraph"]
    if not paragraphs:
        paragraphs = _find_all_local(art_el, "paragraph")

    parts: List[str] = []
    if paragraphs:
        for para in paragraphs:
            text = _get_text(para)
            if text:
                parts.append(text)
        return "\n\n".join(parts)

    for node in art_el.iter():
        if _local(node.tag) == "p":
            text = _get_text(node)
            if text:
                parts.append(text)
    return "\n\n".join(parts)


def _extract_articles_from_element(art_el: ET.Element) -> Optional[Dict]:
    num_el = _find_first(art_el, "num")
    heading_el = _find_first(art_el, "heading")
    article_num = _get_text(num_el)
    article_heading = _get_text(heading_el)
    article_text = _extract_article_body_text(art_el)
    if not article_num and not article_text:
        return None
    return {
        "num": article_num,
        "heading": article_heading,
        "text": article_text,
    }


def _extract_attachment_articles(act: ET.Element, root: ET.Element) -> List[Dict]:
    """Extract consolidated code articles stored in AKN attachments."""
    articles: List[Dict] = []
    seen_nums: set[str] = set()

    for att_el in _find_all_local(root, "attachment"):
        text = _get_text(att_el).strip()
        if not text or len(text) < 8:
            continue

        parsed_batch = parse_articles_from_text(text)
        if parsed_batch:
            for art in parsed_batch:
                key = (art.get("num") or "").strip().lower()
                if key and key in seen_nums:
                    continue
                if key:
                    seen_nums.add(key)
                articles.append(art)
            continue

        match = ARTICLE_HEADING_RE.match(text)
        if match:
            num = match.group(0).strip().rstrip(".")
            key = num.lower()
            if key in seen_nums:
                continue
            seen_nums.add(key)
            articles.append({
                "num": num,
                "heading": "",
                "text": text[match.end():].strip() or text,
            })

    return articles


def _should_use_attachment_articles(main_articles: List[Dict], root: ET.Element) -> bool:
    attachments = _find_all_local(root, "attachment")
    if len(attachments) < 10:
        return False
    if len(main_articles) <= 5:
        return True
    main_text_len = sum(len(a.get("text") or "") for a in main_articles)
    return main_text_len < 5_000 and len(attachments) > len(main_articles)


def _parse_akn_root_element(root: ET.Element, source_file: str) -> Dict:
    act = _find_first(root, "act") or root

    metadata: Dict = {
        "source_file": source_file,
        "urn": None,
        "codice_redazionale": None,
        "tipo": None,
        "numero": None,
        "data_emanazione": None,
        "titolo": None,
        "vigente": True,
        "gazzetta_ufficiale": None,
        "data_pubblicazione": None,
    }
    articles: List[Dict] = []

    identification = _find_first(act, "identification")
    if identification is not None:
        for alias in _find_all_local(identification, "FRBRalias"):
            name = (alias.get("name") or "").lower()
            value = alias.get("value") or ""
            if name == "urn:nir" and value:
                metadata["urn"] = value
            elif name == "eli" and value:
                parts = value.strip("/").split("/")
                for part in parts:
                    if re.fullmatch(r"\d{2}[A-Z]\d{5}", part):
                        metadata["codice_redazionale"] = part
                        break

        frbr_uri = _find_first(identification, "FRBRuri")
        if frbr_uri is not None:
            uri_value = frbr_uri.get("value") or ""
            metadata["tipo"] = metadata["tipo"] or _parse_tipo_from_akn_uri(uri_value)
            metadata["numero"] = metadata["numero"] or _parse_numero_from_akn_uri(uri_value)

        frbr_date = _find_first(identification, "FRBRdate")
        if frbr_date is not None:
            metadata["data_emanazione"] = frbr_date.get("date")

    for span in root.iter(_q(NRDFA_NS, "span")):
        prop = span.get("property") or ""
        if prop == "eli:title":
            title = span.get("content") or _get_text(span)
            title = title.strip().strip(".")
            title = re.sub(r"^\(+", "", title)
            title = re.sub(r"\)+", "", title)
            title = re.sub(r"\s*\([^)]*\)\s*$", "", title).strip(" .")
            if title:
                metadata["titolo"] = title
        elif prop == "eli:id_local" and not metadata["codice_redazionale"]:
            metadata["codice_redazionale"] = span.get("content") or _get_text(span)
        elif prop == "eli:type_document":
            resource = span.get("resource") or ""
            if "#" in resource:
                metadata["tipo"] = metadata["tipo"] or resource.split("#", 1)[1]

    publication = _find_first(act, "publication")
    if publication is not None:
        metadata["gazzetta_ufficiale"] = publication.get("number") or publication.get("name")
        metadata["data_pubblicazione"] = publication.get("date")

    title_el = act.find(f".//{_q(AKN_NS, 'preface')}/{_q(AKN_NS, 'docTitle')}")
    if title_el is None:
        title_el = _find_first(act, "docTitle") or _find_first(act, "title")
    if title_el is not None and not metadata["titolo"]:
        metadata["titolo"] = _get_text(title_el)

    article_elements = act.findall(f".//{_q(AKN_NS, 'article')}")
    if not article_elements:
        article_elements = _find_all_local(act, "article")

    for art_el in article_elements:
        parsed_art = _extract_articles_from_element(art_el)
        if parsed_art:
            articles.append(parsed_art)

    if _should_use_attachment_articles(articles, root):
        attachment_articles = _extract_attachment_articles(act, root)
        if attachment_articles:
            articles = attachment_articles
            metadata["parse_source"] = metadata.get("parse_source") or "akn_attachments"

    body_text = ""
    if not articles:
        for elem in act.iter():
            if _local(elem.tag) in ("p", "content"):
                txt = _get_text(elem)
                if len(txt) > 20:
                    body_text += txt + "\n\n"

    metadata["articles"] = articles
    metadata["body_text"] = body_text.strip()
    metadata["has_structured_articles"] = len(articles) > 0

    return metadata


def convert_to_markdown_with_frontmatter(
    parsed: Dict,
    output_path: Optional[Path] = None,
    *,
    collection: Optional[str] = None,
    formato_richiesta: Optional[str] = None,
) -> str:
    """Convert parsed act to Markdown + YAML frontmatter."""
    urn = parsed.get("urn")
    frontmatter = {
        "urn": urn,
        "codice_redazionale": parsed.get("codice_redazionale"),
        "collection": collection,
        "formato_richiesta": formato_richiesta,
        "emettitore": emettitore_label(urn),
        "tipo": parsed.get("tipo"),
        "tipo_slug": tipo_slug(parsed.get("tipo")),
        "numero": parsed.get("numero"),
        "data_emanazione": parsed.get("data_emanazione"),
        "year": act_year(parsed.get("data_emanazione")),
        "titolo": parsed.get("titolo"),
        "vigente": parsed.get("vigente", True),
        "gazzetta_ufficiale": parsed.get("gazzetta_ufficiale"),
        "data_pubblicazione": parsed.get("data_pubblicazione"),
        "source": "dati.normattiva.it / Normattiva (CC-BY 4.0)",
        "parse_source": parsed.get("parse_source"),
    }
    frontmatter = {k: v for k, v in frontmatter.items() if v is not None}

    title = parsed.get("titolo") or parsed.get("urn") or "Untitled Legislative Act"
    md_lines = [
        "---",
        yaml.dump(frontmatter, allow_unicode=True, sort_keys=False).strip(),
        "---",
        "",
        f"# {title}",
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