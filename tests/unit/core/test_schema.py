"""Tests for unified response envelope."""

from __future__ import annotations

import unittest

from normattiva.core.schema import ToolTimer, timed_tool, wrap_response


class ResponseSchemaTests(unittest.TestCase):
    def test_wrap_success(self) -> None:
        out = wrap_response("get_article", {"article_num": "1117"}, duration_ms=12.5)
        self.assertTrue(out["ok"])
        self.assertEqual(out["meta"]["tool"], "get_article")
        self.assertEqual(out["meta"]["version"], "2.0")
        self.assertIsNone(out["error"])

    def test_wrap_error(self) -> None:
        out = wrap_response("get_article", {}, error="not found")
        self.assertFalse(out["ok"])
        self.assertEqual(out["error"], "not found")
        self.assertIsNone(out["data"])

    def test_tool_timer_records_duration(self) -> None:
        with ToolTimer() as timer:
            pass
        self.assertGreaterEqual(timer.duration_ms, 0.0)

    def test_timed_tool_context_manager(self) -> None:
        with timed_tool() as timer:
            timer.duration_ms  # accessed after exit in real use via wrap_response
        self.assertGreaterEqual(timer.duration_ms, 0.0)


if __name__ == "__main__":
    unittest.main()