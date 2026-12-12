#!/usr/bin/env python3
"""Check advertised platforms, revision and source reference on the actual OCI configs."""
import hashlib
import json
from pathlib import Path
import sys
import tarfile


def verify(archive, inventory, revision, source_ref):
    with tarfile.open(archive) as image:
        def read(name):
            return json.load(image.extractfile(name))

        def blob(digest):
            algorithm, checksum = digest.split(":", 1)
            raw = image.extractfile(f"blobs/{algorithm}/{checksum}").read()
            if hashlib.new(algorithm, raw).hexdigest() != checksum:
                raise ValueError(f"Corrupt OCI blob: {digest}")
            return json.loads(raw)

        index = read("index.json")
        if len(index["manifests"]) == 1 and "index" in index["manifests"][0]["mediaType"]:
            index = blob(index["manifests"][0]["digest"])
        descriptors = index["manifests"]
        platforms = [(item["platform"]["os"], item["platform"]["architecture"]) for item in descriptors]
        if sorted(platforms) != [("linux", "amd64"), ("linux", "arm64")]:
            raise ValueError(f"Expected amd64 and arm64 OCI manifests, got {platforms}")
        for descriptor in descriptors:
            manifest = blob(descriptor["digest"])
            config_digest = manifest["config"]["digest"]
            config = blob(config_digest)
            arch = config["architecture"]
            labels = config["config"]["Labels"]
            if labels.get("org.opencontainers.image.licenses") != "MIT":
                raise ValueError(f"Expected MIT application license on {arch}")
            if labels.get("org.opencontainers.image.revision") != revision:
                raise ValueError(f"Image does not point to revision {revision}")
            if labels.get("io.github.eiaro.tusj.corresponding-source") != source_ref:
                raise ValueError(f"Image does not point to source {source_ref}")
            if descriptor["platform"]["architecture"] != arch or config["os"] != "linux":
                raise ValueError("OCI descriptor does not match the image config platform")
            directory = inventory / arch
            inspected = json.loads((directory / "image.json").read_text())[0]
            # Skopeo's docker-daemon transport may reserialize the OCI config.
            # Docker verifies the uncompressed layer digests on import, so match
            # those plus the platform and labels before accepting the inventory.
            if (inspected["RootFS"]["Layers"] != config["rootfs"]["diff_ids"]
                    or inspected["Architecture"] != arch or inspected["Os"] != "linux"
                    or inspected["Config"]["Labels"] != labels):
                raise ValueError(f"Inventoried {arch} filesystem or metadata differs from the candidate")
            (directory / "manifest.json").write_text(json.dumps(descriptor, indent=2) + "\n")
            (directory / "config.json").write_text(json.dumps(config, indent=2) + "\n")


if __name__ == "__main__":
    archive_path, inventory_path, expected_revision, expected_source = sys.argv[1:]
    verify(archive_path, Path(inventory_path), expected_revision, expected_source)
