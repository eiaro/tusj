#!/usr/bin/env bash
# The OCI archive was built once and inspected before any application tags are pushed.
set -euo pipefail
archive=$1
source_dir=$2
source_ref=$3
shift 3
if (($# == 0)); then
    printf 'No application tags were supplied\n' >&2
    exit 1
fi

verify_dir=$(mktemp -d)
trap 'rm -rf -- "$verify_dir"' EXIT

# Publish the source payload first, in the same pre-existing public GHCR package.
# A unique run/attempt tag prevents a rebuild from replacing a previous source offer.
if skopeo inspect --no-creds "docker://$source_ref" >/dev/null 2>&1; then
    printf 'Source tag already exists: %s\n' "$source_ref" >&2
    exit 1
fi
printf 'FROM scratch\nCOPY . /source/\n' | docker build -f - \
    --label "org.opencontainers.image.revision=$(cat "$source_dir/REVISION")" \
    --label "org.opencontainers.image.source=https://github.com/eiaro/tusj" \
    -t "$source_ref" "$source_dir"
docker push "$source_ref"

# Force a fresh anonymous download, including layers, rather than trusting local Docker's cache.
skopeo copy --src-no-creds "docker://$source_ref" "dir:$verify_dir"
python3 - "$verify_dir" "$source_dir" <<'PY'
import json
from pathlib import Path
import sys
import tarfile

download, original = map(Path, sys.argv[1:])
manifest = json.loads((download / "manifest.json").read_text())
(layer,) = manifest["layers"]
with tarfile.open(download / layer["digest"].removeprefix("sha256:")) as payload:
    for name in ("REVISION", "SOURCE-REF", "SHA256SUMS"):
        recorded = payload.extractfile(f"source/{name}").read()
        if recorded != (original / name).read_bytes():
            raise SystemExit(f"Anonymous source payload did not match: {name}")
PY
for tag in "$@"; do
    skopeo copy --all --preserve-digests "oci-archive:$archive" "docker://$tag"
done
