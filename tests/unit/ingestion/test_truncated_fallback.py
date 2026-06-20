"""Tests for truncated ZIP/XML fallback helpers."""

from __future__ import annotations

import unittest

from normattiva.ingestion.truncated_fallback import (
    extract_act_identifiers,
    extract_urn_from_raw,
    is_truncated_parse_error,
    is_zip_xml_truncated,
    parse_dettaglio_atto,
)


class TruncatedFallbackTests(unittest.TestCase):
    def test_zip_truncation_detection(self) -> None:
        self.assertTrue(is_zip_xml_truncated(b"x" * 1_048_576))
        self.assertFalse(is_zip_xml_truncated(b"short"))

    def test_truncated_parse_error(self) -> None:
        self.assertTrue(is_truncated_parse_error("XML truncated at 1MB boundary"))
        self.assertFalse(is_truncated_parse_error("other error"))

    def test_extract_act_identifiers_from_member_name(self) -> None:
        ids = extract_act_identifiers("2020-01-15_042U0262_foo.xml")
        self.assertEqual(ids["data_gu"], "2020-01-15")
        self.assertEqual(ids["codice_redazionale"], "042U0262")

    def test_extract_act_identifiers_from_raw_xml(self) -> None:
        raw = b'eli/id/2012/12/11/012G0241/extra'
        ids = extract_act_identifiers("unknown.xml", raw=raw)
        self.assertEqual(ids["codice_redazionale"], "012G0241")
        self.assertEqual(ids["data_gu"], "2012-12-11")

    def test_extract_urn_from_raw(self) -> None:
        raw = b'name="urn:nir" value="urn:nir:stato:legge:2012-12-11;220"'
        self.assertEqual(extract_urn_from_raw(raw), "urn:nir:stato:legge:2012-12-11;220")

    def test_parse_dettaglio_atto_with_articles(self) -> None:
        atto = {
            "articoloHtml": (
                '<h2 class="article-num-akn" id="art1">Art. 1</h2>'
                '<p>Primo comma.</p><br/>'
                '<h2 class="article-num-akn" id="art2">Art. 2</h2>'
                '<p>Secondo comma.</p>'
            ),
            "annoProvvedimento": "2012",
            "meseProvvedimento": "12",
            "giornoProvvedimento": "11",
            "tipoProvvedimentoDescrizione": "LEGGE",
            "numeroProvvedimento": 220,
            "titolo": "Riforma del condominio",
            "codiceRedazionale": "012G0241",
            "annoGU": "2013",
            "meseGU": "1",
            "giornoGU": "5",
            "numeroGU": "1",
        }
        parsed = parse_dettaglio_atto(atto, "api.json", urn="urn:nir:stato:legge:2012-12-11;220")
        self.assertEqual(len(parsed["articles"]), 2)
        self.assertEqual(parsed["data_emanazione"], "2012-12-11")
        self.assertEqual(parsed["data_pubblicazione"], "2013-01-05")
        self.assertTrue(parsed["has_structured_articles"])

    def test_parse_dettaglio_atto_body_fallback(self) -> None:
        atto = {
            "articoloHtml": '<div class="bodyTesto"><p>Testo unico.</p></div>',
            "titolo": "Provvedimento",
        }
        parsed = parse_dettaglio_atto(atto, "api.json")
        self.assertEqual(len(parsed["articles"]), 1)
        self.assertEqual(parsed["articles"][0]["num"], "Testo")