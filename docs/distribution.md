# Container distribution and source

Tusj's own code remains available under the MIT license. The backend combines Tusj with an imported GPL-3.0-only printer library and is distributed as a combined application under GPLv3. The separate frontend remains MIT for its own code. The bundled operating-system programs, libraries, fonts, and other assets keep their own terms and notices. See [Third-party notices](../THIRD_PARTY_NOTICES.md).

## Obtain the exact sources

For every published image, the OCI label `org.opencontainers.image.revision` identifies the Tusj commit. The label `io.github.eiaro.tusj.corresponding-source` identifies the source image, available without authentication or a charge from the same public GHCR package. Retrieve the label from the image you actually downloaded, especially when using the moving `latest` or `edge` tag:

```sh
image=ghcr.io/eiaro/tusj-backend:v0.4.0
docker pull "$image"
source=$(docker image inspect --format '{{ index .Config.Labels "io.github.eiaro.tusj.corresponding-source" }}' "$image")
docker pull --platform linux/amd64 "$source"
container=$(docker create --platform linux/amd64 "$source" /unused)
mkdir -p tusj-source
docker cp "$container:/source/." tusj-source/
docker rm "$container"
(cd tusj-source && sha256sum -c SHA256SUMS)
```

Use the same process for the frontend or substitute `podman`. The source image is a data container. Extract it without running it. One source image contains inputs for both application architectures.

## What the source offer contains

The archive of the exact Tusj revision includes application and plugin code, build and installation scripts, Compose and CI recipes, assets, and license notices. The package inventories are taken from the built images, and the per-platform OCI manifest and config identify the exact outputs. The source collector retains matching PyPI source distributions, resolved Rust crates, npm package tarballs, Debian source packages with their Debian patches, Alpine recipes with fetched and verified distfiles, and the Python and NGINX build inputs. The pure-Python `typish` 1.9.3 wheel supplies the exact modifiable files because the upstream tag differs. The source image includes both the checked wheel and the upstream packaging recipe and license. Platform-specific npm build tool binaries remain in the lock inventory and are retrieved by `npm ci` when rebuilding. The source image stores the retained files alongside hashes and notices.

This implements the network distribution approach in GPLv3 §6(d). The combined backend is offered under GPLv3 as required by §5. Collection includes the preferred source for modification and the related build and installation scripts described in §1. Separate base-image packages with their own source obligations are included even when they are independently distributed system components. The project retains the source image while its corresponding application image is available. Never overwrite or prune a `source-<run>-<attempt>` tag as part of image cleanup. Retain an operator-controlled backup of the source images if changing registry retention or migrating packages.

## Publication and retention

CI builds the two platform images into an OCI archive, checks their source and revision labels, and assembles source from the resulting inventories. Missing downloads and mismatches fail the build. The publish step uploads the source image first and downloads it anonymously before copying the exact OCI archive to the version, `latest`, `edge`, and SHA tags selected by the existing workflow. PR builds do not publish. This mechanism uses registry images, independently of GitHub Actions artifact expiry.

## Older images

Images published before this mechanism lack the source label. Keep their digests and platform manifests and inventory each architecture by digest before preparing a retrospective source offer. Start with v0.3.0, whose backend index is `sha256:0cfece2397dc64e5e4ac5b4e32b571000cda2b83efa8829095e78c0bf7e8aca1` and frontend index is `sha256:599cb64429d84becd1429e702420242e37f6a4d9238f53f9386d138fbcf463df`. Repeat for earlier versioned releases and the edge and SHA builds. Use the embedded revision, distro package databases, wheel metadata, and original CI build records to reconstruct each build, including the older Pillow wheels' vendored codec libraries and the extra NGINX modules in the old frontend. Archive the exact source and publish an index keyed by the affected image digests with clear directions next to those downloads. Confirm anonymous downloads and retain the sources while those images are offered. If exact sources cannot be recovered for an image, refer the affected publication to the repository owner for a decision on availability and recipient remediation. This change does not modify older images.
