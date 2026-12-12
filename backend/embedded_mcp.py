"""Optional Streamable HTTP adapter for the same services used by the REST API."""
import base64
from contextlib import asynccontextmanager
import json

from mcp import types
from mcp.server import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel, Field, ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.routing import Route

import printers
from i18n import AppError, normalize_language


class Empty(BaseModel, extra="forbid", strict=True):
    pass


class Lookup(Empty):
    label_type: str
    field: str
    query: str = ""
    lang: str = "en"


class Label(Empty):
    label_type: str
    values: dict
    printer: str | None = None
    lang: str = "en"


def printer_catalog(config):
    configured = config["printers"]
    available = {p["id"]: p["ok"] for p in printers.check_all(configured)}
    media = {m["id"]: m for m in printers.media_options()}
    return {"printers": [
        {"id": p["id"], "name": p["name"], "model": p.get("model"), "driver": p["driver"],
         "media": media.get(str(p["media"]), {"id": str(p["media"])}),
         "default": i == 0, "available": available[p["id"]]}
        for i, p in enumerate(configured)
    ]}


def tool_error(code, **details):
    payload = {"code": code, **details}
    return types.CallToolResult(isError=True, structuredContent=payload,
                                content=[types.TextContent(type="text", text=json.dumps(payload))])


def build_server(load_config, catalog, registry, preview, submit, max_copies):
    server = Server("Tusj")

    class Print(Label):
        copies: int = Field(default=1, ge=1, le=max_copies)

    def list_label_types():
        """List active labels, field specs (including lookup fields), media and resolved printer defaults."""
        labels = catalog(descriptions=True)
        for label in labels:
            label["fields"] = [f for f in label["fields"] if not f.get("sensitive")]
        return {"label_types": labels}

    def list_printers():
        """List configured printers, availability, media dimensions in mm and the system default."""
        return printer_catalog(load_config())

    def search_label_options(label_type, field, query, lang):
        """Search a lookup field. Use the option value as the field value for preview or print."""
        _, label = registry.label_type(label_type)
        if not any(f["id"] == field and f["type"] == "lookup" and not f.get("sensitive")
                   for f in label.fields()):
            return tool_error("invalid_lookup_field")
        options = label.search(field, query, normalize_language(lang))
        return {"options": [{k: o[k] for k in ("value", "label", "description", "icon") if k in o}
                            for o in options]}

    def preview_label(label_type, values, printer, lang):
        """Render a PNG with physical dimensions in mm without submitting a print job."""
        selected, dimensions, png = preview(label_type, values, normalize_language(lang), printer)
        info = {"printer": selected, "dimensions_mm": dimensions}
        return [types.TextContent(type="text", text=json.dumps(info)),
                types.ImageContent(type="image", mimeType="image/png", data=base64.b64encode(png).decode())], info

    def print_label(label_type, values, printer, lang, copies):
        """Submit once. Sent does not confirm physical printing. Never automatically retry an uncertain result."""
        result = submit(label_type, values, normalize_language(lang), printer, copies)
        return {k: result[k] for k in ("job", "printer", "copies", "status", "history_saved") if k in result}

    tools = {fn.__name__: (fn, model) for fn, model in [
        (list_label_types, Empty), (list_printers, Empty), (search_label_options, Lookup),
        (preview_label, Label), (print_label, Print),
    ]}

    @server.list_tools()
    async def list_tools():
        return [
            types.Tool(name=name, description=fn.__doc__, inputSchema=model.model_json_schema(),
                       annotations=types.ToolAnnotations(readOnlyHint=fn is not print_label,
                                                         destructiveHint=fn is print_label,
                                                         idempotentHint=fn is not print_label,
                                                         openWorldHint=True))
            for name, (fn, model) in tools.items()
        ]

    @server.call_tool(validate_input=False)
    async def call_tool(name, arguments):
        if name not in tools:
            return tool_error("unknown_tool")
        fn, model = tools[name]
        try:
            # Validate with the same model that generated the tool schema. Don't echo raw inputs.
            args = model.model_validate(arguments)
        except ValidationError as exc:
            return tool_error("invalid_arguments", fields=[e["loc"] for e in exc.errors()])
        try:
            return await run_in_threadpool(fn, **args.model_dump())
        except AppError as exc:
            # Printer errors can contain addresses and plugin exceptions can include credentials.
            if exc.code == "print_outcome_unknown":
                return tool_error(exc.code, message="Check the printer and job history. Do not retry automatically.")
            details = {k: exc.params[k] for k in ("field", "history_saved") if k in exc.params}
            return tool_error(exc.code, **details)
        except Exception:
            return tool_error("tool_failed")

    return server


class Endpoint:
    def __init__(self, manager):
        self.manager = manager

    async def __call__(self, scope, receive, send):
        await self.manager.handle_request(scope, receive, send)


@asynccontextmanager
async def serve(app, config, **services):
    extra = config.get("allowed_hosts", [])
    if not isinstance(extra, list) or not all(isinstance(h, str) and h and "*" not in h for h in extra):
        raise ValueError("mcp.allowed_hosts must be a list of exact host:port values")
    hosts = ["localhost:8000", "127.0.0.1:8000", "[::1]:8000", *extra]
    security = TransportSecuritySettings(allowed_hosts=hosts, allowed_origins=[f"http://{h}" for h in hosts])
    manager = StreamableHTTPSessionManager(build_server(**services), stateless=True, json_response=True,
                                          security_settings=security)
    route = Route("/mcp", Endpoint(manager), methods=["POST"])
    async with manager.run():
        app.router.routes.append(route)
        try:
            yield
        finally:
            app.router.routes.remove(route)
