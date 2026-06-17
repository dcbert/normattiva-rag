"""Bearer token authentication for remote MCP access."""

from mcp.server.auth.provider import AccessToken


class StaticTokenVerifier:
    """Validate a single static bearer token (for self-hosted VPS deployments)."""

    def __init__(self, expected_token: str, client_id: str = "remote-client"):
        self._expected_token = expected_token
        self._client_id = client_id

    async def verify_token(self, token: str) -> AccessToken | None:
        if token != self._expected_token:
            return None
        return AccessToken(token=token, client_id=self._client_id, scopes=[])