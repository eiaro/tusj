#!/usr/bin/env bash
# Copy actual package databases and notices without running the target architecture.
set -euo pipefail
service=$1
image=$2
platform=$3
out=$4
mkdir -p "$out"
container=$(docker create --platform "$platform" "$image")
trap 'docker rm "$container" >/dev/null' EXIT
docker image inspect "$image" > "$out/image.json"
docker cp "$container:/usr/share/licenses/tusj" "$out/tusj-notices"
cmp LICENSE "$out/tusj-notices/LICENSE"
cmp THIRD_PARTY_NOTICES.md "$out/tusj-notices/THIRD_PARTY_NOTICES.md"
docker cp -L "$container:/etc/os-release" "$out/os-release"
if [[ $service == backend ]]; then
    docker cp "$container:/var/lib/dpkg/status" "$out/dpkg-status"
    docker cp "$container:/usr/local/lib/python3.12/site-packages" "$out/site-packages"
    mkdir -p "$out/python"
    for info in "$out"/site-packages/*.dist-info; do
        target="$out/python/$(basename "$info")"
        mkdir -p "$target"
        cp "$info/METADATA" "$info/RECORD" "$target/"
        find "$info" -type f \( -iname 'licen[cs]e*' -o -iname 'copyright*' -o -iname 'notice*' -o -iname 'authors*' -o -iname 'copying*' \) \
            -exec cp '{}' "$target/" \;
    done
    find "$out/site-packages" -type f \( -name '*.so' -o -name '*.so.*' \) \
        -printf '%P\n' | sort > "$out/python-native-files"
    if grep -E '^(pillow|pyyaml)\.libs/' "$out/python-native-files"; then
        printf 'Unexpected prebuilt native libraries in a source-built Python wheel\n' >&2
        exit 1
    fi
    # Do not mistake installed native binaries for Corresponding Source.
    rm -rf -- "$out/site-packages"
    docker cp "$container:/usr/share/doc" "$out/debian-doc"
    find "$out/debian-doc" -type f ! -name copyright -delete
    docker cp "$container:/usr/share/common-licenses" "$out/debian-common-licenses"
    cmp backend/assets/mdi/LICENSE "$out/tusj-notices/Pictogrammers/LICENSE"
    cmp "$out/python/prent-0.2.1.dist-info/LICENSE" "$out/tusj-notices/Prent/LICENSE"
    if compgen -G "$out/python/brother_ql_next-*.dist-info" >/dev/null ||
       compgen -G "$out/python/pyusb-*.dist-info" >/dev/null; then
        printf 'Unexpected legacy Brother library in the backend image\n' >&2
        exit 1
    fi
else
    docker cp "$container:/lib/apk/db/installed" "$out/apk-installed"
    docker cp "$container:/usr/share/licenses/nginx" "$out/nginx-notices"
    test -s "$out/tusj-notices/npm/node_modules/svelte/LICENSE.md"
fi
