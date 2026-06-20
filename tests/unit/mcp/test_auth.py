"""Tests for MCP bearer token auth."""

from __future__ import annotations

import asyncio
import unittest

from normattiva.mcp.auth import StaticTokenVerifier


class AuthTests(unittest.TestCase):
    def test_verify_valid_token(self) -> None:
        verifier = StaticTokenVerifier("secret-token", client_id="test-client")
        token = asyncio.run(verifier.verify_token("secret-token"))
        self.assertIsNotNone(token)
        self.assertEqual(token.client_id, "test-client")

    def test_verify_invalid_token(self) -> None:
        verifier = StaticTokenVerifier("secret-token")
        token = asyncio.run(verifier.verify_token("wrong"))
        self.assertIsNone(token)