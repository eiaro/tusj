"""Built-in plugin: one label type per YAML file you put in templates/.

Premade food and spice jar were YAML files here up to v0.5. They are editor designs now (see
backend/example_designs), and an install that was upgraded still has the old files:

- An untouched copy is ignored, once its design has been added.
- A changed copy keeps working as before, and its design is not added.
"""
import hashlib
from pathlib import Path

import yaml

import design as designs
import label
from plugin_api import LabelType, Plugin, RenderContext, option

TEMPLATES_DIR = Path(__file__).resolve().parent.parent.parent / "templates"

# The files that became designs with the same name: id -> SHA-256 of the one version ever shipped.
MOVED_TO_DESIGNS = {
    "premade_food": "d6d8357d87c9e37cc0af2ff70459662bda14076b38f05f48768b8dfef9549cd0",
    "spice_jar": "d2eb4af43d6d1ae8f10ace512e43a2bb46589ee8b73073a1bff51112c8c1f176",
}

# Icon when a template doesn't set one, by layout style.
STYLE_ICONS = {"container": "🫙", "info": "🍲"}


def _allergen_options() -> list[dict]:
    return [option(a["id"], a["name"], icon=a["icon"]) for a in label.load_allergens()]


def is_shipped(path: Path) -> bool:
    """True for an untouched copy of a file that is now a design (line endings don't count)."""
    if path.stem not in MOVED_TO_DESIGNS:
        return False
    content = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(content).hexdigest() == MOVED_TO_DESIGNS[path.stem]


class TemplateLabel(LabelType):
    def __init__(self, template_id: str, template: dict):
        self.id = template_id
        self.template = template
        self.name = template["name"]
        self.icon = template.get("icon") or STYLE_ICONS.get(template.get("style"), "🏷️")

    def fields(self) -> list[dict]:
        out = []
        for spec in self.template["fields"]:
            spec = dict(spec)
            # The allergen list is a multi-select with icons as far as the form is concerned.
            if spec["type"] == "allergens":
                spec["type"] = "multi-select"
                spec["options"] = _allergen_options()
            out.append(spec)
        return out

    def render(self, values: dict, ctx: RenderContext):
        return label.render(self.template, values, lang=ctx.lang, media=ctx.media)


class TemplatesPlugin(Plugin):
    id = "templates"
    name = {"en": "YAML templates", "nb": "YAML-maler"}
    version = "1.1.0"
    description = {
        "en": "Labels defined as YAML files in the templates folder.",
        "nb": "Etiketter definert som YAML-filer i templates-mappen.",
    }

    def __init__(self, templates_dir: Path = TEMPLATES_DIR):
        self.templates_dir = templates_dir

    def changed(self) -> set[str]:
        """Files that became designs, but were changed here: these go on as YAML templates."""
        paths = {name: self.templates_dir / f"{name}.yaml" for name in MOVED_TO_DESIGNS}
        return {name for name, path in paths.items() if path.is_file() and not is_shipped(path)}

    def label_types(self) -> list[LabelType]:
        types = []
        added = designs.examples_seen()
        for path in sorted(self.templates_dir.glob("*.yaml")):
            if path.stem in added and is_shipped(path):
                continue  # the design has taken over
            with open(path, encoding="utf-8") as f:
                types.append(TemplateLabel(path.stem, yaml.safe_load(f)))
        return types


plugin = TemplatesPlugin()
