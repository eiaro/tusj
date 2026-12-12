"""Configured printers: config handling, validation, drivers and one print queue per printer.

Config (config.yaml):

    printers:
      - id: kitchen
        name: Kitchen
        driver: brother_ql          # or "file"
        connection: tcp://192.168.1.100 # tcp://host[:port] | usb://0x04f9:0x209d[/serial] | file:///dev/usb/lp0
        model: QL-820NWB
        media: "62"
    plugins:
      inventree: {printer: kitchen} # default printer per plugin; else the first printer
"""
import ipaddress
import re
import socket
import threading
import unicodedata
from bisect import bisect_left
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from functools import lru_cache
from pathlib import Path

import prent
from PIL import Image

from i18n import AppError
from media import MEDIA_GEOMETRY, Media

PRINTS_DIR = Path(__file__).resolve().parent.parent / "prints"
DRIVERS = ("brother_ql", "file")
NETWORK_PORT = 9100
PRENT_DRIVER = "brother_ql_raster"

HOST_RE = re.compile(r"^(?=.{1,253}$)[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?)*$")
USB_RE = re.compile(r"^usb://0x[0-9a-fA-F]{4}:0x[0-9a-fA-F]{4}(/[\w.-]+)?$")
LP_RE = re.compile(r"^file:///dev/usb/lp\d+$")


# --- Config ---

def migrate(config: dict) -> dict:
    """Turn the old single `printer:` section into a `printers:` list (in place)."""
    if "printers" not in config and isinstance(config.get("printer"), dict):
        old = config.pop("printer")
        config["printers"] = [{
            "id": "default",
            "name": old.get("model", "Printer"),
            "driver": "brother_ql",
            "connection": f"tcp://{old['ip']}",
            "model": old.get("model", "QL-820NWB"),
            "media": str(old.get("label", "62")),
        }]
    config.setdefault("printers", [])
    return config


def find(config: dict, printer_id: str) -> dict:
    for p in config["printers"]:
        if p["id"] == printer_id:
            return p
    raise AppError(404, "printer_not_found", f"Printer '{printer_id}' not found", printer=printer_id)


def label_defaults(config: dict) -> dict:
    defaults = config.get("label_printers")
    return defaults if isinstance(defaults, dict) else {}


def resolve(config: dict, printer_id: str | None = None, plugin_id: str | None = None,
            *, label_type_id: str | None = None) -> dict:
    """Resolve explicit selection, label preference, plugin preference, then the first printer."""
    if printer_id is not None:
        return find(config, printer_id)
    if not config["printers"]:
        raise AppError(400, "no_printer", "No printer is set up")
    plugin_config = (config.get("plugins") or {}).get(plugin_id) or {}
    for wanted in (label_defaults(config).get(label_type_id), plugin_config.get("printer")):
        if isinstance(wanted, str):
            for printer in config["printers"]:
                if printer["id"] == wanted:
                    return printer
    return config["printers"][0]


def _slug(name: str) -> str:
    name = name.lower().replace("æ", "ae").replace("ø", "o").replace("å", "a")
    name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", name).strip("-") or "printer"


def new_id(config: dict, name: str) -> str:
    base, taken = _slug(name), {p["id"] for p in config["printers"]}
    candidate, n = base, 2
    while candidate in taken:
        candidate, n = f"{base}-{n}", n + 1
    return candidate


def validate_network_address(address: str) -> str:
    """host[:port] where host is an IPv4 address or hostname."""
    address = address.strip()
    host, _, port = address.partition(":")
    if "/" in address or not host:
        raise AppError(400, "invalid_host", f"Not a valid IP address or hostname: '{address}'")
    if port and not (port.isdigit() and 0 < int(port) < 65536):
        raise AppError(400, "invalid_port", f"Invalid port: '{port}'")
    try:
        ipaddress.IPv4Address(host)
    except ValueError:
        if not HOST_RE.match(host) or host.replace(".", "").isdigit():
            raise AppError(400, "invalid_host", f"Not a valid IP address or hostname: '{host}'")
    return address


def validate(data: dict) -> dict:
    """Check and normalise a printer as submitted from the settings page (without id)."""
    name = str(data.get("name") or "").strip()
    if not name:
        raise AppError(400, "printer_name_required", "The printer needs a name")
    driver = data.get("driver")
    if driver not in DRIVERS:
        raise AppError(400, "unknown_driver", f"Unknown printer driver '{driver}'", driver=str(driver))
    media = str(data.get("media") or "")
    Media.from_label(media)  # raises unknown_media
    out = {"name": name, "driver": driver, "media": media}

    if driver == "brother_ql":
        model = data.get("model")
        if not isinstance(model, str):
            raise AppError(400, "unknown_model", f"Unknown printer model '{model}'", model=str(model))
        connection = str(data.get("connection") or "").strip()
        if connection.startswith("tcp://"):
            connection = "tcp://" + validate_network_address(connection[len("tcp://"):])
        elif not (USB_RE.match(connection) or LP_RE.match(connection)):
            raise AppError(400, "invalid_connection", f"Invalid connection '{connection}'", connection=connection)
        out.update(model=model, connection=connection)
        BrotherQLDriver(out)._printer()
    return out


# --- Options for the settings page ---

def model_names() -> list[str]:
    return [m.identifier for m in prent.list_models(PRENT_DRIVER)]


def _stock(label_id: str) -> str:
    return "38x90" if label_id == "39x90" else label_id


@lru_cache(maxsize=1)
def _brother_stocks() -> frozenset[str]:
    return frozenset(stock.identifier for model in model_names()
                     for stock in prent.list_media(PRENT_DRIVER, model))


def media_options() -> list[dict]:
    # These options also serve PNG printers and the design editor.
    return [
        {"id": label_id, "tape_mm": width, "length_mm": length, "endless": length is None,
         "two_color": two_color, "supported": _stock(label_id) in _brother_stocks()}
        for label_id, (width, length, _, _, _, two_color) in MEDIA_GEOMETRY.items()
    ]


def describe(cfg: dict) -> dict:
    """A printer as sent to the browser, with its media details."""
    media = Media.from_label(cfg["media"])
    return {**cfg, "media_info": {"id": media.id, "tape_mm": media.tape_mm, "endless": media.endless}}


# --- Drivers ---

class Driver:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.media = Media.from_label(cfg["media"])

    def prepare(self, image: Image.Image) -> Image.Image:
        """Adjust a rendered label to what the printer can actually print. Used for both the
        preview and the print, so the preview shows what comes out."""
        return image

    def print(self, image: Image.Image, job_name: str, copies: int = 1) -> dict:
        raise NotImplementedError

    def test(self) -> None:
        """Raise AppError if the printer can't be reached."""


@lru_cache(maxsize=512)
def _minimum_length(model: str, stock: str) -> int:
    # The Python binding pads continuous stock but doesn't expose the minimum.
    # Blank pages are identical until the first row beyond that padding.
    printer = prent.Printer(driver=PRENT_DRIVER, model=model, media=stock)

    def blank(rows):
        return printer.prepare(Image.new("L", (1, rows), 255)).payload

    shortest = blank(1)
    upper = 2
    while blank(upper) == shortest:
        upper *= 2
    return bisect_left(range(1, upper + 1), True, key=lambda n: blank(n) != shortest)


class BrotherQLDriver(Driver):
    def _printer(self) -> prent.Printer:
        model, connection = self.cfg["model"], self.cfg["connection"]
        if connection.startswith("tcp://") and ":" not in connection[6:]:
            connection += f":{NETWORK_PORT}"
        try:
            # Direct USB needs to claim the printer interface even when Linux
            # has automatically bound usblp. Device-file queues keep usblp.
            return prent.Printer(driver=PRENT_DRIVER, model=model, media=_stock(self.media.id),
                                 connection=connection, detach_usb_kernel_driver=connection.startswith("usb://"))
        except prent.UnsupportedModelError as e:
            raise AppError(400, "unknown_model", f"Unknown printer model '{model}'", model=model) from e
        except prent.UnsupportedMediaError as e:
            raise self._incompatible_media(str(e)) from e
        except prent.ConfigurationError as e:
            raise AppError(400, "invalid_connection", str(e), connection=connection) from e

    def _incompatible_media(self, reason: str) -> AppError:
        model = self.cfg["model"]
        return AppError(400, "printer_media_incompatible",
                        f"Label type '{self.media.id}' is incompatible with printer '{model}': {reason}",
                        media=self.media.id, model=model, reason=reason)

    def prepare(self, image):
        # Keep Tusj's color preview and center short labels at the SDK's minimum.
        model = self._printer().model.identifier
        if not self.media.endless:
            return image
        try:
            min_length = _minimum_length(model, _stock(self.media.id))
        except prent.PrentError as e:
            raise AppError(400, "print_preparation_failed", str(e), reason=str(e)) from e
        if image.height >= min_length:
            return image
        padded = Image.new("RGB", (image.width, min_length), "white")
        padded.paste(image, (0, (min_length - image.height) // 2))
        return padded

    def _unreachable(self, e: Exception) -> AppError:
        return AppError(502, "printer_unreachable", f"Could not reach printer at {self.cfg['connection']}: {e}",
                        address=self.cfg["connection"].removeprefix("tcp://"), reason=str(e))

    def print(self, image, job_name, copies=1):
        printer = self._printer()
        try:
            cutter = prent.PrintOption.CUTTING in printer.capabilities.selectable_options
            job = printer.prepare(image, prent.PrintOptions(
                copies=copies, cut=prent.CutMode.EACH_LABEL if cutter else None, threshold=180,
            ))
        except prent.PrentError as e:
            raise AppError(400, "print_preparation_failed", str(e), reason=str(e)) from e
        try:
            result = printer.submit(job)
        except prent.AmbiguousSubmissionError as e:
            raise self._unknown_outcome(e) from e
        except prent.ConfigurationError as e:
            raise AppError(400, "invalid_connection", str(e), connection=self.cfg["connection"]) from e
        except prent.PrentError as e:
            raise self._unreachable(e) from e

        if result.outcome == prent.PrintOutcome.FAILED:
            errors = str(result.detail or "an error") + ". Check the printer before retrying"
            raise AppError(502, "printer_error", f"The printer reported: {errors}", errors=errors)
        if result.outcome == prent.PrintOutcome.PRINTED:
            return {"status": "printed"}
        if result.outcome == prent.PrintOutcome.SENT:
            return {"status": "sent"}
        raise self._unknown_outcome(result.detail)

    @staticmethod
    def _unknown_outcome(error: prent.PrentError | None) -> AppError:
        message = "Print outcome is unknown. Check the printer before retrying."
        if error is not None:
            message = f"{message} {error}"
        return AppError(502, "print_outcome_unknown", message)

    def test(self):
        printer = self._printer()
        connection = self.cfg["connection"]
        if connection.startswith("file://"):
            path = Path(connection.removeprefix("file://"))
            if not path.exists():
                raise self._unreachable(FileNotFoundError(str(path)))
            return
        try:
            if connection.startswith("tcp://"):
                # Raw print servers need only accept a socket, not answer status queries.
                host, _, port = connection[6:].partition(":")
                with socket.create_connection((host, int(port or NETWORK_PORT)), timeout=5):
                    return
            printer.status()
        except prent.StatusUnavailableError as e:
            raise AppError(502, "usb_unavailable", f"USB is not available: {e}", reason=str(e)) from e
        except (OSError, prent.PrentError) as e:
            raise self._unreachable(e) from e


class FileDriver(Driver):
    """Saves labels as PNG files in prints/<printer id>/ instead of printing them."""

    def print(self, image, job_name, copies=1):
        folder = PRINTS_DIR / self.cfg["id"]
        folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        # One image, with the number of copies in the name rather than identical files.
        suffix = f"_x{copies}" if copies > 1 else ""
        path = folder / f"{stamp}_{_slug(job_name)}{suffix}.png"
        image.save(path)
        return {"status": "saved", "file": str(path.relative_to(PRINTS_DIR.parent))}


def driver(cfg: dict) -> Driver:
    return {"brother_ql": BrotherQLDriver, "file": FileDriver}[cfg["driver"]](cfg)


# One lock per printer: concurrent jobs to the same printer go one at a time.
_locks: dict[str, threading.Lock] = defaultdict(threading.Lock)
_locks_guard = threading.Lock()


def print_image(cfg: dict, image: Image.Image, job_name: str, copies: int = 1) -> dict:
    with _locks_guard:
        lock = _locks[cfg["id"]]
    with lock:
        return driver(cfg).print(image, job_name, copies)


def check_all(configs: list[dict]) -> list[dict]:
    """Test every printer at once: [{id, ok, error}] where error is a coded error detail."""
    def check(cfg):
        try:
            driver(cfg).test()
            return {"id": cfg["id"], "ok": True, "error": None}
        except AppError as e:
            return {"id": cfg["id"], "ok": False, "error": e.to_detail()}

    with ThreadPoolExecutor(max_workers=max(1, len(configs))) as pool:
        return list(pool.map(check, configs))
