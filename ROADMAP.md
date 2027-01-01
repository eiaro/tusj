# Roadmap

Tusj is in **alpha**: everything below *Done* works and is tested, but expect rough edges.
Have an idea or need something here sooner? Open an issue.

**Legend:** ✅ done · 🔜 next · 🕐 later · 💡 idea, not decided

---

## ✅ Done

| | |
|---|---|
| **Kitchen labels** | Premade food (made/expiry dates, the 14 allergens) and spice jars (decorative frames), made in the label editor and fitting any endless tape. |
| **Phone-first app** | Template-driven forms, live preview at real size, English and Norwegian, dark mode. |
| **Any tape width** | Labels are drawn for the loaded tape, 12–102 mm endless; sizes scale from a 62 mm design with a readable minimum font. |
| **Plugins** | Python plugins add label types without changing the app: fields (incl. search-as-you-type), settings with secrets, own translations. Broken plugins are isolated. See [docs/plugins.md](docs/plugins.md). |
| **InvenTree** | Part, stock location and stock item labels. The bundled stock item design is editable and shows the part name, IPN, stock item ID and quantity. QR codes use the instance's own barcode format (`/api/barcode/generate/`, JSON fallback on older versions). |
| **Quick label** | Free text with an optional QR code, emoji or Material Design icon; also the example plugin. |
| **Several printers** | Brother QL via [Prent](docs/brother-printers.md) over TCP, USB or a Linux printer device, a "save as image" printer, label size per printer, defaults per label type and plugin, printer choice when printing, a queue per printer. |
| **Everyday use** | Copies (one job, cut between), persistent recent prints with *print again*, printer status in Settings, network search for printers. |
| **Running it** | Podman/Docker containers with a healthcheck; `config.yaml` kept out of git; backend test suite (pytest). |
| **Easy install** | One `curl` command installs to `/srv/tusj` from multi-architecture images (amd64/arm64) published by GitHub Actions. |
| **Raspberry Pi and USB** | Runs on a Pi (ARM64) with a QL-700 over USB, tested on real hardware. `install.sh --usb` finds connected QL printers and maps only those into the container. See [docs/usb-printers.md](docs/usb-printers.md). |
| **Label editor** | Design labels in the browser: text, QR codes, barcodes, icons and boxes placed in mm, with a preview drawn by the backend exactly as it prints. Die-cut labels, landscape, text that shrinks to fit, and data from plugins (InvenTree parts, locations, stock items) dragged onto the label. Published designs appear on the start page and can be printed through the API. |
| **Releases** | Version number in the API and the app, release notes in [CHANGELOG.md](CHANGELOG.md), and versioned images. Compose and the installer default to stable `latest` images for amd64 and arm64. Set `TUSJ_IMAGE_TAG` to pin a version or opt into `edge`. |

### [v0.5.0 — Integration and security](https://github.com/eiaro/tusj/milestone/3)

- [x] [#1](https://github.com/eiaro/tusj/issues/1) Add an embedded [MCP server](docs/mcp.md) for label discovery, lookup, preview and printing.
- [x] [#7](https://github.com/eiaro/tusj/issues/7) Add [optional shared token authentication](README.md#shared-token-authentication) for REST, MCP and the web app.

### v0.5.1 — Maintenance

- [x] [#17](https://github.com/eiaro/tusj/issues/17) Simplify upgrades while preserving USB printer device mappings.
- [x] Update dependencies with known vulnerabilities.

### v0.5.2 — MCP-only token

- [x] Optionally require the [shared token only for MCP](README.md#token-only-for-mcp).

### [v0.6.0 — Unified label editor](https://github.com/eiaro/tusj/milestone/2)

- [x] [#2](https://github.com/eiaro/tusj/issues/2) Migrate built-in YAML label templates to editor designs.
  - [x] Designs that fit any endless tape, with a length that follows the content.
  - [x] Decorative frames in the editor.
  - [x] Premade food and spice jars as editor designs.
- [x] [#6](https://github.com/eiaro/tusj/issues/6) Add Code 128 and EAN barcode elements.

---

## 🔜 Next

No release is planned yet. See *Later* for what is waiting.

---

## 🕐 Later

### Editor backlog

- [ ] Images (logos) as elements.
- [ ] Editing on a phone or tablet. Printing designs already works there.

### USB printers

- [ ] Verify on hardware when USB printing reports *printed* and how it reports errors such as an empty roll or wrong tape.
- [ ] Search for USB printers in Settings, not only in the installer.

### Layout helpers for plugins

The label editor has die-cut labels, landscape and shrink to fit; Python plugins still draw on endless tape.

- [ ] Die-cut and landscape labels for plugins.
- [ ] Rotated layout for narrow endless tape (12–18 mm): text along the tape instead of words broken over many lines.
- [ ] Barcodes and images in `layout`, shared with the editor.

### Project

- [x] CI on every push: backend tests and the frontend build (GitHub Actions, before images are published).
- [ ] Frontend tests.

---

## 💡 Ideas

Not decided — say so if you'd use one of these.

- **Print from inside InvenTree**: an InvenTree plugin that sends jobs to Tusj, as an alternative to searching in Tusj.
- **Install plugins from the app** (upload or git URL) instead of copying them into `plugins/`.
- **A4 reports** on an ordinary office printer over IPP/AirPrint, e.g. a parts list or a sheet of labels.
- **Black/red printing** on two-colour tape (DK-22251), e.g. allergens in red.

---

## Design decisions

| Topic | Decision |
|---|---|
| Plugins | Python plugins, not only YAML: plugins need to fetch and process data. They are trusted code, installed by whoever runs Tusj. |
| Frontend | Plugins never need frontend code; the app builds forms and settings from what the backend describes. |
| InvenTree | Tusj fetches from InvenTree (search in Tusj → print). An InvenTree-side plugin is not ruled out (see *Ideas*). |
| Default printer | Installation-wide. Explicit choice takes precedence over the label type, plugin, and system defaults, in that order. |
| Access | Trusted private networks only. One optional shared bearer token grants full access, required everywhere or only for MCP. |
| Running on a Pi | In containers, with only the detected USB printers mapped in. |
| Own labels | Designed in the label editor and stored as JSON in `designs/`; Python plugins are for labels that need code, and can provide data to designs. |

## Known limitations

- Over the network a QL printer can't report back, so the status is *sent*: an empty roll or an open cover isn't detected.
- Plugins can use only what ships in the image (Pillow, httpx, qrcode, PyYAML and the standard library); anything else needs a custom image.
- Changes in the InvenTree API or barcode format could break the InvenTree plugin; its API calls are kept in one place to make that easy to fix.
