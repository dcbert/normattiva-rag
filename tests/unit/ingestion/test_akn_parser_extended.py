"""Synthetic AKN XML tests (no raw ZIP required)."""

from __future__ import annotations

import base64
import tempfile
import unittest
from pathlib import Path

from normattiva.ingestion.akn_parser import (
    _load_xml_bytes,
    _parse_akn_root_element,
    _parse_numero_from_akn_uri,
    _parse_tipo_from_akn_uri,
    _should_use_attachment_articles,
    convert_to_markdown_with_frontmatter,
    parse_akn_bytes,
    parse_akn_file,
)
import xml.etree.ElementTree as ET

AKN_NS = "http://docs.oasis-open.org/legaldocml/ns/akn/3.0"
NRDFA_NS = "http://www.normattiva.it/rdfa/"


def _q(ns: str, tag: str) -> str:
    return f"{{{ns}}}{tag}"


MINIMAL_XML = f"""<?xml version="1.0" encoding="UTF-8"?>
<akomaNtoso xmlns="{AKN_NS}" xmlns:nrdfa="{NRDFA_NS}">
  <act>
    <meta>
      <identification source="#">
        <FRBRWork>
          <FRBRalias name="urn:nir" value="urn:nir:stato:legge:2012-12-11;220"/>
          <FRBRuri value="/akn/it/act/legge/2012-12-11;220"/>
          <FRBRdate date="2012-12-11"/>
        </FRBRWork>
      </identification>
      <publication date="2013-01-05" number="1" name="GU"/>
    </meta>
    <preface>
      <docTitle>Legge di riforma del condominio</docTitle>
    </preface>
    <body>
      <article eId="art_1">
        <num>1</num>
        <heading>Disposizioni generali</heading>
        <paragraph>
          <content><p>Primo articolo di prova.</p></content>
        </paragraph>
      </article>
      <article eId="art_2">
        <num>2</num>
        <content><p>Secondo articolo.</p></content>
      </article>
    </body>
  </act>
</akomaNtoso>
"""

ATTACHMENT_XML = MINIMAL_XML.replace(
    "</body>",
    "</body>\n" + "\n".join(
        f'<attachment id="att{i}"><p>**Art. {1000 + i}** Testo articolo {1000 + i}.</p></attachment>'
        for i in range(12)
    ),
)


class AknParserExtendedTests(unittest.TestCase):
    def test_parse_minimal_akn_xml(self) -> None:
        parsed = parse_akn_bytes(MINIMAL_XML.encode("utf-8"), "legge.xml")
        self.assertNotIn("error", parsed)
        self.assertEqual(parsed["urn"], "urn:nir:stato:legge:2012-12-11;220")
        self.assertEqual(parsed["data_emanazione"], "2012-12-11")
        self.assertEqual(parsed["data_pubblicazione"], "2013-01-05")
        self.assertGreaterEqual(len(parsed["articles"]), 2)
        self.assertTrue(parsed["has_structured_articles"])

    def test_parse_base64_encoded_xml(self) -> None:
        encoded = base64.b64encode(MINIMAL_XML.encode("utf-8"))
        parsed = parse_akn_bytes(encoded, "b64.xml")
        self.assertEqual(parsed["urn"], "urn:nir:stato:legge:2012-12-11;220")

    def test_load_xml_bytes_plain(self) -> None:
        xml_bytes, enc = _load_xml_bytes(MINIMAL_XML.encode("utf-8"))
        self.assertIsNone(enc)
        self.assertTrue(xml_bytes.startswith(b"<?xml"))

    def test_parse_invalid_xml(self) -> None:
        parsed = parse_akn_bytes(b"not-xml", "bad.xml")
        self.assertIn("error", parsed)

    def test_parse_truncated_xml(self) -> None:
        raw = b"<?xml" + b"x" * (1_048_576 - 5)
        parsed = parse_akn_bytes(raw, "trunc.xml")
        self.assertIn("truncated at 1MB", parsed["error"])

    def test_parse_akn_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "act.xml"
            path.write_text(MINIMAL_XML, encoding="utf-8")
            parsed = parse_akn_file(path)
            self.assertEqual(parsed["urn"], "urn:nir:stato:legge:2012-12-11;220")

    def test_attachment_fallback_for_consolidated_codes(self) -> None:
        parsed = parse_akn_bytes(ATTACHMENT_XML.encode("utf-8"), "codice.xml")
        self.assertGreaterEqual(len(parsed["articles"]), 10)
        self.assertEqual(parsed.get("parse_source"), "akn_attachments")

    def test_body_text_when_no_articles(self) -> None:
        xml = f"""<?xml version="1.0"?>
<akomaNtoso xmlns="{AKN_NS}">
  <act>
    <body>
      <paragraph><content><p>{"Testo lungo senza articoli strutturati. " * 5}</p></content></paragraph>
    </body>
  </act>
</akomaNtoso>"""
        parsed = parse_akn_bytes(xml.encode("utf-8"), "plain.xml")
        self.assertFalse(parsed["has_structured_articles"])
        self.assertGreater(len(parsed["body_text"]), 20)

    def test_uri_helpers(self) -> None:
        self.assertEqual(_parse_tipo_from_akn_uri("/akn/it/act/legge/2012-12-11;220"), "LEGGE")
        self.assertEqual(_parse_numero_from_akn_uri("/akn/it/act/legge/2012-12-11/220"), "220")
        self.assertIsNone(_parse_tipo_from_akn_uri(""))

    def test_should_use_attachment_articles(self) -> None:
        root = ET.fromstring(ATTACHMENT_XML.encode("utf-8"))
        self.assertTrue(_should_use_attachment_articles([], root))

    def test_convert_to_markdown_with_frontmatter(self) -> None:
        parsed = parse_akn_bytes(MINIMAL_XML.encode("utf-8"), "legge.xml")
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out.md"
            md = convert_to_markdown_with_frontmatter(
                parsed,
                out,
                collection="Test",
                formato_richiesta="VIGENTE",
            )
            self.assertIn("---", md)
            self.assertIn("urn:", md)
            self.assertTrue(out.exists())
            self.assertIn("Primo articolo", out.read_text(encoding="utf-8"))

    def test_paragraph_text_with_nested_refs(self) -> None:
        xml = f"""<?xml version="1.0"?>
<akomaNtoso xmlns="{AKN_NS}">
  <act>
    <body>
      <article eId="art_1">
        <num>Art. 1.</num>
        <paragraph>
          <content>
            <p>Il testo dell'<ref>art. 185 del Codice di procedura civile</ref> e' sostituito dal seguente.</p>
          </content>
        </paragraph>
      </article>
    </body>
  </act>
</akomaNtoso>"""
        parsed = parse_akn_bytes(xml.encode("utf-8"), "nested.xml")
        text = parsed["articles"][0]["text"]
        self.assertIn("art. 185 del Codice di procedura civile", text)
        self.assertIn("sostituito", text)

    def test_abrogated_act_in_paragraph_only(self) -> None:
        xml = f"""<?xml version="1.0"?>
<akomaNtoso xmlns="{AKN_NS}">
  <act>
    <body>
      <article eId="art_1">
        <num>Art. 1.</num>
        <paragraph>
          <content>
            <p>((PROVVEDIMENTO ABROGATO DAL D.L. 25 GIUGNO 2008, N. 112))</p>
          </content>
        </paragraph>
      </article>
    </body>
  </act>
</akomaNtoso>"""
        parsed = parse_akn_bytes(xml.encode("utf-8"), "abrogated.xml")
        self.assertIn("ABROGATO", parsed["articles"][0]["text"])

    def test_nrdfa_title_span(self) -> None:
        xml = f"""<?xml version="1.0"?>
<akomaNtoso xmlns="{AKN_NS}" xmlns:nrdfa="{NRDFA_NS}">
  <act>
    <nrdfa:span property="eli:title" content="Titolo da RDFa"/>
    <nrdfa:span property="eli:id_local" content="012G0241"/>
    <nrdfa:span property="eli:type_document" resource="http://x#LEGGE"/>
  </act>
</akomaNtoso>"""
        root = ET.fromstring(xml.encode("utf-8"))
        parsed = _parse_akn_root_element(root, "rdfa.xml")
        self.assertEqual(parsed["titolo"], "Titolo da RDFa")
        self.assertEqual(parsed["codice_redazionale"], "012G0241")
        self.assertEqual(parsed["tipo"], "LEGGE")