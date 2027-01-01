"""The same bearer boundary must cover FastAPI, its documentation and MCP."""
import asyncio
import secrets
import traceback

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

import main

BASE = "http://localhost:8000"


def configure(path, token, **auth):
    path.write_text(yaml.safe_dump({
        "auth": {"enabled": True, "token": token, **auth},
        "mcp": {"enabled": True},
        "printers": [{"id": "png", "name": "Save as image", "driver": "file", "media": "29"}],
    }), encoding="utf-8")


@pytest.fixture
def token(config_file):
    value = secrets.token_urlsafe(32)
    configure(config_file, value)
    return value


@pytest.mark.parametrize("invalid", ["", "   ", None, False, "secret with spaces"])
def test_invalid_token_fails_at_startup(config_file, invalid):
    configure(config_file, invalid)
    with pytest.raises(ValueError, match=r"auth.token") as exc, TestClient(main.app):
        pass
    assert "secret with spaces" not in str(exc.value)


def test_config_error_does_not_echo_credentials(config_file, token):
    config_file.write_text(f"auth:\n  enabled: true\n  token: {token}: invalid")
    with pytest.raises(main.AppError) as exc, TestClient(main.app):
        pass
    assert token not in "".join(traceback.format_exception(exc.value))


def test_disabled(config_file):
    config_file.write_text("auth: {enabled: false, token: ''}")
    with TestClient(main.app) as client:
        assert client.get("/jobs").status_code == 200
        assert "version" in client.get("/health").json()
        assert client.get("/languages", headers={"Authorization": "Bearer stale"}).is_success


def test_unauthorized_routes_and_health(token, prints_dir):
    with TestClient(main.app, base_url=BASE) as client:
        assert client.get("/health").json() == {"status": "ok"}
        for method, path in [
            ("GET", "/printers"), ("GET", "/plugins"), ("GET", "/jobs"), ("GET", "/designs"),
            ("GET", "/docs"), ("GET", "/openapi.json"), ("GET", "/redoc"),
            ("POST", "/print/quick_label.text"), ("POST", "/jobs/1/reprint"),
            ("PUT", "/plugins/quick_label"), ("DELETE", "/printers/png"),
            ("POST", "/mcp"), ("POST", "/mcp/"), ("POST", "/health"),
        ]:
            response = client.request(method, path, json={"title": "test"})
            assert response.status_code == 401
            assert response.headers["www-authenticate"] == "Bearer"
        for value in ["", "Basic " + token, "Bearer", "Bearer wrong", "Bearer " + token + "x"]:
            assert client.get("/health", headers={"Authorization": value}).status_code == 401
        assert client.post("/mcp", headers={"Authorization": "Bearer invalid"}).status_code == 401
        assert client.get("/jobs", headers=[("Authorization", "Bearer " + token)] * 2).status_code == 401
        assert client.get("/jobs", params={"token": "invalid"}).status_code == 401
        assert not prints_dir.exists()


def test_mcp_scope_protects_only_mcp(config_file):
    value = secrets.token_urlsafe(32)
    configure(config_file, value, scope="mcp")
    initialize = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}}}
    accept = {"Accept": "application/json, text/event-stream"}
    with TestClient(main.app, base_url=BASE) as client:
        for path in ["/printers", "/jobs", "/docs", "/plugins"]:
            response = client.get(path)
            assert response.is_success and value not in response.text
        assert "version" in client.get("/health").json()
        assert client.post("/print/quick_label.text", json={"title": "Test"}).is_success
        # A token left in the browser from before must not lock the web app out.
        assert client.get("/jobs", headers={"Authorization": "Bearer stale"}).is_success
        for path in ["/mcp", "/mcp/", "/%6dcp", "/mcp/anything"]:
            for headers in [{}, {"Authorization": "Bearer wrong"}]:
                response = client.post(path, json=initialize, headers={**accept, **headers}, follow_redirects=False)
                assert response.status_code == 401, path
        response = client.post("/mcp", json=initialize, headers={**accept, "Authorization": f"Bearer {value}"})
        assert response.json()["result"]["serverInfo"]["name"] == "Tusj"


@pytest.mark.parametrize("scope", ["web", "", None, True, ["mcp"]])
def test_unknown_scope_fails_at_startup(config_file, scope):
    configure(config_file, "secret", scope=scope)
    with pytest.raises(ValueError, match=r"auth.scope"), TestClient(main.app):
        pass


def test_rotation_and_redaction(config_file, token, caplog):
    headers = {"Authorization": f"bearer {token}"}
    with TestClient(main.app, headers=headers) as client:
        for path in ["/plugins", "/printers", "/health", "/openapi.json", "/jobs"]:
            response = client.get(path)
            assert response.is_success and token not in response.text
        assert "version" in client.get("/health").json()
        assert client.put("/plugins/quick_label", json={"enabled": False}).is_success
        assert main.load_config()["auth"]["token"] == token
    replacement = secrets.token_urlsafe(32)
    configure(config_file, replacement)
    with TestClient(main.app) as client:
        assert client.get("/jobs", headers=headers).status_code == 401
        assert client.post("/mcp", headers=headers).status_code == 401
        assert client.get("/jobs", headers={"Authorization": f"Bearer {replacement}"}).is_success
    assert token not in caplog.text and replacement not in caplog.text


def test_authenticated_mcp_and_rest(token, prints_dir):
    async def exercise():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url=BASE,
                                     headers={"Authorization": f"Bearer {token}"}) as http:
            async with streamable_http_client(BASE + "/mcp", http_client=http) as (read, write, _):
                async with ClientSession(read, write) as session:
                    assert (await session.initialize()).serverInfo.name == "Tusj"
                    assert len((await session.list_tools()).tools) == 5
                    args = {"label_type": "quick_label.text", "values": {"title": "Test"}}
                    result = await session.call_tool("print_label", args)
                    assert result.structuredContent["status"] == "saved"
                    assert token not in str(result)
                    history = await http.get("/jobs")
                    assert history.json()[0]["id"] == result.structuredContent["job"]
                    assert token not in history.text
                    assert len(list(prints_dir.rglob("*.png"))) == 1

    with TestClient(main.app):
        asyncio.run(exercise())
