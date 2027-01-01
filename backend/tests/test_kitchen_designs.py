"""Premade food and spice jar: YAML templates up to v0.5, editor designs from v0.6."""
import io
import json
from datetime import date, timedelta
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from PIL import Image

import design
import label
import main
from builtin_plugins import templates
from i18n import format_date
from media import Media

SHIPPED = Path(design.__file__).parent / "example_designs"
NAMES = ["premade_food", "spice_jar"]
TAPES = ["12", "29", "38", "50", "54", "62", "102"]
IMAGE = {"id": "png", "name": "PNG", "driver": "file", "media": "62"}
WIDE = {"id": "wide", "name": "Wide", "driver": "file", "media": "102"}

# The files exactly as they were shipped in v0.1-v0.5.
OLD_FILES = {
    "premade_food": """\
# Text can be a plain string or one entry per language (en, nb).
# Field ids are the keys the frontend sends; keep them stable.
name: {en: Premade Food, nb: Ferdigmat}
style: info
icon: 🍲
fields:
  - id: title
    type: text
    label: {en: Title, nb: Tittel}
    required: true

  - id: made
    type: date
    label: {en: Made, nb: Laget}
    default: today

  - id: expires
    type: date-presets
    label: {en: Expires, nb: Holdbar til}
    required: true
    presets: ["+3d", "+1w", "+2w", "+1m"]

  - id: allergens
    type: allergens
    label: {en: Allergens, nb: Allergener}
    required: false
""",
    "spice_jar": """\
# Text can be a plain string or one entry per language (en, nb).
# Field ids are the keys the frontend sends; keep them stable.
name: {en: Spice Jar, nb: Krydderglass}
style: container
icon: 🫙
border: ornate  # none, simple, double or ornate
fields:
  - id: name
    type: text
    label: {en: Name, nb: Navn}
    required: true

  - id: expires
    type: date-presets
    label: {en: Expires, nb: Holdbar til}
    required: false
    presets: ["+3m", "+6m", "+1y"]
""",
}
VALUES = {"premade_food": {"title": "Soup", "expires": "+1w", "allergens": ["milk"]},
          "spice_jar": {"name": "Cumin", "expires": "+6m"}}


@pytest.fixture(autouse=True)
def shipped(shipped_designs):
    pass


@pytest.fixture
def old_files(templates_dir):
    """An install from before the move: the shipped files are still in templates/."""
    for name, text in OLD_FILES.items():
        (templates_dir / f"{name}.yaml").write_bytes(text.encode("utf-8"))
    return templates_dir


@pytest.fixture
def start(config_file):
    """start(**config) writes config.yaml and starts Tusj, like an upgrade does."""
    running = []

    def go(**config):
        if config:
            config_file.write_text(yaml.safe_dump({"printers": [IMAGE, WIDE], **config}), encoding="utf-8")
        client = TestClient(main.app)
        client.__enter__()
        running.append(client)
        return client

    yield go
    for client in running:
        client.__exit__(None, None, None)


def ids(client):
    found = [lt["id"] for lt in client.get("/label-types").json()]
    return sorted(i for i in found if i.split(".")[1] in NAMES)


def config(config_file):
    return yaml.safe_load(config_file.read_text(encoding="utf-8"))


NEW = ["designs.premade_food", "designs.spice_jar"]
OLD = ["templates.premade_food", "templates.spice_jar"]


# --- The designs ---

def test_same_form_as_the_yaml_templates(old_files):
    def form(fields):
        return [{**f, "required": bool(f.get("required"))} for f in fields]

    for name in NAMES:
        old = yaml.safe_load(OLD_FILES[name])
        new = json.loads((SHIPPED / f"{name}.json").read_text(encoding="utf-8"))
        assert (new["name"], new["icon"]) == (old["name"], old["icon"])
        assert form(new["fields"]) == form(old["fields"])


@pytest.mark.parametrize("lang", ["en", "nb"])
@pytest.mark.parametrize("tape", TAPES)
@pytest.mark.parametrize("name", NAMES)
def test_about_the_same_label_on_every_tape(start, name, tape, lang):
    client = start(printers=[{**IMAGE, "media": tape}])
    for values in (VALUES[name], {k: v for k, v in VALUES[name].items() if k != "allergens"}):
        r = client.post(f"/preview/designs.{name}?lang={lang}", json=values)
        assert r.status_code == 200, r.text
        new = Image.open(io.BytesIO(r.content))
        old = label.render(yaml.safe_load(OLD_FILES[name]), values, lang, Media.from_label(tape))
        assert new.width == old.width
        assert old.height * 0.9 <= new.height <= old.height * 1.3 + 10


def drawn(monkeypatch, name, values, lang):
    """The text that goes on the label, line breaks aside."""
    seen = []
    real = design._fit_text
    monkeypatch.setattr(design, "_fit_text", lambda el, text, *a: seen.append(text) or real(el, text, *a))
    main.registry.label_type(f"designs.{name}")[1].render(
        values, main.RenderContext(lang=lang, media=Media.from_label("62")))
    return seen


def test_text_on_the_label(start, monkeypatch):
    start()
    today = date.today()
    everything = {"title": "Suppe", "expires": "2026-11-03", "allergens": [a["id"] for a in label.load_allergens()]}
    lines = drawn(monkeypatch, "premade_food", everything, "nb")
    assert lines[:3] == ["Suppe", f"Laget: {format_date(today, 'nb')}", "Holdbar til: 03.11.2026"]
    assert lines[3] == "Allergener: " + ", ".join(a["name"]["nb"] for a in label.load_allergens())
    lines = drawn(monkeypatch, "premade_food", {"title": "Soup", "expires": "+3d"}, "en")
    assert lines == ["Soup", f"Made: {format_date(today, 'en')}", f"Expires: {format_date(today + timedelta(days=3), 'en')}"]
    assert drawn(monkeypatch, "spice_jar", {"name": "Cumin"}, "en") == ["Cumin"]


@pytest.mark.parametrize("style", ["simple", "double", "ornate"])
def test_edit_the_frame_and_publish(start, style):
    client = start()
    draft = client.get("/designs/spice_jar").json()
    next(e for e in draft["elements"] if e["type"] == "frame")["style"] = style
    shown = client.post("/designs/preview", json={"design": draft, "values": {"name": "Cumin"}, "sample": "required"})
    assert client.put("/designs/spice_jar", json=draft).status_code == 200
    printed = client.post("/preview/designs.spice_jar", json={"name": "Cumin"})
    assert Image.open(io.BytesIO(shown.content)).tobytes() == Image.open(io.BytesIO(printed.content)).tobytes()


def test_invalid_input(start):
    client = start()

    def code(values):
        r = client.post("/preview/designs.premade_food", json=values)
        return r.status_code, r.json()["detail"]["code"]

    assert code({"expires": "+1w"}) == (400, "field_required")
    assert code({"title": "Soup"}) == (400, "field_required")
    assert code({"title": "Soup", "expires": "soon"}) == (400, "invalid_date")
    assert code({"title": "Soup", "expires": "+1w", "allergens": ["chalk"]})[0] == 400


# --- New installs and upgrades ---

def test_new_install(start, config_file):
    before = config(config_file)
    client = start()
    assert ids(client) == NEW
    assert config(config_file) == before, "nothing to carry over"


@pytest.mark.parametrize("crlf", [False, True])
def test_upgrade_replaces_untouched_files(old_files, start, crlf):
    if crlf:
        for path in old_files.glob("*.yaml"):
            path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    client = start()
    assert ids(client) == NEW
    assert len(list(old_files.glob("*.yaml"))) == 2, "the files are not touched"


def test_changed_file_goes_on_as_before(old_files, start, designs_dir):
    path = old_files / "spice_jar.yaml"
    path.write_text(OLD_FILES["spice_jar"].replace("ornate  #", "double  #"), encoding="utf-8")
    client = start()
    assert ids(client) == ["designs.premade_food", "templates.spice_jar"]
    assert not (designs_dir / "spice_jar.json").exists()
    assert client.post("/print/templates.spice_jar?printer=default", json={}).json()["detail"]["code"] == "field_required"
    assert main.registry.current_id("templates.spice_jar") == "templates.spice_jar"

    path.unlink()  # done with it: the design comes at the next start
    assert ids(start()) == NEW


def test_own_templates_keep_working(old_files, start):
    (old_files / "jam.yaml").write_text("name: Jam\nfields: [{id: name, type: text, label: Name, required: true}]\n",
                                        encoding="utf-8")
    client = start()
    assert ids(client) == NEW
    assert client.post("/preview/templates.jam", json={"name": "Plum"}).status_code == 200


def test_deleted_and_edited_designs_are_left_alone(old_files, start):
    client = start()
    edited = client.put("/designs/spice_jar", json={**client.get("/designs/spice_jar").json(), "name": "Jar"}).json()
    client.delete("/designs/premade_food")
    client = start()
    assert ids(client) == ["designs.spice_jar"], "and the old file does not come back"
    assert client.get("/designs/spice_jar").json() == edited


@pytest.mark.parametrize("plugin, shown", [("templates", []), ("designs", OLD)])
def test_a_plugin_that_is_off(old_files, start, designs_dir, plugin, shown):
    client = start(plugins={plugin: {"enabled": False}})
    assert ids(client) == shown
    assert not (designs_dir / "premade_food.json").exists()
    client.put(f"/plugins/{plugin}", json={"enabled": True})
    assert ids(client) == NEW


def test_yaml_is_used_when_designs_cannot_be_written(old_files, start, monkeypatch):
    def fail(*_):
        raise PermissionError("read-only")

    monkeypatch.setattr(design.shutil, "copyfile", fail)
    assert ids(start()) == OLD


# --- Printers, old ids and print history ---

@pytest.mark.parametrize("extra, expected", [
    ({}, {"premade_food": "png", "spice_jar": "png"}),
    ({"plugins": {"templates": {"printer": "wide"}}}, {"premade_food": "wide", "spice_jar": "wide"}),
    ({"label_printers": {"templates.spice_jar": "wide"}}, {"premade_food": "png", "spice_jar": "wide"}),
    ({"plugins": {"designs": {"printer": "wide"}}}, {"premade_food": "png", "spice_jar": "png"}),
    ({"plugins": {"templates": {"printer": "gone"}}}, {"premade_food": "png", "spice_jar": "png"}),
])
def test_upgrade_keeps_the_printer(old_files, start, config_file, extra, expected):
    client = start(printers=[IMAGE, WIDE], **extra)
    types = {lt["id"]: lt for lt in client.get("/label-types").json()}
    assert {n: types[f"designs.{n}"]["printer"] for n in NAMES} == expected

    # It happens once: a choice made later stands after a restart.
    client.put("/label-types/designs.spice_jar/printer", json={"printer": "wide"})
    types = {lt["id"]: lt for lt in start().get("/label-types").json()}
    assert types["designs.spice_jar"]["printer"] == "wide"


def test_start_with_a_config_that_cannot_be_saved(old_files, start, monkeypatch):
    def fail(_):
        raise main.AppError(500, "config_save_failed", "read-only")

    monkeypatch.setattr(main, "save_config", fail)
    assert ids(start(plugins={"templates": {"printer": "wide"}})) == NEW


def test_old_ids_still_work(start, config_file):
    client = start(printers=[IMAGE, WIDE])
    for name in NAMES:
        old = client.post(f"/preview/templates.{name}", json=VALUES[name])
        assert old.status_code == 200
        assert old.content == client.post(f"/preview/designs.{name}", json=VALUES[name]).content
    client.put("/label-types/templates.spice_jar/printer", json={"printer": "wide"})
    assert config(config_file)["label_printers"] == {"designs.spice_jar": "wide"}
    assert client.post("/print/templates.spice_jar", json={"name": "Cumin"}).json()["printer"] == "wide"
    assert client.get("/jobs").json()[0]["label_type"] == "designs.spice_jar"
    assert client.post("/preview/templates.nope", json={}).status_code == 404

    client.delete("/designs/spice_jar")
    assert client.post("/preview/templates.spice_jar", json={"name": "Cumin"}).status_code == 404


def test_print_again_from_before_the_upgrade(start):
    client = start(printers=[IMAGE])
    job = main.jobs.begin(label_type="templates.premade_food", label_name="Premade Food", lang="en", printer="png",
                          copies=1, values={**VALUES["premade_food"], "made": "2026-12-24"})
    main.jobs.finish(job, status="saved")
    assert client.post(f"/jobs/{job}/reprint").json()["status"] == "saved"


def test_every_moved_file_has_a_design():
    for name in templates.MOVED_TO_DESIGNS:
        assert (SHIPPED / f"{name}.json").is_file()
