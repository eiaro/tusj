# Third-party notices

Tusj's frontend and backend source code is [MIT-licensed](LICENSE). The MIT image label describes Tusj's application code. Bundled third-party materials retain their upstream terms, notices and applicable source obligations. See [historical distributions](docs/distribution.md#historical-distributions) for the additional GPLv3 offer limited to earlier combined backends containing `brother-ql-next`.

| Component | License and notice location |
| --- | --- |
| [Prent 0.2.1](https://pypi.org/project/prent/0.2.1/) | MIT. The backend carries the upstream license under `/usr/share/licenses/tusj/Prent/LICENSE`. The installed distribution retains its metadata and license. |
| [MCP Python SDK 1.30.0](https://pypi.org/project/mcp/1.30.0/) | MIT. The backend retains the SDK license in the installed Python distribution. |
| [Material Design Icons](https://pictogrammers.com/library/mdi/) | Apache-2.0 for the webfont, verified against `@mdi/font` 7.4.47. Keep the [bundled Pictogrammers notice](backend/assets/mdi/LICENSE) and [full Apache license](licenses/Apache-2.0.txt) with it. The original notice describes terms for other Pictogrammers files as well. |
| DejaVu and Noto Color Emoji fonts | Debian `fonts-dejavu-core` and `fonts-noto-color-emoji`. See their `/usr/share/doc/<package>/copyright` files for the upstream and Debian notices. |
| CPython and backend Python packages | PSF terms for CPython, and per-package terms for the libraries. See installed Python distribution notices, and the exact package metadata and original source archives in the source image. Pillow and PyYAML are built at their existing pinned versions against Debian libraries, with the build-time package list recorded in `/usr/share/licenses/tusj/wheel-build-packages.tsv`. |
| Svelte and frontend dependencies | Per-package terms, including MIT, Apache-2.0, BSD, ISC and MPL-2.0. Package notices are copied from the installed npm packages into `/usr/share/licenses/tusj/npm/`. Build-only tools are identified in the lockfile and source image. |
| Debian runtime packages | Per-package terms. Debian copyright and common license files stay in `/usr/share/doc` and `/usr/share/common-licenses`. The source image contains the exact Debian source packages, including patches and build recipes. |
| NGINX and Alpine runtime packages | NGINX's BSD-style notice stays at `/usr/share/licenses/nginx/`. Alpine is an aggregation of separately licensed system programs, including GPL-covered BusyBox and apk-tools. The source image includes package records and exact packaging recipes, patches and upstream inputs. |

Instructions for obtaining the sources and their inventory by image are in [docs/distribution.md](docs/distribution.md).
