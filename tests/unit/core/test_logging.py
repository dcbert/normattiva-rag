"""Tests for request call-id context."""

from __future__ import annotations

import unittest

from normattiva.core.logging import get_call_id, reset_call_id, set_call_id


class LoggingContextTests(unittest.TestCase):
    def test_set_and_get_call_id(self) -> None:
        token = set_call_id("test-123")
        self.assertEqual(get_call_id(), "test-123")
        reset_call_id(token)
        self.assertIsNone(get_call_id())

    def test_nested_reset(self) -> None:
        outer = set_call_id("outer")
        inner = set_call_id("inner")
        self.assertEqual(get_call_id(), "inner")
        reset_call_id(inner)
        self.assertEqual(get_call_id(), "outer")
        reset_call_id(outer)
        self.assertIsNone(get_call_id())