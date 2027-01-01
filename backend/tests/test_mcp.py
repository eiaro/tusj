import asyncio
import base64

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

import main
import printers
from i18n import AppError
from tests.test_designs import simple
from tests.test_inventree import PARTS, TOKEN

URL = "http://tusj.local:8000"
HEADERS = {"Accept": "application/json, text/event-stream"}
QUICK = {"label_type": "quick_label.text", "values": {"title": "Tusj"}}


@pytest.fixture
def enabled(config_file):
    config_file.write_text(yaml.safe_dump({
        "mcp": {"enabled": True, "allowed_hosts": ["tusj.local:8000"]},
        "printers": [{"id": "png", "driver": "file", "name": "Save as image", "media": "29"},
                     {"id": "wide", "driver": "file", "name": "Large", "media": "62"}],
        "plugins": {"inventree": {"settings": {"url": "https://inv.test", "token": TOKEN}}},
        "label_printers": {"quick_label.text": "wide"},
    }))
    with TestClient(main.app, base_url=URL, headers=HEADERS) as client:
        yield client


def rpc(client, method, **params):
    response = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/json")
    assert "mcp-session-id" not in response.headers
    return response.json()["result"]


def call(client, name, **arguments):
    return rpc(client, "tools/call", name=name, arguments=arguments)


def test_disabled(client):
    assert client.post("/mcp", json={}).status_code == 404
    assert client.get("/mcp").status_code == 404
    assert client.get("/label-types").status_code == 200


def test_transport(enabled):
    for headers in [{"Host": "other.test:8000"}, {"Origin": "https://other.test"}, {"Origin": "null"}]:
        assert enabled.post("/mcp", headers=headers, json={}).status_code in (403, 421)
    assert enabled.get("/mcp").status_code == 405
    enabled.headers["Origin"] = URL
    tools = {t["name"]: t for t in rpc(enabled, "tools/list")["tools"]}
    assert set(tools) == {"list_label_types", "list_printers", "search_label_options", "preview_label", "print_label"}
    assert not tools["print_label"]["annotations"]["idempotentHint"]
    for name, tool in tools.items():
        assert tool["annotations"]["readOnlyHint"] == (name != "print_label")


def test_discovery_and_lookup(shipped_designs, enabled, monkeypatch):
    assert enabled.put("/designs/jar", json=simple()).is_success
    result = call(enabled, "list_label_types")
    assert TOKEN not in str(result)
    labels = {l["id"]: l for l in result["structuredContent"]["label_types"]}
    assert {"designs.jar", "designs.spice_jar", "quick_label.text", "inventree.part"} <= labels.keys()
    assert labels["quick_label.text"]["printer"] == "wide"
    assert labels["quick_label.text"]["fields"][0]["required"]
    assert labels["quick_label.text"]["description"]
    assert "description" not in enabled.get("/label-types").json()[0]

    def search(request):
        assert request.url.params["search"] == "R-10K"
        return httpx.Response(200, json={"results": PARTS[:1]})

    plugin = main.registry.get("inventree").plugin
    monkeypatch.setattr(plugin, "transport", httpx.MockTransport(search))
    plugin.setup(plugin.settings)
    args = {"label_type": "inventree.part", "field": "part", "query": "R-10K"}
    options = call(enabled, "search_label_options", **args)["structuredContent"]["options"]
    assert str(options[0]["value"]) == "12" and "R-10K" in str(options[0])
    assert call(enabled, "search_label_options", **dict(args, field="token"))["isError"]
    enabled.put("/plugins/inventree", json={"enabled": False}).raise_for_status()
    assert "inventree.part" not in str(call(enabled, "list_label_types")["structuredContent"])
    assert call(enabled, "search_label_options", **args)["isError"]


def test_sdk_client_preview_and_print(enabled, prints_dir):
    async def exercise():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url=URL) as http:
            async with streamable_http_client(URL + "/mcp", http_client=http) as (read, write, _):
                async with ClientSession(read, write) as session:
                    assert (await session.initialize()).serverInfo.name == "Tusj"
                    assert len((await session.list_tools()).tools) == 5
                    result = await session.call_tool("preview_label", dict(QUICK, printer="png", lang="nb"))
                    assert not result.isError
                    assert result.structuredContent["printer"] == "png"
                    image = next(c for c in result.content if c.type == "image")
                    rest = await http.post("/preview/quick_label.text?printer=png&lang=nb", json=QUICK["values"])
                    assert image.mimeType == "image/png" and base64.b64decode(image.data) == rest.content
                    for k, v in result.structuredContent["dimensions_mm"].items():
                        assert float(rest.headers[f"x-label-{k}-mm"]) == v
                    assert (await http.get("/jobs")).json() == [] and not prints_dir.exists()
                    job = (await session.call_tool("print_label", dict(QUICK, copies=2))).structuredContent
                    assert job == {"printer": "wide", "status": "saved", "copies": 2, "job": 1}
                    assert (await http.get("/jobs")).json()[0]["id"] == job["job"]
                    assert len(list((prints_dir / "wide").glob("*.png"))) == 1

    asyncio.run(exercise())


def test_input_errors(enabled):
    for args in [dict(QUICK, copies=51), dict(QUICK, copies=0), dict(QUICK, printer="missing"),
                 dict(QUICK, values={}), dict(QUICK, label_type="unknown"), dict(QUICK, extra=True)]:
        assert call(enabled, "print_label", **args)["isError"]
    assert enabled.get("/jobs").json() == []


def test_unavailable_and_uncertain_outcome(enabled, monkeypatch):
    def offline(self):
        raise AppError(502, "printer_unreachable", "private-address")

    monkeypatch.setattr(printers.FileDriver, "test", offline)
    result = call(enabled, "list_printers")
    first = result["structuredContent"]["printers"][0]
    assert not first["available"] and first["default"] and first["media"]["tape_mm"] == 29
    assert "private-address" not in str(result)
    calls = []

    def submit(*args, **kwargs):
        calls.append(1)
        raise AppError(502, "print_outcome_unknown", TOKEN)

    monkeypatch.setattr(printers, "print_image", submit)
    result = call(enabled, "print_label", **QUICK)
    assert result["isError"] and "print_outcome_unknown" in str(result) and TOKEN not in str(result)
    assert calls == [1] and enabled.get("/jobs").json()[0]["status"] == "interrupted"
