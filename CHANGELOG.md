# Changelog

All notable changes to Tusj. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.6.0] - 2027-01-01

### Added

- Label editor: choose **Any endless tape** as the label size to make one design that fits every endless tape, 12–102 mm. It is drawn at 62 mm and scaled when printing, with a smallest readable text size.
- Label editor: on endless tape, the length can follow the content. Long text wraps and moves what is below it down, boxes stretch with what they surround, and elements left out because a field is empty leave no gap.
- Label editor: **How it prints** shows such a design on the tape you choose, with sample content, required fields only or lots of text.
- Label editor: add a **Frame** – simple, double or ornate, the same as on the kitchen labels. It follows the edge of the label on every size and length.
- Label editor: add a **Barcode** – Code 128, EAN-13 or EAN-8 – with fixed content or from a field or data source, with or without the content printed below. Wrong check digits, characters the format can't hold and too little room give an error instead of a barcode that doesn't scan.

### Changed

- **Premade food** and **Spice jar** are now designs in the label editor, so you can change them there. The form and the content are the same; lines are spaced slightly wider, so the labels are a little longer. They are listed with the other designs on the start page.
- The **Kitchen templates** plugin is now called **YAML templates** and is only for your own YAML files. See [templates/README.md](templates/README.md).
- An unknown allergen ID sent through the API or MCP now gives an error. It used to be printed as it was.

Other existing designs print as before.

### Upgrading

No changes are needed. When the new version starts:

- If you never changed `templates/premade_food.yaml` and `templates/spice_jar.yaml`, the new designs take over. The old files are ignored and can be deleted.
- If you changed one of them, it keeps working as it is, and the new design is not added. To switch, delete the file and restart.
- Your own YAML templates keep working.
- The labels keep the default printer they had. The IDs `templates.premade_food` and `templates.spice_jar` still work in the API, MCP and **Print again**; the new ones are `designs.premade_food` and `designs.spice_jar`. `/label-types`, MCP and the print history show the new IDs.
- If **Kitchen templates** is switched off, the new designs are not added until you switch it on. If **Label editor** is switched off, the YAML files stay in use.

If you go back to an earlier version, the new designs may not be shown; the files are kept. The YAML files are used again if they are still in `templates/`.

## [0.5.2] - 2027-01-01

### Added

- Set `auth.scope: mcp` to require the shared token only for MCP and keep the web app and REST API open. The default still protects everything. See [Token only for MCP](README.md#token-only-for-mcp).

### Upgrading

No configuration changes are needed. Update before setting `auth.scope`: earlier versions ignore it and require the token everywhere.

## [0.5.1] - 2027-01-01

### Fixed

- Updating no longer needs `--usb`. The installer recognises an earlier USB setup, maps the printers where they are now and warns if one is missing. It used to reuse the old device path, which could stop the backend from starting after a printer was reconnected.
- Updating with Podman removes the old containers before starting the new ones, avoiding name conflicts in podman-compose. Images are pulled first, so a failed download leaves Tusj running.

### Security

- Update FastAPI to 0.168.5 (with Starlette 1.x), Pillow to 13.0.0 and python-multipart to 0.0.37, which fix known vulnerabilities. Label output is unchanged.
- Update Vite to 8.4.6, which fixes remote code execution through a development server exposed to the network. The published images don't run that server.

### Upgrading

Run the install command again, without `--usb`. See [Updating](docs/usb-printers.md#updating) for how to check USB printers afterwards.

## [0.5.0] - 2026-12-13

### Added

- The optional [MCP server](docs/mcp.md) runs at `/mcp` on the existing backend port 8000. Clients can discover labels and printers, search lookup fields, preview PNGs and submit jobs through the existing print queue and history.
- [Shared token authentication](README.md#shared-token-authentication) protects REST, MCP and the web app with one bearer token. The browser remembers it for the tab session. Use **Settings → Forget token** to remove it.

### Upgrading

MCP and authentication are both disabled by default. Existing installations need no configuration changes. Keep your configuration, persistent data and any `compose.usb.yaml` override when recreating containers.

### Security

The shared token grants full application access. Tusj is designed for trusted private networks. Do not expose Tusj directly to the public internet, even when token authentication is enabled. For remote access, use a trusted VPN or an appropriately secured access gateway. Use HTTPS when transmitting authentication tokens over untrusted networks.

## [0.4.0] - 2026-12-04

### Added

- Recent prints and **Print again** survive restarts. Tusj keeps the last 50 jobs in `data/print-history.sqlite3` and marks unfinished jobs as interrupted after a restart.
- Set a default printer for each label type, including published designs. An explicit printer choice takes precedence, followed by the label, plugin, and system defaults.
- Search, preview, and print the new InvenTree stock item label from your phone. It includes the part name, IPN, stock item ID, quantity, and a QR code for the stock item. The bundled design uses 62 mm endless tape and can be edited for other media.

### Changed

- Ronny Eia makes all Tusj-authored frontend and backend source, including historical revisions, available under the [MIT License](LICENSE). Only historical combined backend distributions containing `brother-ql-next` are additionally offered under GPLv3. Third-party licenses and outstanding [notice and source obligations](docs/distribution.md#historical-distributions) remain in effect.
- Brother QL printing uses the MIT-licensed Prent 0.2.1 SDK. Existing printer settings and label designs keep their identifiers. See [Brother printer compatibility](docs/brother-printers.md) for supported media and how to interpret submission outcomes.
- Compose and the Raspberry Pi installer now default to stable `latest` images for amd64 and arm64. The installer preserves explicit image tags in `.env`. Set `TUSJ_IMAGE_TAG=edge` to follow `main`, or use a version tag to pin a release. Source builds remain available with `--build`.
- Back up the installation’s `data/` directory to preserve print history. On upgrade from v0.3.0, persistent history starts empty because earlier jobs were kept in memory.

### Removed

- Removed `QL-1100NWB`, an erroneous entry in the former brother-ql-next catalog. No Brother printer has that model number. Tusj leaves saved configurations unchanged. If yours uses this identifier, select the model printed on your device.

## [0.3.0] — 2026-11-21

Design your own labels in the browser, with data from InvenTree; USB printers in the installer.

### Labels

- **Label editor** (prototype): design labels in the browser – text, QR codes, icons, boxes and lines placed in mm on a label of a fixed size, with the preview drawn by the backend exactly as it prints. Published designs (`designs/*.json`) appear on the start page like any other label type, can use die-cut labels and run along the tape. Plugins can provide **data sources** for designs; InvenTree offers parts, locations and stock items.
- **More from InvenTree in designs:** a link to the part, location or stock item in InvenTree's web UI (`{part.url}`, becomes a QR code that opens in any phone camera), part parameters such as `{part.param.length}`, and units, keywords, default location, parent location, item count, expiry date and status.

### Running it

- The bundled plugins (InvenTree, Quick label) and the example designs now ship in the backend image, so switching image versions also switches them. `plugins/` is only for your own plugins; old copies of the bundled ones there are ignored.
- **USB printers in the installer:** `install.sh --usb` detects connected Brother QL printers and generates `compose.usb.yaml`, which maps only those devices into the backend container. See [docs/usb-printers.md](docs/usb-printers.md). Tested with a QL-700 on a Raspberry Pi.
- Releases now also publish the image tag `latest`; `edge` stays the default until `compose.yaml` switches over.

### Upgrading

- **Plugins:** InvenTree and Quick label now come with the image. Old copies in `plugins/` (from earlier installs) are ignored, with a note in the log; you can delete them. Your own plugins in `plugins/` load as before.
- **Designs** are kept in `designs/` next to `config.yaml`. The example designs are added once; delete the ones you don't want and they stay deleted.
- The label editor is a prototype for desktop browsers. Printing designs works on the phone like any other label.
- The `v0.2.1` tag had no release notes; its changes (USB printers in the installer) are listed here.

## [0.2.0] — 2026-10-18

Install with one command on a Raspberry Pi, from prebuilt images; Quick label gets emoji and icons.

### Running it

- **One-command install** for a Raspberry Pi or any 64-bit Linux machine: `curl -fsSL https://raw.githubusercontent.com/eiaro/tusj/main/scripts/raspberry-pi/install.sh | bash`. It installs to `/srv/tusj`, prefers Podman and falls back to Docker (`--docker` picks Docker), and prints the right `apt` command if neither is installed. Running it again updates Tusj and keeps `config.yaml` and your own templates and plugins.
- **Prebuilt images** for `linux/amd64` and `linux/arm64` on GitHub Container Registry (`ghcr.io/eiaro/tusj-backend` and `tusj-frontend`), built by GitHub Actions after the backend tests and frontend build pass. `main` is published as `edge` and releases by their version tag (`v0.2.0`). `compose.yaml` pulls `edge` by default; set `TUSJ_IMAGE_TAG` to pin a release. Building from source still works with `--build`.

### Labels

- **Quick label** can show an emoji or an icon instead of a QR code. The *Symbol* field takes `QR https://…` for a QR code, an emoji (`🔥`, `:tada:`) or an emoticon (`:)`, `<3`), or a Material Design Icon (`mdi:home`).
- Plugins get `symbols.symbol_image()` and a `symbol` argument on `layout.qr_beside_text()`; text fields can have a `placeholder` and a `help` text. See [docs/plugins.md](docs/plugins.md).

### Upgrading

- **Quick label:** a link without `QR` in front is no longer turned into a QR code; it shows an explanation instead. Saved labels and *Print again* entries that use the old `qr` field keep working.
- **Emoji** need the `fonts-noto-color-emoji` font, which the backend image includes. Emoji are printed as black-and-white dithered images. Emoji built from several characters (such as 👨‍🍳) are drawn as separate symbols.

## [0.1.0-alpha] — 2026-10-13

The first public version: label printing from your phone to a Brother QL printer, for the kitchen and the workshop.

### Labels

- **Premade food**: title, made date, expiry from presets (+3 days … +1 month) or a custom date, and the 14 EU allergens.
- **Spice jar**: large centred name in a frame (`simple`, `double` or `ornate`), optional expiry.
- **Quick label**: free text, small text and an optional QR code.
- **InvenTree part and stock location**: search as you type; the QR code uses your InvenTree's own barcode format, so the InvenTree app can scan it.
- Your own labels as **YAML templates** in `templates/`, or as **Python plugins** in `plugins/` — see [docs/plugins.md](docs/plugins.md).
- Labels are drawn for the tape that is loaded, from 12 mm to 102 mm endless tape. Short labels are padded to the printer's minimum length.

### App

- Phone-first web app: pick a label type, fill in the form, check the preview at real size, print.
- Copies (1–50), printer choice when printing, and a "recent prints" list with **Print again**.
- English and Norwegian Bokmål; labels print in the language you use. Dark mode follows the device.
- Settings: printers (add, edit, remove, test, network search), plugins (on/off, settings, test, default printer), language.

### Printers

- Brother QL over the network; USB (`usb://…`) and Linux device (`/dev/usb/lp*`) connections are included but not yet tested on hardware.
- A "save as image" printer that writes PNGs instead of printing.
- Several printers, a default printer per plugin, one print queue per printer, and a status check per printer.

### Running it

- Two containers (backend and nginx frontend) for Podman or Docker, with a healthcheck.
- Settings in `config.yaml`, which is not tracked by git; `config.example.yaml` shows the format.
- REST API with interactive docs at `/docs`; `GET /health` reports the version.

### Known limitations

- USB printing is untested on real hardware.
- Over the network the printer can't report back, so an empty roll or open cover isn't detected.
- Die-cut labels aren't supported; narrow tape (12 mm) has no rotated layout yet.
- No login: anyone on your network can change the settings.
- "Recent prints" is cleared when the backend restarts.

See the [roadmap](ROADMAP.md) for what's next.

[Unreleased]: https://github.com/eiaro/tusj/compare/v0.6.0...HEAD
[0.6.0]: https://github.com/eiaro/tusj/compare/v0.5.2...v0.6.0
[0.5.2]: https://github.com/eiaro/tusj/compare/v0.5.1...v0.5.2
[0.5.1]: https://github.com/eiaro/tusj/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/eiaro/tusj/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/eiaro/tusj/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/eiaro/tusj/releases/tag/v0.3.0
[0.2.0]: https://github.com/eiaro/tusj/releases/tag/v0.2.0
[0.1.0-alpha]: https://github.com/eiaro/tusj/releases/tag/v0.1.0-alpha
