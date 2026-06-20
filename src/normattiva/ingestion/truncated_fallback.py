"""Recover acts whose AKN XML is truncated at 1MB inside Normattiva ZIP exports."""

import re
from typing import Dict, List, Optional

from lxml import html as lxml_html

ZIP_XML_TRUNCATION_BYTES = 1_048_576


def is_zip_xml_truncated(raw: bytes) -> bool:
    return len(raw) == ZIP_XML_TRUNCATION_BYTES


def is_truncated_parse_error(error: Optional[str]) -> bool:
    return bool(error and "truncated at 1MB" in error)


def extract_act_identifiers(member_name: str, raw: Optional[bytes] = None) -> Optional[Dict[str, str]]:
    """Extract codice redazionale and G.U. date from ZIP member path or XML header."""
    match = re.search(r"(\d{4}-\d{2}-\d{2})_([^_]+)_", member_name)
    if match:
        return {
            "data_gu": match.group(1),
            "codice_redazionale": match.group(2),
        }

    if raw:
        head = raw[:500_000].decode("utf-8", errors="replace")
        eli = re.search(r"eli/id/\d{4}/\d{2}/\d{2}/([^/]+)/", head)
        if eli:
            date_match = re.search(r"eli/id/(\d{4})/(\d{2})/(\d{2})/", head)
            if date_match:
                y, m, d = date_match.groups()
                return {
                    "data_gu": f"{y}-{m}-{d}",
                    "codice_redazionale": eli.group(1),
                }
    return None


def extract_urn_from_raw(raw: bytes) -> Optional[str]:
    head = raw[:500_000].decode("utf-8", errors="replace")
    match = re.search(r'name="urn:nir"[^>]*value="([^"]+)"', head)
    if match:
        return match.group(1)
    match = re.search(r'value="(urn:nir:[^"]+)"', head)
    return match.group(1) if match else None


def _clean_text(text: str) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text


def _html_to_text(element) -> str:
    parts: List[str] = []
    if element.text and element.text.strip():
        parts.append(element.text.strip())
    for child in element.iterchildren():
        if child.tag == "br":
            parts.append("\n")
        else:
            chunk = _html_to_text(child)
            if chunk:
                parts.append(chunk)
        if child.tail and child.tail.strip():
            parts.append(child.tail.strip())
    return _clean_text(" ".join(parts))


def parse_dettaglio_atto(atto: Dict, source_file: str, *, urn: Optional[str] = None) -> Dict:
    """Convert Normattiva dettaglio-atto HTML payload to the standard parsed-act dict."""
    html_content = atto.get("articoloHtml") or ""
    root = lxml_html.fromstring(f"<div>{html_content}</div>")

    articles: List[Dict] = []
    article_heads = root.xpath('.//h2[contains(@class, "article-num-akn")]')
    if article_heads:
        for head in article_heads:
            article_id = head.get("id") or ""
            num = head.text_content().strip()
            chunks: List[str] = []
            sibling = head.getnext()
            while sibling is not None and sibling.tag != "h2":
                text = _html_to_text(sibling)
                if text:
                    chunks.append(text)
                sibling = sibling.getnext()
            article_text = "\n\n".join(chunks).strip()
            if num or article_text:
                articles.append({
                    "num": num or article_id,
                    "heading": "",
                    "text": article_text,
                })
    else:
        body = root.xpath('.//div[contains(@class, "bodyTesto")]')
        if body:
            text = _html_to_text(body[0])
            if text:
                articles.append({"num": "Testo", "heading": "", "text": text})

    anno = atto.get("annoProvvedimento")
    mese = atto.get("meseProvvedimento")
    giorno = atto.get("giornoProvvedimento")
    data_emanazione = None
    if anno and mese and giorno:
        data_emanazione = f"{int(anno):04d}-{int(mese):02d}-{int(giorno):02d}"

    codice = atto.get("codiceRedazionale") or atto.get("codice_redazionale")
    sotto = atto.get("sottoTitolo") or ""
    if not codice:
        codice_match = re.search(r"\((\d{2,3}[A-Z]?\d{3,6}R?)\)", sotto)
        if codice_match:
            codice = codice_match.group(1)
    if isinstance(codice, str) and re.fullmatch(r"\d{2}G\d{4}", codice.upper()):
        codice = f"0{codice.upper()}"

    metadata: Dict = {
        "source_file": source_file,
        "parse_source": "api_html",
        "urn": urn,
        "codice_redazionale": codice,
        "tipo": atto.get("tipoProvvedimentoDescrizione"),
        "numero": str(atto.get("numeroProvvedimento")) if atto.get("numeroProvvedimento") is not None else None,
        "data_emanazione": data_emanazione,
        "titolo": _clean_text(atto.get("titolo") or ""),
        "vigente": True,
        "gazzetta_ufficiale": str(atto.get("numeroGU")) if atto.get("numeroGU") is not None else None,
        "data_pubblicazione": None,
        "articles": articles,
        "body_text": "",
        "has_structured_articles": len(articles) > 0,
    }

    if atto.get("annoGU") and atto.get("meseGU") and atto.get("giornoGU"):
        metadata["data_pubblicazione"] = (
            f"{int(atto['annoGU']):04d}-{int(atto['meseGU']):02d}-{int(atto['giornoGU']):02d}"
        )

    if sotto and metadata["titolo"]:
        subtitle = _clean_text(sotto.split("(")[0])
        if subtitle and subtitle not in metadata["titolo"]:
            metadata["titolo"] = f"{metadata['titolo']} — {subtitle}"

    return metadata