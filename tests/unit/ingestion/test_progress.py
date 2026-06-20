"""Tests for ingestion progress helpers."""

from __future__ import annotations

import time
import unittest
from io import StringIO
from unittest import mock

from normattiva.ingestion import progress


class ProgressTests(unittest.TestCase):
    def test_format_duration(self) -> None:
        self.assertEqual(progress.format_duration(0.5), "500ms")
        self.assertEqual(progress.format_duration(5.0), "5.0s")
        self.assertEqual(progress.format_duration(90), "1m 30s")
        self.assertEqual(progress.format_duration(3700), "1h 1m")

    def test_format_count(self) -> None:
        self.assertEqual(progress.format_count(1234), "1,234")

    def test_emit_plain_and_nested(self) -> None:
        progress.set_nested_progress(False)
        with mock.patch("builtins.print") as printed:
            progress.emit("hello")
            printed.assert_called_once_with("hello")

        progress.set_nested_progress(True)
        with mock.patch("normattiva.ingestion.progress.tqdm.write") as tw:
            progress.emit("nested")
            tw.assert_called_once_with("nested")
        progress.set_nested_progress(False)

    def test_log_helpers(self) -> None:
        buf = StringIO()
        with mock.patch("builtins.print", side_effect=lambda *a, **k: buf.write(" ".join(str(x) for x in a) + "\n")):
            progress.log_stage(1, 3, "fetch")
            progress.log_info("detail")
            progress.log_warn("careful")
            progress.log_done("finished", elapsed=2.5)
        text = buf.getvalue()
        self.assertIn("[1/3]", text)
        self.assertIn("detail", text)
        self.assertIn("⚠", text)
        self.assertIn("✓", text)

    def test_timed_stage_yields_timer(self) -> None:
        with mock.patch.object(progress, "log_stage"):
            with progress.timed_stage(1, 1, "step") as t0:
                self.assertIsInstance(t0, float)
                time.sleep(0.01)

    def test_act_bar_and_update_stats(self) -> None:
        bar = progress.act_bar(range(2), total=2, desc="Acts", leave=False)
        progress.update_act_stats(bar, new=1, skipped=2, errors=0, truncated=1)
        list(bar)
        bar.close()