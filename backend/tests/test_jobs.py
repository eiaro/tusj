"""Copies, the job log, reprinting and health checks."""
from concurrent.futures import ThreadPoolExecutor
import sqlite3
from threading import Barrier

import prent
import pytest
import yaml
from fastapi.testclient import TestClient

import main
import printers
from i18n import AppError
from jobs import JobLog
from version import __version__

FILE_PRINTER = {"name": "Arkiv", "driver": "file", "media": "62"}
JOB = dict(label_type="quick_label.text", label_name="Quick label", values={"title": "Sample"},
           lang="en", printer="default", copies=1)


def test_copies_go_in_one_job_with_a_cut_each(client, sent_jobs):
    three = client.post("/print/quick_label.text?copies=3", json={"title": "x"})
    assert three.json()["copies"] == 3
    (_, job), = sent_jobs
    assert job.options.copies == 3
    assert job.options.cut == prent.CutMode.EACH_LABEL
    # Brother raster command reference: auto-cut enabled, every one page.
    assert b"\x1b\x69\x4d\x40" in job.payload
    assert b"\x1b\x69\x41\x01" in job.payload
    assert job.payload.endswith(b"\x1a")


@pytest.mark.parametrize("copies", [0, -1, 51])
def test_copies_out_of_range(client, sent_jobs, copies):
    r = client.post(f"/print/quick_label.text?copies={copies}", json={"title": "x"})
    assert (r.status_code, r.json()["detail"]["code"]) == (400, "invalid_copies")
    assert r.json()["detail"]["params"] == {"max": 50}
    assert sent_jobs == []


def test_file_printer_names_copies(client, prints_dir):
    client.post("/printers", json=FILE_PRINTER)
    client.post("/print/quick_label.text?printer=arkiv&copies=4", json={"title": "x"})
    (png,) = (prints_dir / "arkiv").glob("*.png")
    assert png.name.endswith("_quick-label-text_x4.png")


def test_job_log(client, sent_jobs, monkeypatch):
    client.post("/print/templates.spice_jar?lang=nb", json={"name": "Spisskummen"})
    client.post("/print/quick_label.text?copies=2", json={"title": "Batteries"})

    def refuse(printer, job):
        raise prent.TransportConnectionError("refused", submission=prent.SubmissionState.NOT_STARTED)

    monkeypatch.setattr(prent.Printer, "print", refuse)
    assert client.post("/print/quick_label.text", json={"title": "Fails"}).status_code == 502

    # Input errors are not print jobs
    client.post("/print/quick_label.text", json={})

    log = client.get("/jobs").json()
    assert [j["id"] for j in log] == [3, 2, 1]  # newest first
    failed, copies, first = log
    assert first["label_type"] == "templates.spice_jar"
    assert first["label_name"] == {"en": "Spice Jar", "nb": "Krydderglass"}
    assert first["values"] == {"name": "Spisskummen"} and first["lang"] == "nb"
    assert first["status"] == "sent" and first["error"] is None and first["printer"] == "default"
    assert copies["copies"] == 2
    assert failed["status"] is None and failed["error"]["code"] == "printer_unreachable"
    assert first["time"].endswith("+00:00")


def test_job_log_keeps_the_last_50_and_preserves_pending_records(client, jobs_db):
    log = main.jobs
    pending = log.begin(**JOB)
    for i in range(55):
        log.finish(log.begin(**JOB), status="sent")
    assert [job["id"] for job in client.get("/jobs").json()] == list(range(56, 6, -1))
    assert log.get(pending)["status"] == "pending"
    log.finish(pending, status="sent")
    assert log.get(pending) is None
    with sqlite3.connect(jobs_db) as conn:
        assert conn.execute("SELECT count(*) FROM print_jobs").fetchone() == (50,)
    assert log.get(6) is None


def test_reprint(client, sent_jobs):
    job = client.post("/print/quick_label.text?copies=2", json={"title": "Again"}).json()["job"]
    r = client.post(f"/jobs/{job}/reprint")
    assert r.status_code == 200 and r.json()["copies"] == 2 and r.json()["job"] == job + 1
    assert len(sent_jobs) == 2 and sent_jobs[0][1].payload == sent_jobs[1][1].payload

    r = client.post("/jobs/999/reprint")
    assert (r.status_code, r.json()["detail"]["code"]) == (404, "job_not_found")


def test_reprint_falls_back_when_the_printer_is_gone(config_file, sent_jobs):
    with TestClient(main.app) as client:
        client.post("/printers", json=FILE_PRINTER)
        job = client.post("/print/quick_label.text?printer=arkiv", json={"title": "x"}).json()["job"]
        client.delete("/printers/arkiv")
    with TestClient(main.app) as client:
        assert client.post(f"/jobs/{job}/reprint").json()["printer"] == "default"
    assert len(sent_jobs) == 1


def test_history_and_save_as_image_reprint_after_restart(config_file, jobs_db, prints_dir, monkeypatch):
    with TestClient(main.app) as client:
        client.post("/printers", json=FILE_PRINTER)
        config = yaml.safe_load(config_file.read_text())
        config["plugins"] = {"inventree": {"settings": {"token": "private-config-token"}}}
        config_file.write_text(yaml.safe_dump(config))
        response = client.post("/print/quick_label.text?printer=arkiv&copies=2&lang=nb", json={
            "title": "Batteries", "qr": "https://example.com/device", "token": "unrelated-request-token",
        })
        assert response.status_code == 200, response.text
        first = response.json()
        history = client.get("/jobs").json()
        assert history[0]["values"] == {"title": "Batteries", "symbol": "QR https://example.com/device"}

    monkeypatch.setattr(main, "jobs", JobLog(jobs_db))
    with TestClient(main.app) as client:
        assert client.get("/jobs").json() == history
        response = client.post(f"/jobs/{first['job']}/reprint")
        assert response.status_code == 200, response.text
        second = response.json()
        assert second["job"] > first["job"]
        assert (second["copies"], second["printer"], second["status"]) == (2, "arkiv", "saved")
        assert (prints_dir.parent / first["file"]).read_bytes() == (prints_dir.parent / second["file"]).read_bytes()
    assert b"private-config-token" not in jobs_db.read_bytes()
    assert b"unrelated-request-token" not in jobs_db.read_bytes()


def test_concurrent_queues_record_pending_and_final_outcomes(client, monkeypatch):
    client.post("/printers", json=FILE_PRINTER)
    client.post("/printers", json={**FILE_PRINTER, "name": "Other"})
    reached, release = Barrier(3), Barrier(3)
    original = printers.FileDriver.print

    def pause(self, *args, **kwargs):
        reached.wait(timeout=10)
        release.wait(timeout=10)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(printers.FileDriver, "print", pause)
    with ThreadPoolExecutor(max_workers=2) as pool:
        requests = [pool.submit(client.post, f"/print/quick_label.text?printer={printer}", json={"title": printer})
                    for printer in ("arkiv", "other")]
        reached.wait(timeout=10)
        try:
            history = client.get("/jobs").json()
            assert len(history) == 2 and all(job["status"] == "pending" for job in history)
            rerun = client.post(f"/jobs/{history[0]['id']}/reprint")
            assert (rerun.status_code, rerun.json()["detail"]["code"]) == (409, "job_pending")
        finally:
            release.wait(timeout=10)
        ids = {future.result().json()["job"] for future in requests}
    assert ids == {1, 2}
    assert {job["status"] for job in client.get("/jobs").json()} == {"saved"}


def test_restart_marks_unfinished_jobs_interrupted_without_replay(config_file, jobs_db, monkeypatch, sent_jobs):
    main.jobs.initialize()
    job_id = main.jobs.begin(**JOB)
    monkeypatch.setattr(main, "jobs", JobLog(jobs_db))
    with TestClient(main.app) as client:
        (job,) = client.get("/jobs").json()
        assert (job["id"], job["status"], job["error"]) == (job_id, "interrupted", None)
        assert sent_jobs == []
        response = client.post(f"/jobs/{job_id}/reprint")
        assert response.json()["job"] > job_id
        assert len(sent_jobs) == 1


def test_verified_physical_status_survives_restart(config_file, monkeypatch):
    monkeypatch.setattr(prent.Printer, "print", lambda printer, job: prent.PrintResult(
        prent.PrintOutcome.PRINTED, prent.SubmissionState.COMPLETED))
    with TestClient(main.app) as client:
        response = client.post("/print/quick_label.text", json={"title": "Verified"})
        assert response.json()["status"] == "printed"
    with TestClient(main.app) as client:
        assert client.get("/jobs").json()[0]["status"] == "printed"


def test_reprint_still_validates_removed_label_and_printer_availability(config_file, sent_jobs, monkeypatch):
    with TestClient(main.app) as client:
        job = client.post("/print/quick_label.text", json={"title": "Before restart"}).json()["job"]
    with TestClient(main.app) as client:
        def unavailable(printer, job):
            raise prent.TransportConnectionError("offline", submission=prent.SubmissionState.NOT_STARTED)

        monkeypatch.setattr(prent.Printer, "print", unavailable)
        assert client.post(f"/jobs/{job}/reprint").json()["detail"]["code"] == "printer_unreachable"
        client.put("/plugins/quick_label", json={"enabled": False})
        response = client.post(f"/jobs/{job}/reprint")
        assert (response.status_code, response.json()["detail"]["code"]) == (404, "label_type_not_found")
        assert len(client.get("/jobs").json()) == 2


def test_invalid_history_database_is_reported_on_startup(config_file, jobs_db):
    jobs_db.parent.mkdir()
    jobs_db.write_text("not SQLite")
    with pytest.raises(AppError) as error, TestClient(main.app):
        pass
    assert error.value.code == "job_history_unavailable"
    assert jobs_db.read_text() == "not SQLite"


def test_history_failure_before_submission_stops_printing(client, jobs_db, sent_jobs):
    with sqlite3.connect(jobs_db) as conn:
        conn.execute("""
            CREATE TRIGGER block_insert BEFORE INSERT ON print_jobs
            BEGIN SELECT RAISE(ABORT, 'simulated disk error'); END
        """)
    response = client.post("/print/quick_label.text", json={"title": "Blocked"})
    assert (response.status_code, response.json()["detail"]["code"]) == (503, "job_history_unavailable")
    assert sent_jobs == [] and client.get("/jobs").json() == []


@pytest.mark.parametrize("driver_error", [False, True])
def test_history_failure_after_submission_reports_outcome_without_retry(
    config_file, jobs_db, sent_jobs, monkeypatch, driver_error,
):
    if driver_error:
        def fail(printer, job):
            sent_jobs.append((printer.config, job))
            raise prent.TransportConnectionError("offline", submission=prent.SubmissionState.NOT_STARTED)

        monkeypatch.setattr(prent.Printer, "print", fail)

    with TestClient(main.app) as client:
        with sqlite3.connect(jobs_db) as conn:
            conn.execute("""
                CREATE TRIGGER block_update BEFORE UPDATE OF status ON print_jobs
                WHEN NEW.status IS NOT 'interrupted'
                BEGIN SELECT RAISE(ABORT, 'simulated disk error'); END
            """)
        response = client.post("/print/quick_label.text", json={"title": "Attempted"})
        if driver_error:
            assert response.status_code == 502
            detail = response.json()["detail"]
            assert detail["code"] == "printer_unreachable" and detail["params"]["history_saved"] is False
        else:
            assert response.status_code == 200
            assert response.json()["status"] == "sent" and response.json()["history_saved"] is False
        assert len(sent_jobs) == 1
        assert client.get("/jobs").json()[0]["status"] == "pending"
    with TestClient(main.app) as client:
        assert client.get("/jobs").json()[0]["status"] == "interrupted"
    assert len(sent_jobs) == 1


def test_health(client):
    assert client.get("/health").json() == {"status": "ok", "version": __version__, "printers": 1, "plugin_errors": {}}


def test_printers_status(client, fake_printer, config_file):
    up = fake_printer()
    client.put("/printers/default", json={"name": "Up", "driver": "brother_ql", "connection": f"tcp://{up.address}",
                                         "model": "QL-820NWB", "media": "62"})
    client.post("/printers", json={"name": "Down", "driver": "brother_ql", "connection": "tcp://127.0.0.1:1",
                                   "model": "QL-820NWB", "media": "62"})
    client.post("/printers", json=FILE_PRINTER)
    status = {s["id"]: s for s in client.get("/printers/status").json()}
    assert status["default"] == {"id": "default", "ok": True, "error": None}
    assert status["down"]["ok"] is False and status["down"]["error"]["code"] == "printer_unreachable"
    assert status["arkiv"]["ok"] is True


def test_status_checks_run_in_parallel(monkeypatch):
    import time

    def slow_test(self):
        time.sleep(0.3)

    monkeypatch.setattr(printers.FileDriver, "test", slow_test)
    configs = [{"id": f"p{i}", "name": "p", "driver": "file", "media": "62"} for i in range(5)]
    start = time.monotonic()
    assert all(s["ok"] for s in printers.check_all(configs))
    assert time.monotonic() - start < 1.0
