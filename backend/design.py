"""Designs made in the label editor: a label of a fixed size with elements placed in mm.

A design is stored as designs/<id>.json:

    {
      "name": {"en": "Part", "nb": "Del"},
      "icon": "🔩",
      "media": "62",               # Tusj media ID the design is made for
      "length_mm": 29,             # label length on endless tape (die-cut labels have their own)
      "orientation": "portrait",   # or "landscape": drawn sideways, e.g. text along narrow tape
      "source": "inventree.part",  # optional data source (plugin id . source id)
      "fields": [ {id, type, label, required, ...} ],   # filled in when printing
      "elements": [ {type, x, y, w, h, ...} ]           # mm from the top left of the label
    }

On endless tape a design can also follow its content and its tape:

      "auto_length": true          # the label ends where the content ends; length_mm is the
                                   # length it is drawn at, and sets the margin at the bottom
      "media": "endless"           # any endless tape: drawn at 62 mm and scaled to the tape in
                                   # use, with a smallest readable text size. Always auto_length.

With auto_length, text can use "fit": "grow": it shrinks to "min_size" points to stay on one line,
then wraps and pushes what is below it down. Elements that are left out close the gap they leave,
and boxes stretch with what they surround.

A "frame" element ({"type": "frame", "style": "simple" | "double" | "ornate"}) has no position: it
always runs along the edges of the label, whatever its size.

A "barcode" element has a "format" ("code128", "ean13" or "ean8"), "data" and "show_text". Its
quiet zones are inside the box, and data that isn't valid in the format is an error.

Text in elements may use placeholders: {title} for a field, {part.name} for a data source
variable, {today}. An element is left out when a placeholder it uses is empty (an optional field
left blank), so "Allergens: {allergens}" disappears without allergens. Fixed text can be one
string or one per language: {"en": "Made {made}", "nb": "Laget {made}"}. The label is drawn here, in the backend, for both the editor preview and the
print, so what the editor shows is what comes out of the printer.
"""
import json
import logging
import os
import re
import shutil
from pathlib import Path

from PIL import Image, ImageDraw

import barcodes
import layout
import symbols
from i18n import AppError, localized
from media import DOTS_PER_MM, Media

logger = logging.getLogger(__name__)

DESIGNS_DIR = Path(os.environ.get("TUSJ_DESIGNS") or Path(__file__).resolve().parent.parent / "designs")
EXAMPLES_DIR = Path(__file__).resolve().parent / "example_designs"   # shipped in the image
EXAMPLES_SEEN = ".examples"  # in DESIGNS_DIR: examples already offered once, one name per line

ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
FIELD_ID_RE = re.compile(r"^[a-z_][a-z0-9_]{0,31}$")
PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z_][\w.]*)\}")

FIELD_TYPES = ("text", "number", "date", "date-presets", "select", "allergens")
ELEMENT_TYPES = ("text", "qr", "barcode", "symbol", "rect", "frame")
FRAME_STYLES = ("simple", "double", "ornate")
ORIENTATIONS = ("portrait", "landscape")
ALIGN = ("left", "center", "right")
VALIGN = ("top", "middle", "bottom")

ADAPTIVE_MEDIA = "endless"   # a design for any endless tape...
REFERENCE_MEDIA = "62"       # ...is drawn at this width
MAX_LENGTH_MM = 1000

PT_TO_PX = 300 / 72          # font sizes are in points, at the printer's 300 dpi
MIN_SHRINK_PX = 16           # text that is shrunk to fit never gets smaller than this (~1.4 mm)
LINE_HEIGHT = 1.15


def _invalid(message: str) -> AppError:
    return AppError(400, "invalid_design", message, reason=message)


# --- Storage ---

def _path(design_id: str) -> Path:
    if not ID_RE.match(design_id or ""):
        raise AppError(400, "invalid_design_id", f"Invalid design id '{design_id}'", id=str(design_id))
    return DESIGNS_DIR / f"{design_id}.json"


def list_designs() -> list[dict]:
    if not DESIGNS_DIR.is_dir():
        return []
    out = []
    for path in sorted(DESIGNS_DIR.glob("*.json")):
        if not ID_RE.match(path.stem):
            continue
        try:
            out.append({"id": path.stem, **json.loads(path.read_text(encoding="utf-8"))})
        except (OSError, ValueError):
            continue  # a broken file is skipped rather than taking the list down
    return out


def load(design_id: str) -> dict:
    path = _path(design_id)
    if not path.is_file():
        raise AppError(404, "design_not_found", f"Design '{design_id}' not found", id=design_id)
    return {"id": design_id, **json.loads(path.read_text(encoding="utf-8"))}


def save(design_id: str, design: dict) -> dict:
    path = _path(design_id)
    design = validate(design)
    try:
        DESIGNS_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(design, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError as e:
        raise AppError(500, "design_save_failed", f"Could not save design: {e}", reason=str(e))
    return {"id": design_id, **design}


def examples_seen() -> set[str]:
    """Ids of the shipped designs that have been added here, also those deleted since."""
    try:
        return {Path(name).stem for name in (DESIGNS_DIR / EXAMPLES_SEEN).read_text(encoding="utf-8").split()}
    except OSError:
        return set()


def add_examples(skip: set[str] = frozenset()) -> list[str]:
    """Copy shipped example designs into DESIGNS_DIR the first time each one is seen, so new
    examples show up after an update but one you deleted or changed is left alone. Those in
    `skip` are left for a later start. Returns the ids of the designs added now."""
    added = []
    examples = sorted(EXAMPLES_DIR.glob("*.json")) if EXAMPLES_DIR.is_dir() else []
    if not examples:
        return added
    seen_file = DESIGNS_DIR / EXAMPLES_SEEN
    try:
        seen = set(seen_file.read_text(encoding="utf-8").split()) if seen_file.is_file() else set()
        new = [e for e in examples if e.name not in seen and e.stem not in skip]
        if not new:
            return added
        DESIGNS_DIR.mkdir(parents=True, exist_ok=True)
        for example in new:
            target = DESIGNS_DIR / example.name
            if not target.exists():
                shutil.copyfile(example, target)
                added.append(example.stem)
        seen_file.write_text("".join(f"{n}\n" for n in sorted(seen | {e.name for e in new})), encoding="utf-8")
    except OSError:
        logger.exception("Could not add example designs to %s", DESIGNS_DIR)
    return added


def delete(design_id: str) -> None:
    path = _path(design_id)
    if not path.is_file():
        raise AppError(404, "design_not_found", f"Design '{design_id}' not found", id=design_id)
    path.unlink()


# --- Validation ---

def has_text(value) -> bool:
    """True for non-blank text, or a {language: text} map with at least one non-blank entry."""
    if isinstance(value, str):
        return bool(value.strip())
    return isinstance(value, dict) and bool(value) and all(isinstance(v, str) for v in value.values()) \
        and any(v.strip() for v in value.values())


def _text(value, what: str) -> str | dict:
    if has_text(value):
        return value
    raise _invalid(f"{what} must be text or a {{language: text}} map")


def _number(el: dict, key: str, lo: float, hi: float, default=None) -> float:
    value = el.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not lo <= value <= hi:
        raise _invalid(f"'{key}' must be a number between {lo} and {hi}")
    return value


def _choice(el: dict, key: str, choices: tuple, default: str) -> str:
    value = el.get(key, default)
    if value not in choices:
        raise _invalid(f"'{key}' must be one of {', '.join(choices)}")
    return value


def _validate_field(spec: dict) -> dict:
    if not isinstance(spec, dict):
        raise _invalid("Each field must be an object")
    fid = spec.get("id")
    if not isinstance(fid, str) or not FIELD_ID_RE.match(fid) or fid == "today":
        raise _invalid(f"Invalid field id '{fid}' (lowercase letters, digits and _)")
    if spec.get("type") not in FIELD_TYPES:
        raise _invalid(f"Field '{fid}' has an unknown type '{spec.get('type')}'")
    out = {**spec, "label": _text(spec.get("label"), f"The label of field '{fid}'"),
           "required": bool(spec.get("required", False))}
    if spec["type"] == "date-presets":
        presets = spec.get("presets") or []
        if not presets or not all(isinstance(p, str) and re.match(r"^\+\d+[dwmy]$", p) for p in presets):
            raise _invalid(f"Field '{fid}' needs presets like +3d, +1w, +1m, +1y")
    if spec["type"] == "select":
        options = spec.get("options") or []
        if not options or not all(isinstance(o, dict) and o.get("value") for o in options):
            raise _invalid(f"Field '{fid}' needs options")
    return out


def _validate_element(el: dict, frame: tuple[float, float], auto_length: bool = False) -> dict:
    if not isinstance(el, dict) or el.get("type") not in ELEMENT_TYPES:
        raise _invalid(f"Unknown element type '{el.get('type') if isinstance(el, dict) else el}'")
    if el["type"] == "frame":  # follows the edges of the label, so it has no position
        return {**{k: v for k, v in el.items() if k not in ("x", "y", "w", "h")},
                "style": _choice(el, "style", FRAME_STYLES, "simple")}
    fw, fh = frame
    out = dict(el)
    out["x"] = _number(el, "x", -fw, fw)
    out["y"] = _number(el, "y", -fh, fh)
    out["w"] = _number(el, "w", 0.1, 2 * fw)
    out["h"] = _number(el, "h", 0.1, 2 * fh)
    kind = el["type"]
    if kind == "text":
        if "text" in el and not (isinstance(el["text"], str) or (
                isinstance(el["text"], dict) and all(isinstance(v, str) for v in el["text"].values()))):
            raise _invalid("'text' must be text or a {language: text} map")
        out["size"] = _number(el, "size", 4, 300, 12)
        out["bold"] = bool(el.get("bold", False))
        out["align"] = _choice(el, "align", ALIGN, "left")
        out["valign"] = _choice(el, "valign", VALIGN, "top")
        out["fit"] = _choice(el, "fit", ("shrink", "none", "grow"), "shrink")
        if out["fit"] == "grow":
            if not auto_length:
                raise _invalid("'fit': 'grow' needs a label whose length follows the content")
            out["min_size"] = _number(el, "min_size", 4, 300, out["size"])
    elif kind == "qr":
        if not isinstance(el.get("data", ""), str):
            raise _invalid("'data' must be text")
    elif kind == "barcode":
        out["format"] = _choice(el, "format", tuple(barcodes.FORMATS), "code128")
        out["show_text"] = bool(el.get("show_text", True))
        data = el.get("data", "")
        if not isinstance(data, str):
            raise _invalid("'data' must be text")
        if data.strip() and not PLACEHOLDER_RE.search(data):
            barcodes.encode(out["format"], data.strip())  # can be checked before it is printed
    elif kind == "symbol":
        if not isinstance(el.get("value", ""), str):
            raise _invalid("'value' must be text")
    elif kind == "rect":
        out["stroke"] = _number(el, "stroke", 0, 20, 0.5)
        out["radius"] = _number(el, "radius", 0, 50, 0)
        out["fill"] = bool(el.get("fill", False))
    return out


def validate(design: dict) -> dict:
    """Check a design as submitted by the editor; returns it normalised (without id)."""
    if not isinstance(design, dict):
        raise _invalid("A design must be an object")
    design = {k: v for k, v in design.items() if k != "id"}
    out = {"name": _text(design.get("name"), "The name"), "icon": str(design.get("icon") or "🏷️")[:8]}

    adaptive = is_adaptive(design)
    media = drawn_on(design)
    out["media"] = ADAPTIVE_MEDIA if adaptive else media.id
    if media.endless:
        out["length_mm"] = _number(design, "length_mm", 5, MAX_LENGTH_MM)
    out["orientation"] = _choice(design, "orientation", ORIENTATIONS, "portrait")
    auto_length = adaptive or bool(design.get("auto_length", False))
    if auto_length:
        if not media.endless:
            raise _invalid("Only endless labels can follow the length of the content")
        if out["orientation"] != "portrait":
            raise _invalid("A label that runs along the tape can't follow the length of the content")
        out["auto_length"] = True

    source = design.get("source") or None
    if source is not None and not (isinstance(source, str) and re.match(r"^[\w-]+\.[\w-]+$", source)):
        raise _invalid(f"Invalid data source '{source}'")
    out["source"] = source

    fields = design.get("fields") or []
    if not isinstance(fields, list):
        raise _invalid("'fields' must be a list")
    out["fields"] = [_validate_field(f) for f in fields]
    ids = [f["id"] for f in out["fields"]] + ([source.split(".", 1)[1]] if source else [])
    if len(ids) != len(set(ids)):
        raise _invalid("Field ids must be unique (and differ from the data source)")

    elements = design.get("elements") or []
    if not isinstance(elements, list):
        raise _invalid("'elements' must be a list")
    frame = frame_mm({**out}, media)
    out["elements"] = [_validate_element(e, frame, auto_length) for e in elements]
    return out


# --- Geometry ---

def is_adaptive(design: dict) -> bool:
    """True for a design that fits any endless tape."""
    return design.get("media") == ADAPTIVE_MEDIA


def drawn_on(design: dict) -> Media:
    """The label size the coordinates of a design refer to."""
    return Media.from_label(REFERENCE_MEDIA if is_adaptive(design) else str(design.get("media") or ""))


def frame_mm(design: dict, media: Media) -> tuple[float, float]:
    """Width and height of the label in mm as the editor shows it (after orientation)."""
    across = media.width_px / DOTS_PER_MM
    along = design["length_mm"] if media.endless else media.height_px / DOTS_PER_MM
    return (along, across) if design.get("orientation") == "landscape" else (across, along)


def frame_info() -> list[dict]:
    """The frame styles, with the room each takes along the edges of a 62 mm label."""
    reference = layout.Scale(layout.REFERENCE_WIDTH)
    return [{"id": style, "padding_mm": round(layout.border_padding(style, reference) / DOTS_PER_MM, 2)}
            for style in FRAME_STYLES]


def media_info(media: Media) -> dict:
    return {
        "id": media.id,
        "tape_mm": media.tape_mm,
        "printable_mm": round(media.width_px / DOTS_PER_MM, 2),
        "endless": media.endless,
        "length_mm": None if media.endless else round(media.height_px / DOTS_PER_MM, 2),
        "two_color": media.two_color,
    }


# --- Rendering ---

def fill(text: str, values: dict[str, str]) -> str | None:
    """Replace {placeholders}. Unknown ones are left as they are, so typos show on the label;
    None if a known one is empty (the element is then left out)."""
    used = [m.group(1) for m in PLACEHOLDER_RE.finditer(text)]
    if any(name in values and not values[name] for name in used):
        return None
    return PLACEHOLDER_RE.sub(lambda m: values.get(m.group(1), m.group(0)), text)


def _px(mm: float, scale: float = 1) -> int:
    return round(mm * DOTS_PER_MM * scale)


def _box(el: dict, scale: float = 1) -> tuple[int, int, int, int]:
    """x, y, width and height of an element in pixels, where it is drawn in the design."""
    return tuple(_px(el[k], scale) for k in ("x", "y", "w", "h"))


def _text_layout(draw, text: str, role: str, size_px: int, width: int):
    fnt = layout.font(role, size_px)
    lines = []
    for paragraph in text.split("\n"):
        lines.extend(layout.wrap(draw, paragraph, fnt, width) or [""])
    ascent, descent = fnt.getmetrics()
    line_h = round((ascent + descent) * LINE_HEIGHT)
    height = line_h * (len(lines) - 1) + ascent + descent
    return fnt, lines, line_h, height


def _fit_text(el: dict, text: str, w: int, h: int, scale: float = 1, smallest: int = 1):
    """Font, lines, line height and total height of a text, sized as its `fit` says.
    `smallest` keeps text readable when a design is scaled down to narrow tape."""
    draw = ImageDraw.Draw(Image.new("L", (1, 1)))
    role = layout.FONT_BOLD if el.get("bold") else layout.FONT_REGULAR
    size = max(smallest, round(el.get("size", 12) * PT_TO_PX * scale))
    step = max(1, size // 30)
    fit = el.get("fit", "shrink")
    result = _text_layout(draw, text, role, size, w)
    if fit == "shrink":
        while result[3] > h and size - step >= max(MIN_SHRINK_PX, smallest):
            size -= step
            result = _text_layout(draw, text, role, size, w)
    elif fit == "grow":
        # One line (per line typed) if it fits at min_size or more, else wrapped at min_size.
        low = min(size, max(smallest, round(el.get("min_size", el.get("size", 12)) * PT_TO_PX * scale)))
        wanted = text.count("\n") + 1
        while len(result[1]) > wanted and size > low:
            size = max(low, size - step)
            result = _text_layout(draw, text, role, size, w)
    return result


def _draw_text(img: Image.Image, el: dict, fitted, box):
    x, y, w, h = box
    fnt, lines, line_h, height = fitted
    # Drawn into a mask of the box, so text that doesn't fit is clipped to it.
    mask = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(mask)
    valign = el.get("valign", "top")
    top = 0 if valign == "top" else (h - height) // 2 if valign == "middle" else h - height
    for i, line in enumerate(lines):
        width = draw.textlength(line, font=fnt)
        align = el.get("align", "left")
        left = 0 if align == "left" else (w - width) / 2 if align == "center" else w - width
        draw.text((left, top + i * line_h), line, font=fnt, fill=255)
    img.paste("black", (x, y), mask)


def _paste_centered(img: Image.Image, box, picture: Image.Image):
    x, y, w, h = box
    img.paste(picture, (x + (w - picture.width) // 2, y + (h - picture.height) // 2))


def _draw_qr(img: Image.Image, data: str, box):
    size = min(box[2], box[3])
    try:
        qr = layout.qr_image(data, size)
    except ValueError:
        raise AppError(400, "qr_too_small", "The QR code has too much data for its size; make it larger",
                       size_mm=round(size / DOTS_PER_MM, 1))
    _paste_centered(img, box, qr)


def _draw_barcode(img: Image.Image, el: dict, data: str, box, sampled: set[str]):
    def draw(text):
        return barcodes.image(el["format"], text, box[2], box[3], el["show_text"])

    try:
        picture = draw(data)
    except AppError:
        # Sample text in the editor is rarely a valid barcode; show one that is.
        if not sampled & set(PLACEHOLDER_RE.findall(el["data"])):
            raise
        picture = draw(barcodes.FORMATS[el["format"]]["example"])
    img.paste(picture, box[:2])


def _draw_symbol(img: Image.Image, value: str, box):
    _paste_centered(img, box, symbols.symbol_image(value, max(1, min(box[2], box[3]))))


def _draw_rect(img: Image.Image, el: dict, box, scale: float = 1):
    draw = ImageDraw.Draw(img)
    x, y, w, h = box
    corners = (x, y, x + max(1, w) - 1, y + max(1, h) - 1)
    stroke = max(1, _px(el.get("stroke", 0.5), scale)) if el.get("stroke", 0.5) > 0 else 0
    radius = _px(el.get("radius", 0), scale)
    if el.get("fill"):
        draw.rounded_rectangle(corners, radius=radius, fill="black")
    elif stroke:
        draw.rounded_rectangle(corners, radius=radius, outline="black", width=stroke)


def _flow(elements: list[dict], heights: list[int | None], length_mm: float, scale: float):
    """Place elements down the label when its length follows the content.

    `heights` are the heights in pixels they need now, None for those left out. Returns the new
    (top, height) of each and the length of the label. Everything keeps its distance to what is
    directly above it, so a design where nothing grows or disappears comes out as it is drawn.
    """
    n = len(elements)
    y0 = [el["y"] for el in elements]
    y1 = [el["y"] + el["h"] for el in elements]
    order = sorted(range(n), key=lambda i: y0[i])

    def is_above(a, b):
        # Boxes are often drawn a little too tall, so let them overlap by up to half.
        return y0[a] < y0[b] and y1[a] <= y0[b] + min(y1[a] - y0[a], y1[b] - y0[b]) / 2

    above = [{a for a in range(n) if is_above(a, i)} for i in range(n)]
    nearest = [above[i] - set().union(*(above[a] for a in above[i])) for i in range(n)]
    # Boxes and lines stretch with what is beside or inside them from top to bottom.
    inside = [[j for j in order if j != i and y0[i] <= y0[j] and y1[j] <= y1[i] and y1[j] - y0[j] < y1[i] - y0[i]]
              if elements[i]["type"] == "rect" else [] for i in range(n)]
    # What takes the place of an element that is left out: the first thing directly below it.
    below = [min((y0[i] for i in range(n) if a in nearest[i]), default=None) for a in range(n)]
    # In pixels, how far each element moves down and how much taller it gets. Working with the
    # difference from the design, not with positions, keeps rounding from adding up.
    moves, growth = {}, {}

    def move(i):
        if i not in moves:
            moves[i] = max((after(a) for a in nearest[i]), default=0)
        return moves[i]

    def grow(i):
        if i not in growth:
            present = [j for j in inside[i] if heights[j] is not None]
            growth[i] = stretch(present, inside[i]) - move(i) if present else heights[i] - _px(elements[i]["h"], scale)
        return growth[i]

    def after(a):
        """How far what is directly below an element moves."""
        if heights[a] is None:
            return _px(y0[a], scale) + move(a) - _px(below[a], scale)
        return move(a) + grow(a)

    def stretch(present, drawn):
        """How far the lowest edge of some elements moves, counting those left out as drawn."""
        return max(_px(y1[j], scale) + move(j) + grow(j) for j in present) - max(_px(y1[j], scale) for j in drawn)

    placed = [None] * n
    for i in order:
        if heights[i] is not None:
            placed[i] = (_px(y0[i], scale) + move(i), max(1, _px(elements[i]["h"], scale) + grow(i)))
    present = [i for i in order if heights[i] is not None]
    length = _px(length_mm, scale) + (stretch(present, order) if present else 0)
    return placed, max(1, length)


def render(design: dict, values: dict[str, str], media: Media, lang: str = "en", turn: bool = True,
           as_drawn: bool = False, sampled: set[str] = frozenset()) -> Image.Image:
    """Draw the design with placeholder values for the loaded media. Elements whose text or
    data is empty after filling in placeholders are left out. as_drawn=True keeps everything
    where it is in the design even if the length follows the content (for the editor).
    `sampled` names the placeholders that hold sample text, not something typed in."""
    adaptive = is_adaptive(design)
    if not (media.endless if adaptive else media.id == design["media"]):
        made_for = "endless" if adaptive else design["media"]
        raise AppError(400, "media_not_supported", f"This design is made for {made_for} labels", media=media.id)
    scale = media.width_px / drawn_on(design).width_px if adaptive else 1
    smallest = layout.MIN_FONT_PX if adaptive else 1

    elements, contents, boxes = design["elements"], [], []
    for el in elements:
        kind = el["type"]
        content = None
        if kind == "frame":
            contents.append(None)
            boxes.append(None)
            continue
        if kind != "rect":
            content = fill(localized(el.get({"text": "text", "qr": "data", "barcode": "data", "symbol": "value"}[kind], ""), lang), values)
            content = (content.strip("\n") if kind == "text" else content.strip()) if content and content.strip() else None
        x, y, w, h = _box(el, scale)
        if kind == "text" and content:
            w, h = max(1, w), max(1, h)
            content = _fit_text(el, content, w, h, scale, smallest)
            if el.get("fit") == "grow":
                h = max(h, content[3])
            elif adaptive:
                h = max(h, content[3] - content[2] * (len(content[1]) - 1))  # at least one whole line
        contents.append(content)
        boxes.append((x, y, w, h))
    shown = [el["type"] in ("rect", "frame") or content is not None for el, content in zip(elements, contents)]

    across = media.width_px
    along = _px(design["length_mm"], scale) if media.endless else media.height_px
    if design.get("auto_length") and not as_drawn:
        flowing = [i for i, el in enumerate(elements) if el["type"] != "frame"]
        placed, along = _flow([elements[i] for i in flowing], [boxes[i][3] if shown[i] else None for i in flowing],
                              design["length_mm"], scale)
        if along > _px(MAX_LENGTH_MM):
            raise AppError(400, "label_too_long", f"The label would be longer than {MAX_LENGTH_MM} mm",
                           max_mm=MAX_LENGTH_MM)
        for i, p in zip(flowing, placed):
            if p:
                boxes[i] = (boxes[i][0], p[0], boxes[i][2], p[1])

    landscape = design.get("orientation") == "landscape"
    img = Image.new("RGB", (along, across) if landscape else (across, along), "white")
    for el, content, box, show in zip(elements, contents, boxes, shown):
        kind = el["type"]
        if not show:
            continue
        if kind == "frame":
            layout.draw_border(img, el["style"], layout.Scale(across))
        elif kind == "rect":
            _draw_rect(img, el, box, scale)
        elif kind == "text":
            _draw_text(img, el, content, box)
        elif kind == "qr":
            _draw_qr(img, content, box)
        elif kind == "barcode":
            _draw_barcode(img, el, content, box, sampled)
        else:
            _draw_symbol(img, content, box)
    # Landscape designs are drawn as seen and turned to run along the tape (turn=False: as seen,
    # for the editor).
    return img.transpose(Image.Transpose.ROTATE_270) if landscape and turn else img
