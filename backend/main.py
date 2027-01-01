from contextlib import asynccontextmanager, contextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pathlib import Path
from pydantic import BaseModel
from threading import RLock
from typing import Literal
import io
import logging
import os
import yaml

import barcodes
import design as designs
import printers
from auth import BearerAuth, token_digest, token_scope
from builtin_plugins import templates
from discovery import default_subnet, scan
from jobs import JobLog
from i18n import LANGUAGES, AppError, localized, normalize_language
from media import Media
from plugin_api import Plugin, RenderContext
from registry import Registry
from version import __version__

# TUSJ_CONFIG points to another config file, e.g. to try things without touching the real one.
CONFIG_FILE = Path(os.environ.get("TUSJ_CONFIG") or Path(__file__).parent.parent / "config.yaml")
DATA_DIR = Path(os.environ.get("TUSJ_DATA_DIR") or Path(__file__).resolve().parent.parent / "data")
CONFIG_LOCK = RLock()

registry = Registry()
jobs = JobLog(DATA_DIR / "print-history.sqlite3")
logger = logging.getLogger(__name__)
MAX_COPIES = 50


@asynccontextmanager
async def lifespan(app: FastAPI):
    config = load_config()
    app.state.token_digest = token_digest(config)
    app.state.token_scope = token_scope(config)
    jobs.initialize()
    add_shipped_designs(config)
    registry.load()
    registry.configure(config.get("plugins"))
    mcp = config.get("mcp")
    if isinstance(mcp, dict) and mcp.get("enabled") is True:
        from embedded_mcp import serve

        async with serve(app, mcp, load_config=load_config, catalog=label_catalog, registry=registry,
                         preview=make_preview, submit=do_print, max_copies=MAX_COPIES):
            yield
    else:
        yield


app = FastAPI(title="Tusj API", version=__version__, lifespan=lifespan,
              license_info={"name": "MIT", "identifier": "MIT"})

app.add_middleware(BearerAuth)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(AppError)
def app_error_handler(request: Request, exc: AppError):
    return JSONResponse(status_code=exc.status, content={"detail": exc.to_detail()})


def load_config() -> dict:
    with CONFIG_LOCK:
        if CONFIG_FILE.is_dir():
            # What a container runtime leaves behind when config.yaml didn't exist at the first start.
            raise AppError(500, "config_is_directory",
                           f"{CONFIG_FILE} is a directory. Remove it and copy config.example.yaml to config.yaml.",
                           path=str(CONFIG_FILE))
        if not CONFIG_FILE.exists():
            # Start empty; printers can be added from the app, which then creates the file.
            return printers.migrate({})
        with open(CONFIG_FILE, encoding="utf-8") as f:
            try:
                config = yaml.safe_load(f) or {}
            except yaml.YAMLError:
                # YAML parser diagnostics can include the entire token line.
                raise AppError(500, "invalid_config", "Invalid YAML in config.yaml") from None
    # Older configs have a single `printer:`; it is rewritten as `printers:` on the next save.
    return printers.migrate(config)


def save_config(config: dict):
    # Write in place: config.yaml is a single-file bind mount, so it can't be replaced by rename.
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            yaml.safe_dump(config, f, sort_keys=False, allow_unicode=True)
    except OSError as e:
        raise AppError(500, "config_save_failed", f"Could not save config: {e}", reason=str(e))


@contextmanager
def edit_config():
    """Serialize read-modify-write edits to the config within the server process."""
    with CONFIG_LOCK:
        config = load_config()
        yield config
        save_config(config)


def add_shipped_designs(config: dict):
    """Add designs that are new in this version. Premade food and spice jar used to be YAML
    templates: nothing changes for those if YAML templates or the label editor is switched off,
    or if you changed the file. The new ones keep printing on the printer used before."""
    plugins_config = config.get("plugins") or {}
    off = not all((plugins_config.get(p) or {}).get("enabled", True) for p in ("templates", "designs"))
    added = designs.add_examples(skip=set(templates.MOVED_TO_DESIGNS) if off else templates.plugin.changed())
    wanted = {}
    if config["printers"]:
        for name in templates.MOVED_TO_DESIGNS.keys() & set(added):
            old = printers.resolve(config, plugin_id="templates", label_type_id=f"templates.{name}")
            new = printers.resolve(config, plugin_id="designs", label_type_id=f"designs.{name}")
            if old["id"] != new["id"]:
                wanted[f"designs.{name}"] = old["id"]
    if wanted:
        try:
            with edit_config() as current:
                current["label_printers"] = {**printers.label_defaults(current), **wanted}
        except AppError as e:
            logger.error("Could not keep the default printer for %s: %s", ", ".join(wanted), e.message)


@app.get("/languages")
def get_languages():
    return list(LANGUAGES)


# --- Printers ---

@app.get("/printers")
def get_printers():
    return [printers.describe(p) for p in load_config()["printers"]]


@app.get("/printers/options")
def get_printer_options():
    return {"drivers": list(printers.DRIVERS), "models": printers.model_names(), "media": printers.media_options()}


@app.post("/printers")
def add_printer(data: dict):
    printer = printers.validate(data)
    with edit_config() as config:
        printer = {"id": printers.new_id(config, printer["name"]), **printer}
        config["printers"].append(printer)
    return printers.describe(printer)


@app.put("/printers/{printer_id}")
def update_printer(printer_id: str, data: dict):
    with edit_config() as config:
        printer = printers.find(config, printer_id)
        updated = {"id": printer_id, **printers.validate(data)}
        config["printers"][config["printers"].index(printer)] = updated
    return printers.describe(updated)


@app.delete("/printers/{printer_id}")
def delete_printer(printer_id: str):
    with edit_config() as config:
        printer = printers.find(config, printer_id)
        if len(config["printers"]) == 1:
            raise AppError(400, "last_printer", "The last printer can't be removed")
        config["printers"].remove(printer)
        # Remove preferences for the deleted printer before its ID can be reused.
        for plugin_cfg in (config.get("plugins") or {}).values():
            if isinstance(plugin_cfg, dict) and plugin_cfg.get("printer") == printer_id:
                del plugin_cfg["printer"]
        defaults = printers.label_defaults(config)
        for label_type_id in [key for key, value in defaults.items() if value == printer_id]:
            del defaults[label_type_id]
    return {"ok": True}


@app.post("/printers/test")
def test_printer(data: dict):
    """Test a printer as entered in the form (it doesn't have to be saved yet)."""
    printer = {"id": data.get("id") or "test", **printers.validate(data)}
    printers.driver(printer).test()
    return {"ok": True}


class ScanRequest(BaseModel):
    subnet: str = ""


def _scan_default_subnet() -> str:
    for p in load_config()["printers"]:
        if p.get("connection", "").startswith("tcp://"):
            return default_subnet(p["connection"][len("tcp://"):])
    return ""


@app.get("/scan/default")
def scan_default():
    return {"subnet": _scan_default_subnet()}


@app.post("/scan")
def scan_printers(req: ScanRequest):
    subnet = req.subnet or _scan_default_subnet()
    if not subnet:
        raise AppError(400, "subnet_missing", "No subnet given")
    return {"subnet": subnet, "printers": scan(subnet)}


# --- Label types ---

@app.get("/label-types")
def get_label_types():
    return label_catalog()


def label_catalog(*, descriptions=False):
    config = load_config()
    preferences = printers.label_defaults(config)
    out = []
    for lt_id, entry, lt in registry.label_types():
        default = (printers.resolve(config, plugin_id=entry.id, label_type_id=lt_id)
                   if config["printers"] else None)
        preference = preferences.get(lt_id)
        item = {
            "id": lt_id,
            "plugin": entry.id,
            "name": lt.name,
            "icon": lt.icon,
            "fields": lt.fields(),
            "media": {"min_width_mm": lt.media.min_width_mm, "endless": lt.media.endless,
                      "die_cut": lt.media.die_cut, "id": getattr(lt.media, "media_id", None)},
            "printer": default["id"] if default else None,
            "preferred_printer": preference if isinstance(preference, str) else None,
            "media_ok": bool(default) and lt.media.accepts(Media.from_label(default["media"])),
        }
        if descriptions:
            item["description"] = getattr(lt, "description", None) or entry.plugin.description
        out.append(item)
    return out


class LabelPrinterUpdate(BaseModel):
    printer: str | None


@app.put("/label-types/{label_type_id}/printer")
def set_label_printer(label_type_id: str, update: LabelPrinterUpdate):
    registry.label_type(label_type_id)
    label_type_id = registry.current_id(label_type_id)
    with edit_config() as config:
        defaults = printers.label_defaults(config)
        if update.printer is None:
            defaults.pop(label_type_id, None)
        else:
            printers.find(config, update.printer)
            defaults[label_type_id] = update.printer
        if defaults:
            config["label_printers"] = defaults
        else:
            config.pop("label_printers", None)
    return {"printer": update.printer}


@app.get("/label-types/{label_type_id}/search/{field_id}")
def search_label_type(label_type_id: str, field_id: str, q: str = "", lang: str | None = None):
    _, lt = registry.label_type(label_type_id)
    return lt.search(field_id, q, normalize_language(lang))


def render_label(label_type_id: str, values: dict, lang: str, printer_id: str | None):
    label_type_id = registry.current_id(label_type_id)
    entry, lt = registry.label_type(label_type_id)
    printer = printers.resolve(load_config(), printer_id, entry.id, label_type_id=label_type_id)
    media = Media.from_label(printer["media"])
    if not lt.media.accepts(media):
        raise AppError(400, "media_not_supported", f"'{label_type_id}' can't be printed on {media.id} mm labels",
                       media=media.id)
    image = lt.render(values, RenderContext(lang=lang, media=media))
    return lt, printer, media, printers.driver(printer).prepare(image)


@app.post("/preview/{label_type_id}")
def preview_label(label_type_id: str, values: dict, lang: str | None = None, printer: str | None = None):
    _, dimensions, png = make_preview(label_type_id, values, normalize_language(lang), printer)
    headers = {f"X-Label-{k.capitalize()}-Mm": str(v) for k, v in dimensions.items()}
    return Response(png, media_type="image/png", headers=headers)


def make_preview(label_type_id: str, values: dict, lang: str, printer: str | None):
    _, selected, media, image = render_label(label_type_id, values, lang, printer)
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return selected["id"], media.dimensions(image.height), buf.getvalue()


def _finish_job(job_id: int, **outcome) -> bool:
    try:
        jobs.finish(job_id, **outcome)
    except AppError:
        # Submission already happened or was attempted. Preserve its response and never retry it here.
        logger.error("Could not record the final outcome of print job %s", job_id)
        return False
    return True


def do_print(label_type_id: str, values: dict, lang: str, printer: str | None, copies: int) -> dict:
    if not 1 <= copies <= MAX_COPIES:
        raise AppError(400, "invalid_copies", f"Copies must be between 1 and {MAX_COPIES}", max=MAX_COPIES)
    label_type_id = registry.current_id(label_type_id)
    lt, printer_cfg, _, image = render_label(label_type_id, values, lang, printer)
    job_id = jobs.begin(label_type=label_type_id, label_name=lt.name, values=lt.history_values(values),
                        lang=lang, printer=printer_cfg["id"], copies=copies)
    try:
        result = printers.print_image(printer_cfg, image, job_name=label_type_id, copies=copies)
    except AppError as e:
        status = "interrupted" if e.code == "print_outcome_unknown" else None
        if not _finish_job(job_id, status=status, error=e.to_detail()):
            e.params["history_saved"] = False
        raise
    except Exception as exc:
        logger.exception("Unexpected failure submitting print job %s", job_id)
        error = AppError(500, "print_outcome_unknown", "Print outcome is unknown. Check the printer before retrying.")
        if not _finish_job(job_id, status="interrupted", error=error.to_detail()):
            error.params["history_saved"] = False
        raise error from exc
    if not _finish_job(job_id, status=result["status"]):
        result["history_saved"] = False
    return {**result, "printer": printer_cfg["id"], "label_type": localized(lt.name, lang), "copies": copies,
            "job": job_id}


@app.post("/print/{label_type_id}")
def print_label(label_type_id: str, values: dict, lang: str | None = None, printer: str | None = None,
                copies: int = 1):
    return do_print(label_type_id, values, normalize_language(lang), printer, copies)


# --- Label editor ---

def _designs_plugin():
    entry = registry.get("designs")
    if not entry.plugin:
        raise AppError(500, "plugin_broken", "The label editor failed to load", plugin="designs")
    return entry.plugin


@app.get("/designs/meta")
def designs_meta():
    """What the editor can offer: label sizes, data sources with their variables, field types."""
    sources = [{
        "id": ds_id,
        "key": ds.id,
        "plugin": entry.id,
        "name": ds.name,
        "icon": ds.icon,
        "variables": ds.variables(),
    } for ds_id, entry, ds in registry.data_sources()]
    media = [designs.media_info(Media.from_label(m["id"])) for m in printers.media_options()]
    # Any endless tape: the editor draws at the reference width.
    media.append({**designs.media_info(Media.from_label(designs.REFERENCE_MEDIA)), "id": designs.ADAPTIVE_MEDIA,
                  "adaptive": True})
    return {"media": media, "sources": sources, "field_types": list(designs.FIELD_TYPES),
            "element_types": list(designs.ELEMENT_TYPES), "frames": designs.frame_info(),
            "barcodes": [{"id": k, "example": f["example"]} for k, f in barcodes.FORMATS.items()]}


@app.get("/designs/sources/{source_id}/search")
def search_design_source(source_id: str, q: str = "", lang: str | None = None):
    """Search a data source, to preview a design with a real record before publishing it."""
    _, ds = registry.data_source(source_id)
    return ds.search(q, normalize_language(lang)) if q.strip() else []


@app.get("/designs")
def list_designs():
    return designs.list_designs()


@app.get("/designs/{design_id}")
def get_design(design_id: str):
    return designs.load(design_id)


@app.put("/designs/{design_id}")
def save_design(design_id: str, data: dict):
    """Publish a design: from now on it is a label type, designs.<id>."""
    return designs.save(design_id, data)


@app.delete("/designs/{design_id}")
def delete_design(design_id: str):
    designs.delete(design_id)
    return {"ok": True}


class DesignPreview(BaseModel):
    design: dict
    values: dict = {}
    media: str | None = None  # the tape to show a design for any endless tape on
    sample: Literal["typical", "required", "long"] = "typical"  # what to show in fields without a value


def _draft(design: dict) -> dict:
    """Validate a design still being edited: it need not be named until it is saved."""
    if isinstance(design, dict) and not designs.has_text(design.get("name")):
        design = {**design, "name": "untitled"}
    return designs.validate(design)


@app.post("/designs/preview")
def preview_design(req: DesignPreview, lang: str | None = None, as_designed: bool = False):
    """Draw an unsaved design, with sample text for anything not filled in. as_designed=true
    returns the label as seen in the editor: landscape designs not turned for the printer, and
    everything where it was placed even if the length follows the content."""
    lang = normalize_language(lang)
    design = _draft(req.design)
    adaptive = designs.is_adaptive(design)
    media = Media.from_label(req.media) if adaptive and req.media else designs.drawn_on(design)
    plugin = _designs_plugin()
    values = plugin.values_for(design, req.values, lang, sample=req.sample)
    image = designs.render(design, values, media, lang, turn=not as_designed, as_drawn=as_designed,
                           sampled=plugin.sampled(design, req.values))
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    along = image.width if as_designed and design["orientation"] == "landscape" else image.height
    headers = {f"X-Label-{k.capitalize()}-Mm": str(v) for k, v in media.dimensions(along).items()}
    return Response(buf.getvalue(), media_type="image/png", headers=headers)


@app.post("/designs/values")
def design_values(req: DesignPreview, lang: str | None = None):
    """What each placeholder of an unsaved design holds right now (sample text for anything not
    filled in), so the editor can show the data next to its name."""
    lang = normalize_language(lang)
    design = _draft(req.design)
    return _designs_plugin().values_for(design, req.values, lang, sample=True)


# --- Job log ---

@app.get("/jobs")
def get_jobs():
    """The last print jobs, newest first."""
    return jobs.list()


@app.post("/jobs/{job_id}/reprint")
def reprint_job(job_id: int):
    job = jobs.get(job_id)
    if job is None:
        raise AppError(404, "job_not_found", f"Job {job_id} not found", job=job_id)
    if job["status"] == "pending":
        raise AppError(409, "job_pending", "This print job has no recorded outcome yet", job=job_id)
    # Same printer if it still exists, else the label type's default.
    config = load_config()
    printer = job["printer"] if any(p["id"] == job["printer"] for p in config["printers"]) else None
    return do_print(job["label_type"], job["values"], job["lang"], printer, job["copies"])


# --- Health ---

@app.get("/health")
def health():
    """Cheap liveness check for the container: config readable, plugins loaded."""
    config = load_config()
    return {
        "status": "ok",
        "version": __version__,
        "printers": len(config["printers"]),
        "plugin_errors": {e.id: e.error for e in registry.entries.values() if e.error},
    }


@app.get("/printers/status")
def printers_status():
    """Whether each printer answers right now (tests them all at once)."""
    return printers.check_all(load_config()["printers"])


# --- Plugins ---

def _public_settings(entry) -> dict:
    """Settings as shown in the browser: secrets are replaced by whether they are set."""
    out = {}
    for spec in entry.plugin.settings_schema:
        value = entry.settings.get(spec["id"])
        out[spec["id"]] = bool(value) if spec["type"] == "secret" else value
    return out


def _plugin_info(entry, config: dict) -> dict:
    plugin = entry.plugin
    return {
        "id": entry.id,
        "builtin": entry.source == "builtin",
        "enabled": entry.enabled,
        "error": entry.error,
        "name": plugin.name if plugin else entry.id,
        "version": plugin.version if plugin else None,
        "description": plugin.description if plugin else "",
        "settings_schema": plugin.settings_schema if plugin else [],
        "settings": _public_settings(entry) if plugin else {},
        "messages": plugin.messages if plugin else {},
        "checkable": bool(plugin) and type(plugin).check is not Plugin.check,
        # The plugin's chosen default printer, or None for "the first printer".
        "printer": ((config.get("plugins") or {}).get(entry.id) or {}).get("printer"),
    }


@app.get("/plugins")
def get_plugins():
    config = load_config()
    return [_plugin_info(e, config) for e in registry.entries.values()]


class PluginUpdate(BaseModel):
    enabled: bool | None = None
    # Secrets left out or sent as "" keep their saved value.
    settings: dict | None = None
    # A printer id, or null/"" for "the first printer". Left out = unchanged.
    printer: str | None = None


@app.put("/plugins/{plugin_id}")
def update_plugin(plugin_id: str, update: PluginUpdate):
    entry = registry.get(plugin_id)
    if entry.plugin is None:
        raise AppError(400, "plugin_broken", f"Plugin '{plugin_id}' failed to load", plugin=plugin_id)

    with CONFIG_LOCK:
        with edit_config() as config:
            plugins_config = config.get("plugins") or {}
            config["plugins"] = plugins_config
            cfg = plugins_config.setdefault(plugin_id, {})
            if update.enabled is not None:
                cfg["enabled"] = update.enabled
            if update.settings is not None:
                saved = cfg.get("settings") or {}
                for spec in entry.plugin.settings_schema:
                    sid = spec["id"]
                    if sid not in update.settings:
                        continue
                    value = update.settings[sid]
                    if spec["type"] == "secret" and value in ("", None, True):
                        continue
                    saved[sid] = value
                cfg["settings"] = saved
            if "printer" in update.model_fields_set:
                if update.printer:
                    printers.find(config, update.printer)
                    cfg["printer"] = update.printer
                else:
                    cfg.pop("printer", None)

        # Designs that were held back while a plugin was off can be added now.
        add_shipped_designs(config)
        registry.configure(config["plugins"])
        return _plugin_info(registry.get(plugin_id), config)


@app.post("/plugins/{plugin_id}/check")
def check_plugin(plugin_id: str):
    entry = registry.get(plugin_id)
    if not entry.active:
        raise AppError(400, "plugin_inactive", f"Plugin '{plugin_id}' is not active", plugin=plugin_id)
    entry.plugin.check()
    return {"ok": True}
