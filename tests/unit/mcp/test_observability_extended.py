"""Extended tests for MCP observability helpers."""

from __future__ import annotations

import json
import logging
import os
import unittest
from unittest import mock

from normattiva.mcp import observability as obs


class ObservabilityExtendedTests(unittest.TestCase):
    def test_json_formatter_with_exception(self) -> None:
        formatter = obs._JsonLineFormatter()
        try:
            raise RuntimeError("boom")
        except RuntimeError:
            import sys

            exc = sys.exc_info()
        record = logging.LogRecord("normattiva.mcp", logging.ERROR, "", 0, "fail", (), exc)
        payload = json.loads(formatter.format(record))
        self.assertIn("exception", payload)

    def test_truncate_and_format_value(self) -> None:
        self.assertEqual(obs._truncate(None), "—")
        self.assertEqual(obs._truncate(True), "true")
        self.assertEqual(obs._truncate(42), "42")
        long = "x" * 200
        self.assertTrue(obs._truncate(long).endswith("…"))
        self.assertEqual(obs._format_value([]), "[]")
        self.assertIn("a", obs._format_value(["a"]))
        self.assertEqual(obs._format_value({"k": 1}), '{"k": 1}')
        self.assertEqual(obs._format_value("plain"), "plain")
        self.assertEqual(obs._format_value("has space"), '"has space"')

    def test_summarize_args_special_keys(self) -> None:
        out = obs.summarize_args("search_laws", {"query": "q" * 200, "testo": "body"})
        self.assertTrue(len(out["query"]) <= 100)
        self.assertIn("chars", out["testo"])

    def test_summarize_result_variants(self) -> None:
        self.assertEqual(obs.summarize_result("x", None)["type"], "none")
        self.assertEqual(obs.summarize_result("x", [])["hits"], 0)
        self.assertIn("error", obs.summarize_result("search_laws", [{"error": "fail"}]))
        out = obs.summarize_result(
            "list_laws_in_collection",
            [{"titolo": "Codice civile", "urn": "urn:x"}],
        )
        self.assertEqual(out["hits"], 1)
        self.assertIn("sample", out)
        self.assertEqual(
            obs.summarize_result("other", [{"a": 1}])["hits"],
            1,
        )
        self.assertEqual(obs.summarize_result("x", "ok")["type"], "str")

    def test_summarize_get_law_by_urn_error(self) -> None:
        out = obs.summarize_result("get_law_by_urn", {"error": "missing"})
        self.assertEqual(out["error"], "missing")

    def test_setup_logging_json_and_text(self) -> None:
        obs._handler = None
        with mock.patch.object(obs, "_LOG_FORMAT", "json"):
            with mock.patch.dict(os.environ, {"LOG_LEVEL": "DEBUG"}):
                obs.setup_logging()
                logger = logging.getLogger("normattiva.mcp")
                self.assertTrue(logger.handlers)
                handler = logger.handlers[0]
                self.assertIsInstance(handler.formatter, obs._JsonLineFormatter)
                record = logging.LogRecord("normattiva.mcp", logging.INFO, "", 0, "hi", (), None)
                payload = json.loads(handler.formatter.format(record))
                self.assertEqual(payload["message"], "hi")

        obs._handler = None
        with mock.patch.object(obs, "_LOG_FORMAT", "text"):
            obs.setup_logging()

    def test_log_startup_and_warmup(self) -> None:
        import json
        from pathlib import Path
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            processed = Path(tmp)
            slug = "Test"
            coll = processed / slug
            rel = "acts/stato/a.md"
            (coll / rel).parent.mkdir(parents=True)
            (coll / rel).write_text("# Act\n", encoding="utf-8")
            acts = [{"urn": "urn:x", "titolo": "T", "file": rel}]
            (coll / "index.json").write_text(
                json.dumps({"acts": acts}), encoding="utf-8"
            )
            (processed / "manifest.json").write_text(
                json.dumps({
                    "collections": {
                        slug: {
                            "display_name": "Test",
                            "index_file": f"{slug}/index.json",
                            "act_count": 1,
                        }
                    }
                }),
                encoding="utf-8",
            )
            from normattiva.core.search.engine import index_collection_entries

            index_collection_entries(slug, coll, acts, replace_collection=True)

            with self.assertLogs("normattiva.mcp", level="INFO") as cm:
                obs.log_startup(str(processed))
            self.assertTrue(any("startup" in m for m in cm.output))

            bare = Path(tmp) / "no_index"
            bare.mkdir()
            (bare / "manifest.json").write_text(
                json.dumps({"collections": {}}), encoding="utf-8"
            )
            with self.assertLogs("normattiva.mcp", level="WARNING") as cm:
                obs.log_startup(str(bare))
            self.assertTrue(any("search index missing" in m for m in cm.output))

            with self.assertLogs("normattiva.mcp", level="INFO") as cm:
                obs.log_warmup({"acts": 1, "fts_available": True})
            self.assertTrue(any("warmup" in m for m in cm.output))

    def test_log_server_ready_transports(self) -> None:
        with self.assertLogs("normattiva.mcp", level="INFO") as cm:
            obs.log_server_ready(
                transport="stdio",
                host="127.0.0.1",
                port=8000,
                public_url=None,
                auth_enabled=False,
            )
        self.assertIn("stdio", cm.output[0])

        with self.assertLogs("normattiva.mcp", level="INFO") as cm:
            obs.log_server_ready(
                transport="http",
                host="0.0.0.0",
                port=8080,
                public_url="https://example.com",
                auth_enabled=True,
            )
        self.assertIn("https://example.com/mcp", cm.output[0])

    def test_log_http_request_health_debug(self) -> None:
        with self.assertLogs("normattiva.mcp", level="DEBUG") as cm:
            obs.log_http_request(method="GET", path="/health", status=200, duration_ms=1.2)
        self.assertTrue(any("http" in m for m in cm.output))

        with self.assertLogs("normattiva.mcp", level="INFO") as cm:
            obs.log_http_request(
                method="POST",
                path="/mcp",
                status=200,
                duration_ms=50.0,
                client="127.0.0.1",
            )
        self.assertIn("/mcp", cm.output[0])

    def test_log_tool_call_success_and_error(self) -> None:
        @obs.log_tool_call
        def fast_tool(x: int) -> dict:
            return {"ok": x}

        with self.assertLogs("normattiva.mcp", level="INFO") as cm:
            self.assertEqual(fast_tool(1)["ok"], 1)
        self.assertTrue(any("tool_start" in m for m in cm.output))
        self.assertTrue(any("tool_done" in m for m in cm.output))

        @obs.log_tool_call
        def broken_tool() -> None:
            raise ValueError("boom")

        with self.assertLogs("normattiva.mcp", level="ERROR"):
            with self.assertRaises(ValueError):
                broken_tool()

    def test_log_tool_call_slow_warning(self) -> None:
        with mock.patch.object(obs, "_SLOW_TOOL_MS", 0.0):

            @obs.log_tool_call
            def slow_tool() -> str:
                return "done"

            with self.assertLogs("normattiva.mcp", level="WARNING") as cm:
                slow_tool()
            self.assertTrue(any("slow=true" in m for m in cm.output))

    def test_search_stats_for_log_after_search(self) -> None:
        import json
        import tempfile
        from pathlib import Path

        from normattiva.core.search.engine import SearchEngine, index_collection_entries

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            slug = "T"
            coll = base / slug
            rel = "acts/a.md"
            (coll / rel).parent.mkdir(parents=True)
            (coll / rel).write_text("# Act\n", encoding="utf-8")
            acts = [{"urn": "urn:x", "titolo": "Act", "file": rel}]
            (coll / "index.json").write_text(json.dumps({"acts": acts}), encoding="utf-8")
            (base / "manifest.json").write_text(
                json.dumps({"collections": {slug: {"index_file": f"{slug}/index.json"}}}),
                encoding="utf-8",
            )
            index_collection_entries(slug, coll, acts, replace_collection=True)
            engine = SearchEngine(base)
            engine.search("Act", limit=1)
            stats = obs._search_stats_for_log()
            self.assertIn("search_total_ms", stats)


if __name__ == "__main__":
    unittest.main()