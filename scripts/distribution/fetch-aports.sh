#!/bin/sh
# Runs only in a disposable Alpine source-fetching container.
set -eu
apk add --no-cache abuild bash ca-certificates
export SRCDEST=/work/distfiles
export DISTFILES_MIRROR=https://distfiles.alpinelinux.org/distfiles/v3.24
mkdir -p "$SRCDEST"
find /work -name APKBUILD -type f | while IFS= read -r recipe; do
    (cd "$(dirname "$recipe")"; abuild -F fetch verify)
done
chown -R "$1:$2" /work
