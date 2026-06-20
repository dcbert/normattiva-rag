"""Tests for filesystem path helpers."""

from __future__ import annotations

import unittest
from pathlib import Path

from normattiva.ingestion.paths import (
    act_filename,
    act_output_path,
    act_year,
    collection_slug,
    emettitore_label,
    emettitore_parts,
    resolve_act_path,
    tipo_slug,
    unique_path,
    urn_to_filename,
)

CC_URN = "urn:nir:stato:regio.decreto:1942-03-16;262"


class PathsTests(unittest.TestCase):
    def test_collection_slug(self) -> None:
        self.assertEqual(collection_slug("Codici"), "Codici")
        self.assertEqual(collection_slug("DL e leggi"), "DL_e_leggi")

    def test_emettitore_parts_stato(self) -> None:
        self.assertEqual(emettitore_parts(CC_URN), ["stato"])

    def test_emettitore_parts_ministero(self) -> None:
        urn = "urn:nir:ministero.agricoltura:decreto:1987-03-17;229"
        self.assertEqual(emettitore_parts(urn), ["ministero", "agricoltura"])

    def test_emettitore_label(self) -> None:
        self.assertEqual(emettitore_label(CC_URN), "stato")

    def test_act_year(self) -> None:
        self.assertEqual(act_year("1942-03-16"), "1942")
        self.assertEqual(act_year(None), "unknown")

    def test_act_filename_with_numero(self) -> None:
        self.assertEqual(
            act_filename(data_emanazione="1942-03-16", numero="262", codice_redazionale=None, urn=None),
            "1942-03-16_n262.md",
        )

    def test_act_output_path(self) -> None:
        coll = Path("/tmp/Codici")
        path = act_output_path(
            coll,
            {
                "urn": CC_URN,
                "tipo": "REGIO DECRETO",
                "data_emanazione": "1942-03-16",
                "numero": "262",
            },
        )
        self.assertTrue(str(path).endswith("1942-03-16_n262.md"))

    def test_urn_to_filename_hashes_long_urn(self) -> None:
        long_urn = "urn:nir:stato:" + "x" * 300
        name = urn_to_filename(long_urn, max_stem=40)
        self.assertLessEqual(len(name.encode("utf-8")), 40)

    def test_unique_path_suffix(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            existing = Path(tmp) / "act.md"
            existing.write_text("first", encoding="utf-8")
            path = unique_path(existing)
            self.assertEqual(path.name, "act__2.md")

    def test_resolve_act_path_overwrite(self) -> None:
        target = Path("/tmp/new.md")
        self.assertEqual(resolve_act_path(target, overwrite=True), target)

    def test_collection_slug_empty_fallback(self) -> None:
        self.assertEqual(collection_slug(""), "collezione")

    def test_emettitore_parts_unknown_urn(self) -> None:
        self.assertEqual(emettitore_parts(None), ["unknown"])
        self.assertEqual(emettitore_parts("not-a-urn"), ["unknown"])

    def test_emettitore_label_ministero(self) -> None:
        urn = "urn:nir:ministero.agricoltura:decreto:1987-03-17;229"
        self.assertEqual(emettitore_label(urn), "ministero.agricoltura")

    def test_act_filename_codice_and_urn_fallbacks(self) -> None:
        self.assertEqual(
            act_filename(
                data_emanazione="2020-01-01",
                numero=None,
                codice_redazionale="042U0262",
                urn=None,
            ),
            "2020-01-01_042U0262.md",
        )
        self.assertTrue(
            act_filename(
                data_emanazione="2020-01-01",
                numero=None,
                codice_redazionale=None,
                urn=CC_URN,
            ).endswith(".md"),
        )

    def test_urn_to_filename_empty(self) -> None:
        self.assertEqual(urn_to_filename(""), "unknown")

    def test_tipo_slug_normalization(self) -> None:
        self.assertEqual(tipo_slug("REGIO DECRETO"), "regio_decreto")
        self.assertEqual(tipo_slug(None), "unknown")