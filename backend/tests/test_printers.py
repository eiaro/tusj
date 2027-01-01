"""Printers: config migration, CRUD API, drivers, default printer per plugin, queueing."""
import io
import socket
import threading
import time
from types import SimpleNamespace

import prent
import pytest
import yaml
from fastapi.testclient import TestClient
from PIL import Image

import main
import printers
from tests.test_inventree import inventree  # noqa: F401 (fixture)

FILE_PRINTER = {"name": "Arkiv (PNG)", "driver": "file", "media": "29"}


def _config(config_file):
    return yaml.safe_load(config_file.read_text())


# --- Config migration ---

def test_old_single_printer_config_is_migrated(client, config_file):
    config_file.write_text(yaml.safe_dump({
        "printer": {"ip": "192.168.1.50", "width_mm": 62, "model": "QL-820NWB", "label": "62"},
    }))
    assert client.get("/printers").json() == [{
        "id": "default", "name": "QL-820NWB", "driver": "brother_ql", "connection": "tcp://192.168.1.50",
        "model": "QL-820NWB", "media": "62", "media_info": {"id": "62", "tape_mm": 62, "endless": True},
    }]
    # Reading doesn't rewrite the file; the next save does.
    assert "printer" in _config(config_file)
    client.post("/printers", json=FILE_PRINTER)
    saved = _config(config_file)
    assert "printer" not in saved and [p["id"] for p in saved["printers"]] == ["default", "arkiv-png"]


# --- Options and validation ---

def test_options(client):
    options = client.get("/printers/options").json()
    assert options["drivers"] == ["brother_ql", "file"]
    assert "QL-820NWB" in options["models"]
    media = {m["id"]: m for m in options["media"]}
    assert media["62"] == {"id": "62", "tape_mm": 62, "length_mm": None, "endless": True, "two_color": False,
                           "supported": True}
    assert media["18"]["supported"] is False
    assert media["39x90"]["supported"] is True
    assert media["62red"]["two_color"] is True
    # Die-cut labels can be chosen: designs from the label editor print on them.
    assert media["62x29"]["supported"] is True


BROTHER = {"name": "Verksted", "driver": "brother_ql", "connection": "tcp://10.0.0.5", "model": "QL-700",
           "media": "62"}


@pytest.mark.parametrize("change, code", [
    ({"name": " "}, "printer_name_required"),
    ({"driver": "zebra"}, "unknown_driver"),
    ({"media": "63"}, "unknown_media"),
    ({"model": "QL-9000"}, "unknown_model"),
    ({"connection": "10.0.0.5"}, "invalid_connection"),
    ({"connection": "http://10.0.0.5"}, "invalid_connection"),
    ({"connection": "tcp://300.1.1.1"}, "invalid_host"),
    ({"connection": "tcp://10.0.0.5:99999"}, "invalid_port"),
    ({"connection": "tcp://a/b"}, "invalid_host"),
    ({"connection": "usb://04f9:209d"}, "invalid_connection"),
    ({"connection": "file:///etc/passwd"}, "invalid_connection"),
])
def test_invalid_printers_are_rejected(client, config_file, change, code):
    before = config_file.read_text()
    r = client.post("/printers", json={**BROTHER, **change})
    assert (r.status_code, r.json()["detail"]["code"]) == (400, code)
    assert config_file.read_text() == before


@pytest.mark.parametrize("connection", [
    "tcp://10.0.0.5", "tcp://printer.local:9100", "usb://0x04f9:0x209d", "usb://0x04f9:0x209d/000F1Z401370",
    "file:///dev/usb/lp0",
])
def test_valid_connections(client, connection):
    r = client.post("/printers", json={**BROTHER, "connection": connection})
    assert r.status_code == 200 and r.json()["connection"] == connection


def test_file_printer_needs_no_connection_or_model(client):
    r = client.post("/printers", json={**FILE_PRINTER, "connection": "ignored", "model": "ignored"})
    assert r.json() == {"id": "arkiv-png", "name": "Arkiv (PNG)", "driver": "file", "media": "29",
                        "media_info": {"id": "29", "tape_mm": 29, "endless": True}}


# --- CRUD ---

def test_ids_are_unique_slugs(client):
    ids = [client.post("/printers", json={**FILE_PRINTER, "name": "Kjøkken på loftet"}).json()["id"] for _ in range(3)]
    assert ids == ["kjokken-pa-loftet", "kjokken-pa-loftet-2", "kjokken-pa-loftet-3"]


def test_update_printer(client, config_file):
    r = client.put("/printers/default", json={**BROTHER, "name": "Kjøkken", "connection": "tcp://192.168.1.50"})
    assert r.json()["id"] == "default" and r.json()["connection"] == "tcp://192.168.1.50"
    assert _config(config_file)["printers"][0]["name"] == "Kjøkken"
    r = client.put("/printers/nope", json=BROTHER)
    assert (r.status_code, r.json()["detail"]["code"]) == (404, "printer_not_found")


def test_delete_printer_and_clean_plugin_defaults(shipped_designs, client, config_file):
    client.post("/printers", json=FILE_PRINTER)
    client.put("/plugins/quick_label", json={"printer": "arkiv-png"})
    client.put("/label-types/quick_label.text/printer", json={"printer": "arkiv-png"})
    client.put("/label-types/designs.spice_jar/printer", json={"printer": "default"})
    assert client.delete("/printers/arkiv-png").json() == {"ok": True}
    config = _config(config_file)
    assert [p["id"] for p in config["printers"]] == ["default"]
    assert "printer" not in config["plugins"]["quick_label"]
    assert config["label_printers"] == {"designs.spice_jar": "default"}
    assert client.post("/printers", json=FILE_PRINTER).json()["id"] == "arkiv-png"
    assert client.post("/preview/quick_label.text", json={"title": "A"}).headers["x-label-tape-mm"] == "62"


def test_last_printer_cannot_be_deleted(client):
    r = client.delete("/printers/default")
    assert (r.status_code, r.json()["detail"]["code"]) == (400, "last_printer")


# --- Testing connections ---

def test_test_network_printer(client, fake_printer):
    p = fake_printer()
    assert client.post("/printers/test", json={**BROTHER, "connection": f"tcp://{p.address}"}).json() == {"ok": True}
    r = client.post("/printers/test", json={**BROTHER, "connection": "tcp://127.0.0.1:1"})
    assert (r.status_code, r.json()["detail"]["code"]) == (502, "printer_unreachable")


def test_test_missing_lp_device(client):
    r = client.post("/printers/test", json={**BROTHER, "connection": "file:///dev/usb/lp9"})
    assert r.json()["detail"]["code"] == "printer_unreachable"


def test_test_usb_without_device(client, monkeypatch):
    def missing(printer):
        raise prent.TransportError("device not found")

    monkeypatch.setattr(prent.Printer, "status", missing)
    r = client.post("/printers/test", json={**BROTHER, "connection": "usb://0x04f9:0x209d"})
    assert r.json()["detail"]["code"] == "printer_unreachable"

    def no_backend(printer):
        raise prent.StatusUnavailableError("USB unavailable")

    monkeypatch.setattr(prent.Printer, "status", no_backend)
    r = client.post("/printers/test", json={**BROTHER, "connection": "usb://0x04f9:0x209d"})
    assert r.json()["detail"]["code"] == "usb_unavailable"


def test_test_file_printer(client):
    assert client.post("/printers/test", json=FILE_PRINTER).json() == {"ok": True}


# --- Printing ---

def test_file_printer_saves_png(client, prints_dir):
    client.post("/printers", json=FILE_PRINTER)
    r = client.post("/print/quick_label.text?printer=arkiv-png", json={"title": "Batteries"})
    body = r.json()
    assert body["status"] == "saved" and body["printer"] == "arkiv-png"
    files = list((prints_dir / "arkiv-png").glob("*.png"))
    assert len(files) == 1 and files[0].name.endswith("_quick-label-text.png")


def test_default_printer_per_plugin_and_override(shipped_designs, client, sent_jobs, prints_dir):
    client.post("/printers", json=FILE_PRINTER)
    assert client.put("/plugins/quick_label", json={"printer": "arkiv-png"}).json()["printer"] == "arkiv-png"

    types = {lt["id"]: lt for lt in client.get("/label-types").json()}
    assert types["quick_label.text"]["printer"] == "arkiv-png"
    assert types["designs.spice_jar"]["printer"] == "default"

    assert client.post("/print/quick_label.text", json={"title": "A"}).json()["printer"] == "arkiv-png"
    assert client.post("/print/designs.spice_jar", json={"name": "B"}).json()["printer"] == "default"
    assert client.post("/print/quick_label.text?printer=default", json={"title": "C"}).json()["printer"] == "default"
    assert len(sent_jobs) == 2

    # Back to "first printer"
    assert client.put("/plugins/quick_label", json={"printer": None}).json()["printer"] is None
    r = client.put("/plugins/quick_label", json={"printer": "nope"})
    assert r.json()["detail"]["code"] == "printer_not_found"


def test_inventree_label_defaults_drive_discovery_preview_and_print(inventree, client, config_file, prints_dir):
    client.put("/printers/default", json={**FILE_PRINTER, "name": "System", "media": "38"})
    narrow = client.post("/printers", json=FILE_PRINTER).json()["id"]
    wide = client.post("/printers", json={**FILE_PRINTER, "name": "Wide", "media": "62"}).json()["id"]
    config = _config(config_file)
    config["plugins"] = {"inventree": {"printer": wide}}
    config_file.write_text(yaml.safe_dump(config))

    part, location = "inventree.part", "inventree.location"
    for label_id, printer_id in ((part, narrow), (location, wide)):
        result = client.put(f"/label-types/{label_id}/printer", json={"printer": printer_id})
        assert result.status_code == 200 and result.json() == {"printer": printer_id}

    def check(label_id, values, expected_printer, tape, explicit=None):
        if explicit is None:
            label = next(item for item in client.get("/label-types").json() if item["id"] == label_id)
            assert label["printer"] == expected_printer and label["media_ok"]
        params = {"printer": explicit} if explicit is not None else {}
        preview = client.post(f"/preview/{label_id}", params=params, json=values)
        assert preview.status_code == 200, preview.text
        assert float(preview.headers["x-label-tape-mm"]) == tape
        printed = client.post(f"/print/{label_id}", params=params, json=values)
        assert printed.status_code == 200, printed.text
        assert printed.json()["printer"] == expected_printer
        with Image.open(prints_dir.parent / printed.json()["file"]) as saved:
            assert saved.tobytes() == Image.open(io.BytesIO(preview.content)).tobytes()

    check(part, {"part": "12"}, narrow, 29)
    check(location, {"location": "3"}, wide, 62)
    check(part, {"part": "12"}, "default", 38, explicit="default")
    assert client.put(f"/label-types/{part}/printer", json={"printer": None}).json() == {"printer": None}
    check(part, {"part": "12"}, wide, 62)
    check("quick_label.text", {"title": "Batteries"}, "default", 38)


def test_published_design_default_persists_and_clears_across_restarts(config_file):
    label_id = "designs.small"
    with TestClient(main.app) as client:
        client.post("/printers", json=FILE_PRINTER)
        assert client.put("/designs/small", json={
            "name": "Small label", "media": "29", "length_mm": 20, "fields": [], "elements": [],
        }).status_code == 200
        assert client.put(f"/label-types/{label_id}/printer", json={"printer": "arkiv-png"}).status_code == 200
    assert _config(config_file)["label_printers"] == {label_id: "arkiv-png"}

    with TestClient(main.app) as client:
        label = next(item for item in client.get("/label-types").json() if item["id"] == label_id)
        assert label["printer"] == label["preferred_printer"] == "arkiv-png"
        assert client.post(f"/print/{label_id}", json={}).json()["printer"] == "arkiv-png"
        assert client.put(f"/label-types/{label_id}/printer", json={"printer": None}).status_code == 200
    assert "label_printers" not in _config(config_file)

    with TestClient(main.app) as client:
        label = next(item for item in client.get("/label-types").json() if item["id"] == label_id)
        assert label["printer"] == "default" and label["preferred_printer"] is None and not label["media_ok"]
        for action in ("preview", "print"):
            result = client.post(f"/{action}/{label_id}", json={})
            assert (result.status_code, result.json()["detail"]["code"]) == (400, "media_not_supported")
            assert client.post(f"/{action}/{label_id}?printer=arkiv-png", json={}).status_code == 200


def test_invalid_saved_references_fall_back_but_invalid_explicit_choices_fail(client, config_file):
    label_id = "quick_label.text"
    client.post("/printers", json=FILE_PRINTER)
    config = _config(config_file)
    config["label_printers"] = {label_id: "missing"}
    config["plugins"] = {"quick_label": {"printer": "arkiv-png"}}
    config_file.write_text(yaml.safe_dump(config))

    def discovered():
        return next(item for item in client.get("/label-types").json() if item["id"] == label_id)

    assert discovered()["printer"] == "arkiv-png"
    assert discovered()["preferred_printer"] == "missing"
    config["label_printers"][label_id] = ["invalid"]
    config["plugins"]["quick_label"]["printer"] = "deleted"
    config_file.write_text(yaml.safe_dump(config))
    assert discovered()["printer"] == "default"
    assert discovered()["preferred_printer"] is None
    before = config_file.read_text()
    for label, printer in ((label_id, "Arkiv (PNG)"), ("quick_label.unknown", "arkiv-png")):
        assert client.put(f"/label-types/{label}/printer", json={"printer": printer}).status_code == 404
    assert config_file.read_text() == before
    for action in ("preview", "print"):
        for printer in ("missing", ""):
            result = client.post(f"/{action}/{label_id}?printer={printer}", json={"title": "A"})
            assert (result.status_code, result.json()["detail"]["code"]) == (404, "printer_not_found")


def test_preview_uses_the_printers_media(client):
    client.post("/printers", json=FILE_PRINTER)  # 29 mm
    wide = client.post("/preview/quick_label.text?printer=default", json={"title": "Hello"})
    narrow = client.post("/preview/quick_label.text?printer=arkiv-png", json={"title": "Hello"})
    assert float(wide.headers["x-label-tape-mm"]) == 62
    assert float(narrow.headers["x-label-tape-mm"]) == 29


def test_label_type_too_wide_for_printer(client):
    client.post("/printers", json={**FILE_PRINTER, "media": "12"})
    r = client.post("/preview/inventree.part?printer=arkiv-png", json={"part": "1"})
    assert (r.status_code, r.json()["detail"]["code"]) == (400, "media_not_supported")


def test_unknown_printer(client):
    r = client.post("/preview/quick_label.text?printer=nope", json={"title": "x"})
    assert (r.status_code, r.json()["detail"]["code"]) == (404, "printer_not_found")


# --- Brother driver details ---

@pytest.mark.parametrize("connection", ["tcp://10.0.0.5:9101", "usb://0x04f9:0x209d/serial",
                                        "file:///dev/usb/lp0"])
def test_submission_preserves_connection(connection, sent_jobs):
    driver = printers.BrotherQLDriver({**BROTHER, "connection": connection})
    assert driver.print(Image.new("RGB", (696, 150), "white"), "test") == {"status": "sent"}
    (config, _), = sent_jobs
    assert config.connection == connection
    assert config.detach_usb_kernel_driver == connection.startswith("usb://")


@pytest.mark.parametrize("media, size", [("62", (696, 150)), ("62x29", (696, 271))])
def test_print_over_loopback(media, size):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(3)
        connection = f"tcp://127.0.0.1:{listener.getsockname()[1]}"
        driver = printers.BrotherQLDriver({**BROTHER, "connection": connection, "media": media})
        image = Image.new("RGB", size, "white")
        image.putpixel((0, 0), (179, 179, 179))
        image.putpixel((1, 0), (180, 180, 180))

        assert driver.print(image, "loopback", copies=2) == {"status": "sent"}
        received, _ = listener.accept()
        with received:
            received.settimeout(3)
            with received.makefile("rb") as stream:
                data = stream.read()
    # Brother raster command reference: reset, auto-cut, intermediate print, final feed.
    assert data.startswith(b"\x00") and data.lstrip(b"\x00").startswith(b"\x1b@")
    assert b"\x1biM\x40" in data
    assert b"\x1biA\x01" in data
    assert b"\x0c" in data
    assert data.endswith(b"\x1a")


@pytest.mark.parametrize("change, code", [
    ({"model": "QL-9000"}, "unknown_model"),
    ({"media": "18"}, "printer_media_incompatible"),
    ({"media": "102"}, "printer_media_incompatible"),
])
def test_incompatible_stored_printer_is_reported_without_sending(client, config_file, sent_jobs, change, code):
    config = _config(config_file)
    config["printers"][0].update(change)
    config_file.write_text(yaml.safe_dump(config), encoding="utf-8")
    before = config_file.read_bytes()
    assert client.get("/printers").json()[0]["media"] == config["printers"][0]["media"]
    response = client.post("/printers/test", json=config["printers"][0])
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == code
    response = client.post("/print/quick_label.text", json={"title": "test"})
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == code
    assert config_file.read_bytes() == before
    assert not sent_jobs


def test_18mm_saved_design_prints_to_png(client, prints_dir):
    cfg = {**FILE_PRINTER, "media": "18"}
    printer = client.post("/printers", json=cfg).json()["id"]
    design = {"name": "Tape", "media": "18", "length_mm": 25, "fields": [], "elements": []}
    assert client.put("/designs/tape", json=design).status_code == 200
    result = client.post(f"/print/designs.tape?printer={printer}", json={}).json()
    assert result["status"] == "saved"
    with Image.open(prints_dir.parent / result["file"]) as image:
        assert image.width == 234


def test_all_prent_pairs_prepare_with_saved_design_dimensions(sent_jobs, monkeypatch):
    original = prent.Printer.prepare
    submitted = []

    def capture(printer, image, options=None):
        if options is not None:
            submitted.append(image)
        return original(printer, image, options)

    monkeypatch.setattr(prent.Printer, "prepare", capture)
    models = printers.model_names()
    assert len(models) == 18
    seen = set()
    count = 0
    for model in models:
        for stock in prent.media(model, driver=printers.PRENT_DRIVER):
            label = "39x90" if stock.identifier == "38x90" else stock.identifier
            seen.add(label)
            driver = printers.BrotherQLDriver({**BROTHER, "model": model, "media": label})
            media = driver.media
            image = Image.new("RGB", (media.width_px, media.height_px or 150), "white")
            page = driver.prepare(image)
            driver.print(page, "matrix", copies=2)
            assert submitted.pop() is page
            (_, job), = sent_jobs
            sent_jobs.clear()
            assert job.model_id == model and job.media.identifier == stock.identifier
            assert len(job.page_ends) == 2
            assert job.options.cut == (prent.CutMode.NONE if model == "QL-500" else prent.CutMode.EACH_LABEL)
            assert (job.options.color == prent.ColorMode.TWO_COLOR) == media.two_color
            count += 1
    assert seen == printers.MEDIA_GEOMETRY.keys() - {"18"}
    assert count == 367


def test_partial_usb_write_is_recorded_and_never_retried(client, monkeypatch):
    connection = "usb://0x04f9:0x2042/serial"
    assert client.put("/printers/default", json={**BROTHER, "connection": connection}).status_code == 200
    attempts = []

    def partial_write(printer, job):
        attempts.append(job)
        raise prent.AmbiguousSubmissionError("partial write")

    monkeypatch.setattr(prent.Printer, "submit", partial_write)

    response = client.post("/print/quick_label.text?copies=2", json={"title": "test"})
    assert response.status_code == 502
    assert response.json()["detail"]["code"] == "print_outcome_unknown"
    assert client.get("/jobs").json()[0]["status"] == "interrupted"
    assert len(attempts) == 1 and attempts[0].options.copies == 2


@pytest.mark.parametrize("outcome", [prent.PrintOutcome.PRINTED, prent.PrintOutcome.FAILED,
                                     prent.PrintOutcome.UNKNOWN])
def test_usb_outcome_and_history(client, monkeypatch, outcome):
    client.put("/printers/default", json={**BROTHER, "connection": "usb://0x04f9:0x209d"})
    error = prent.ProtocolError("No media") if outcome == prent.PrintOutcome.FAILED else None
    submissions = []

    def submit(printer, job):
        submissions.append(job)
        return SimpleNamespace(outcome=outcome, detail=error)

    monkeypatch.setattr(prent.Printer, "submit", submit)
    r = client.post("/print/quick_label.text", json={"title": "x"})
    history = client.get("/jobs").json()[0]
    assert len(submissions) == 1
    if outcome == prent.PrintOutcome.PRINTED:
        assert r.json()["status"] == history["status"] == "printed"
    else:
        assert r.status_code == 502
        assert r.json()["detail"] == history["error"]
        if outcome == prent.PrintOutcome.FAILED:
            assert history["status"] is None
            assert history["error"]["code"] == "printer_error"
            assert "No media" in history["error"]["params"]["errors"]
        else:
            assert history["status"] == "interrupted"
            assert history["error"]["code"] == "print_outcome_unknown"


@pytest.mark.parametrize("model, min_length", [("QL-820NWB", 150), ("QL-550", 295), ("QL-1100", 301)])
def test_short_labels_are_padded_to_the_printers_minimum(client, sent_jobs, model, min_length):
    client.put("/printers/default", json={**BROTHER, "model": model})
    r = client.post("/preview/quick_label.text", json={"title": "x"})

    assert Image.open(io.BytesIO(r.content)).height == min_length
    assert client.post("/print/quick_label.text", json={"title": "x"}).status_code == 200


def test_file_printer_keeps_short_labels(client, prints_dir):
    client.post("/printers", json=FILE_PRINTER)
    r = client.post("/preview/quick_label.text?printer=arkiv-png", json={"title": "x"})

    assert Image.open(io.BytesIO(r.content)).height < 150


def test_jobs_to_one_printer_run_one_at_a_time(client, monkeypatch):
    active, overlap = [], []

    def slow_submit(printer, job):
        active.append(1)
        if len(active) > 1:
            overlap.append(True)
        time.sleep(0.05)
        active.pop()
        return SimpleNamespace(outcome=prent.PrintOutcome.SENT)

    monkeypatch.setattr(prent.Printer, "submit", slow_submit)
    threads = [threading.Thread(target=lambda: client.post("/print/quick_label.text", json={"title": "x"}))
               for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert overlap == []


def test_scan_default_subnet_from_first_network_printer(client):
    assert client.get("/scan/default").json() == {"subnet": "192.168.1.0/24"}


def test_missing_config_starts_empty_and_is_created_on_save(client, config_file):
    config_file.unlink()
    assert client.get("/printers").json() == []
    assert client.get("/health").json()["printers"] == 0
    r = client.post("/preview/quick_label.text", json={"title": "x"})
    assert r.json()["detail"]["code"] == "no_printer"
    client.post("/printers", json=FILE_PRINTER)
    assert [p["id"] for p in yaml.safe_load(config_file.read_text())["printers"]] == ["arkiv-png"]


def test_config_path_that_is_a_directory(client, config_file):
    config_file.unlink()
    config_file.mkdir()
    r = client.get("/printers")
    assert (r.status_code, r.json()["detail"]["code"]) == (500, "config_is_directory")
