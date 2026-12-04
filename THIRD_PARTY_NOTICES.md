# Third-party notices

Tusj's own source code is MIT-licensed (see [LICENSE](LICENSE)). The combined backend application is distributed under GPL version 3, owing to its direct use of `brother-ql-next` 0.12.0. Independently distributed Tusj code, including the frontend, retains its MIT license. Bundled third-party materials retain their upstream terms and notices.

| Component | License and notice location |
| --- | --- |
| [brother-ql-next 0.12.0](https://pypi.org/project/brother-ql-next/0.12.0/) | GPL-3.0-only. The backend carries the full upstream license under `/usr/share/licenses/tusj/GPL-3.0.txt`. The installed distribution retains its upstream metadata and license files. |
| [Material Design Icons](https://pictogrammers.com/library/mdi/) | Apache-2.0 for the webfont, verified against `@mdi/font` 7.4.47. Keep the [bundled Pictogrammers notice](backend/assets/mdi/LICENSE) and [full Apache license](licenses/Apache-2.0.txt) with it. The original notice describes terms for other Pictogrammers files as well. |
| DejaVu and Noto Color Emoji fonts | Debian `fonts-dejavu-core` and `fonts-noto-color-emoji`. See their `/usr/share/doc/<package>/copyright` files for the upstream and Debian notices. |
| CPython and backend Python packages | PSF terms for CPython, and per-package terms for the libraries. See installed Python distribution notices, and the exact package metadata and original source archives in the source image. Pillow and PyYAML are built at their existing pinned versions against Debian libraries, with the build-time package list recorded in `/usr/share/licenses/tusj/wheel-build-packages.tsv`. The [typish MIT notice](licenses/typish-1.9.3.txt) accompanies its wheel-only release. |
| Svelte and frontend dependencies | Per-package terms, including MIT, Apache-2.0, BSD, ISC and MPL-2.0. Package notices are copied from the installed npm packages into `/usr/share/licenses/tusj/npm/`. Build-only tools are identified in the lockfile and source image. |
| Debian runtime packages | Per-package terms. Debian copyright and common license files stay in `/usr/share/doc` and `/usr/share/common-licenses`. The source image contains the exact Debian source packages, including patches and build recipes. |
| NGINX and Alpine runtime packages | NGINX's BSD-style notice stays at `/usr/share/licenses/nginx/`. Alpine is an aggregation of separately licensed system programs, including GPL-covered BusyBox and apk-tools. The source image includes package records and exact packaging recipes, patches and upstream inputs. |

Instructions for obtaining the sources and their inventory by image are in [docs/distribution.md](docs/distribution.md).
