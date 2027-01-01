"""One optional bearer credential, for all backend routes or only MCP."""
from hashlib import sha256
from hmac import compare_digest
import re

from starlette.responses import JSONResponse

SCOPES = ("all", "mcp")


def token_digest(config: dict) -> bytes | None:
    auth = config.get("auth", {})
    if not isinstance(auth, dict) or not isinstance(auth.get("enabled", False), bool):
        raise ValueError("auth.enabled must be true or false")
    if not auth.get("enabled"):
        return None
    token = auth.get("token")
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", token):
        raise ValueError("Set a non-empty bearer token in auth.token before enabling authentication")
    return sha256(token.encode("ascii")).digest()


def token_scope(config: dict) -> str:
    """What the token protects: "all" (the default) or "mcp", which leaves REST and the web app open."""
    scope = config.get("auth", {}).get("scope", "all")
    if scope not in SCOPES:
        raise ValueError("auth.scope must be all or mcp")
    return scope


def _is_mcp(path: str) -> bool:
    return path == "/mcp" or path.startswith("/mcp/")


class BearerAuth:
    """Check the ASGI request before routing, including mounted SDK endpoints."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        expected = scope["app"].state.token_digest
        if expected is None:
            return await self.app(scope, receive, send)

        if scope["app"].state.token_scope == "mcp" and not _is_mcp(scope["path"]):
            # Open route. A browser may still send a token it remembers, so drop it unchecked.
            return await self._forward(scope, receive, send)

        headers = [value for key, value in scope["headers"] if key == b"authorization"]
        if not headers and scope["method"] == "GET" and scope["path"] == "/health":
            return await JSONResponse({"status": "ok"})(scope, receive, send)

        scheme, _, token = headers[0].partition(b" ") if len(headers) == 1 else (b"", b"", b"")
        if scheme.lower() != b"bearer" or not compare_digest(sha256(token).digest(), expected):
            response = JSONResponse({"detail": "Bearer token required"}, status_code=401,
                                    headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"})
            return await response(scope, receive, send)

        await self._forward(scope, receive, send)

    async def _forward(self, scope, receive, send):
        # Keep the credential out of application handlers, plugins and MCP request context.
        scope["headers"] = [(k, v) for k, v in scope["headers"] if k != b"authorization"]
        await self.app(scope, receive, send)
