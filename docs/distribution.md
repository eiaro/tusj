# Container distribution and source

Ronny Eia licenses Tusj's frontend and backend source code under the [MIT License](../LICENSE). Starting with v0.4.0, the backend uses Prent 0.2.1, also licensed under MIT. See [historical distributions](#historical-distributions) for earlier images.

The application images carry `org.opencontainers.image.licenses=MIT` for Tusj. Each image includes the application license at `/usr/share/licenses/tusj/LICENSE` and [third-party notices](../THIRD_PARTY_NOTICES.md) at `/usr/share/licenses/tusj/THIRD_PARTY_NOTICES.md`. Libraries, fonts, assets and operating-system packages retain their upstream licenses. Including separate GPL or LGPL system components does not by itself change the license of Tusj's application code.

## Obtain the exact sources

For images published through the v0.4.0 workflow, the OCI label `org.opencontainers.image.revision` identifies the Tusj commit. The label `io.github.eiaro.tusj.corresponding-source` identifies the source image, available without authentication or a charge from the same public GHCR package. Retrieve the label from the image you actually downloaded, especially when using the moving `latest` or `edge` tag.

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

The archive of the exact Tusj revision includes application and plugin code, build and installation scripts, Compose and CI recipes, assets, and license notices. The package inventories are taken from the built images, and the per-platform OCI manifest and config identify the exact outputs. The source collector retains matching PyPI source distributions, resolved Rust crates, npm package tarballs, Debian source packages with their Debian patches, Alpine recipes with fetched and verified distfiles, and the Python and NGINX build inputs. Platform-specific npm build tool binaries remain in the lock inventory and are retrieved by `npm ci` when rebuilding. The source image stores the retained files alongside hashes and notices.

Each component's license governs its notice and corresponding-source requirements. For covered components, provide the preferred source for modification, patches and applicable build and installation scripts alongside the binaries. This includes separately distributed system packages. See [GPLv2 §3](https://spdx.org/licenses/GPL-2.0-only.html), [GPLv3 §§1 and 6(d)](https://spdx.org/licenses/GPL-3.0-only.html) and [LGPLv2.1 §§4 and 6](https://spdx.org/licenses/LGPL-2.1-only.html) as applicable.

The project retains the source image while its corresponding application image is available and for any longer period required by the applicable terms. Never overwrite or prune a `source-<run>-<attempt>` tag as part of image cleanup. Retain an operator-controlled backup of the source images if changing registry retention or migrating packages.

## Publication and retention

CI builds the two platform images into an OCI archive, checks their source and revision labels, and assembles source from the resulting inventories. Missing downloads and mismatches fail the build. The publish step uploads the source image first and downloads it anonymously before copying the exact OCI archive to the version, `latest`, `edge`, and SHA tags selected by the existing workflow. PR builds do not publish. This mechanism uses registry images, independently of GitHub Actions artifact expiry.

## Historical distributions

Copyright (c) 2026 Ronny Eia. As copyright holder, Ronny Eia makes all Tusj-authored source code in every historical revision and release available under the [MIT License](../LICENSE), including revisions whose archives predate the root license file.

Ronny Eia additionally offers the historical combined backend distributions containing `brother-ql-next` under the [GNU General Public License version 3](https://spdx.org/licenses/GPL-3.0-only.html). This applies to those combined backends, including v0.2.0, v0.2.1, v0.3.0 and affected `edge` and SHA builds. It does not apply to the frontend or the Prent-based backend. Third-party components retain their original licenses.

These declarations leave historical Git objects and image contents unchanged. They do not by themselves deliver missing notices or corresponding source, or resolve any outstanding distribution obligations.

### Historical source and notice remediation

The earlier images lack the corresponding-source label. The historical inventory covers 22 image indexes and 44 platform images, including builds whose tags have moved. For example, v0.3.0 used backend index `sha256:0cfece2397dc64e5e4ac5b4e32b571000cda2b83efa8829095e78c0bf7e8aca1` and frontend index `sha256:599cb64429d84becd1429e702420242e37f6a4d9238f53f9386d138fbcf463df`.

Match the recovered materials to each digest using its platform manifests, Git revision, package databases, wheel metadata and CI records. Include the older Pillow wheels' bundled libraries and the extra NGINX modules. Supply supplemental notices and corresponding source under new references, with a digest index and clear download directions alongside the affected releases and packages. Verify anonymous access and retain the materials for the required period. If sources cannot be recovered, refer the affected distribution to the project owner for a decision on availability and recipient remediation.
