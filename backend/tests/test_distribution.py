"""The publisher must use the same OCI manifests that supplied the inventories."""
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile

import pytest


@pytest.mark.parametrize("license_id", ["MIT", "", "GPL-3.0-only"])
def test_oci_source_metadata_matches_inventoried_images(tmp_path, license_id):
    module = Path(__file__).resolve().parents[2] / "scripts/distribution/verify.py"
    spec = importlib.util.spec_from_file_location("verify_distribution", module)
    verify = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(verify)
    revision = "a" * 40
    source = "ghcr.io/eiaro/tusj-backend:source-1-1"
    inventory = tmp_path / "inventory"
    archive = tmp_path / "candidate.tar"
    with tarfile.open(archive, "w") as container:
        def add_json(value, name=None):
            raw = json.dumps(value).encode()
            digest = hashlib.sha256(raw).hexdigest()
            entry = tarfile.TarInfo(name or f"blobs/sha256/{digest}")
            entry.size = len(raw)
            container.addfile(entry, io.BytesIO(raw))
            return f"sha256:{digest}"

        manifests = []
        for arch in ("amd64", "arm64"):
            base = inventory / arch
            base.mkdir(parents=True)
            labels = {
                "org.opencontainers.image.revision": revision,
                "io.github.eiaro.tusj.corresponding-source": source,
            }
            if license_id:
                labels["org.opencontainers.image.licenses"] = license_id
            layer = f"sha256:{arch}"
            config = add_json({
                "architecture": arch, "os": "linux", "config": {"Labels": labels},
                "rootfs": {"diff_ids": [layer]},
            })
            (base / "image.json").write_text(json.dumps([{
                "Id": "sha256:reserialized-config", "Architecture": arch, "Os": "linux",
                "RootFS": {"Layers": [layer]}, "Config": {"Labels": labels},
            }]))
            manifests.append({
                "mediaType": "application/vnd.oci.image.manifest.v1+json",
                "platform": {"architecture": arch, "os": "linux"},
                "digest": add_json({"config": {"digest": config}}),
            })
        add_json({"manifests": manifests}, "index.json")

    if license_id != "MIT":
        with pytest.raises(ValueError, match="MIT application license"):
            verify.verify(archive, inventory, revision, source)
        return
    verify.verify(archive, inventory, revision, source)
    assert all((inventory / arch / "manifest.json").exists() for arch in ("amd64", "arm64"))
    with pytest.raises(ValueError, match="does not point to source"):
        verify.verify(archive, inventory, revision, f"{source}-different")
    arm_image = inventory / "arm64" / "image.json"
    imported = json.loads(arm_image.read_text())
    imported[0]["RootFS"]["Layers"] = ["sha256:other"]
    arm_image.write_text(json.dumps(imported))
    with pytest.raises(ValueError, match="filesystem or metadata differs"):
        verify.verify(archive, inventory, revision, source)


@pytest.mark.skipif(os.name != "posix" or not shutil.which("bash"), reason="requires POSIX shell stubs")
def test_publish_stops_when_source_is_not_public(tmp_path):
    script = Path(__file__).resolve().parents[2] / "scripts/distribution/publish.sh"
    calls = tmp_path / "calls"
    (tmp_path / "REVISION").write_text("test-revision\n")
    for name, commands in {
        "docker": 'printf \'docker %s\\n\' "$*" >> "$CALLS"\ncat >/dev/null',
        "skopeo": 'printf \'skopeo %s\\n\' "$*" >> "$CALLS"\nexit 1',
    }.items():
        stub = tmp_path / name
        stub.write_text("#!/bin/sh\n" + commands + "\n")
        stub.chmod(0o755)
    source = "ghcr.io/eiaro/tusj-backend:source-1-1"
    result = subprocess.run(
        ["bash", str(script), "candidate.tar", str(tmp_path), source, "ghcr.io/eiaro/tusj-backend:latest"],
        env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "CALLS": str(calls)},
        capture_output=True,
        timeout=10,
    )
    assert result.returncode != 0
    log = calls.read_text()
    assert f"docker push {source}" in log
    assert f"skopeo copy --src-no-creds docker://{source}" in log
    assert "tusj-backend:latest" not in log
