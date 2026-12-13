"""One optional bearer credential, shared by all backend routes."""
from hashlib import sha256
from hmac import compare_digest
import re

from starlette.responses import JSONResponse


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

        headers = [value for key, value in scope["headers"] if key == b"authorization"]
        if not headers and scope["method"] == "GET" and scope["path"] == "/health":
            return await JSONResponse({"status": "ok"})(scope, receive, send)

        scheme, _, token = headers[0].partition(b" ") if len(headers) == 1 else (b"", b"", b"")
        if scheme.lower() != b"bearer" or not compare_digest(sha256(token).digest(), expected):
            response = JSONResponse({"detail": "Bearer token required"}, status_code=401,
                                    headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"})
            return await response(scope, receive, send)

        # Keep the credential out of application handlers, plugins and MCP request context.
        scope["headers"] = [(k, v) for k, v in scope["headers"] if k != b"authorization"]
        await self.app(scope, receive, send)
