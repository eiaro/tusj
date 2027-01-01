<h1 align="center">Tusj</h1>

<p align="center"><em>The marker pen for your kitchen — and your workshop.</em><br>
Print labels for freezer bags, leftovers, spice jars and parts bins from your phone, on a Brother QL label printer.</p>

<p align="center">
  <img src="docs/images/labels.png" alt="Four example labels: a premade food label with dates and allergens, a spice jar label with a decorative frame, an InvenTree part label with a QR code, and a quick label with a QR code" width="760">
</p>

---

## What it does

- **Made for the phone.** Pick what you're labelling, fill in a few fields, see the label at real size, print.
- **Kitchen labels out of the box.** Premade food with made/expiry dates and the 14 allergens, spice jars with a decorative frame. Both can be changed in the label editor.
- **Design your own in the browser.** A label editor on the computer: drag text, QR codes, icons and lines onto the label, see exactly what will print, publish — and it shows up on the phone like any other label.
- **Data from anywhere.** Plugins look up the data a label needs. Included: **InvenTree** parts, locations and stock items (with a QR code the InvenTree app can scan), and a **quick label** with free text and a QR code.
- **Any QL printer, any tape.** Network, USB or Linux device; 12–102 mm endless tape. Several printers, a default per plugin, copies, and a "print again" list.
- **English and Norwegian**, and easy to translate. Labels print in the language you use.
- **Self-hosted.** Two small containers on a Raspberry Pi or any Linux box on your home network.

<p align="center">
  <img src="docs/images/app-home.png" alt="Start page: tiles for Premade Food, Spice Jar, InvenTree part, InvenTree location and Quick label" width="240">
  <img src="docs/images/app-form.png" alt="Premade food form: title, made date, expiry presets and allergen grid" width="240">
  <img src="docs/images/app-preview.png" alt="Label preview at real size with 62 mm and 28 mm dimensions, a copies counter and the print button" width="240">
</p>
<p align="center"><sub>Pick a label type → fill in → check the preview at real size → print. Dark mode follows your phone.</sub></p>

## Quick start

You need a Brother QL label printer on your network and a 64-bit Linux machine with [Podman](https://podman.io) or Docker — typically a Raspberry Pi. Run this on it:

```bash
curl -fsSL https://raw.githubusercontent.com/eiaro/tusj/main/scripts/raspberry-pi/install.sh | bash
```

The installer pulls prebuilt images, so nothing is compiled on the machine. Open **`http://<host>:8080`** on your phone, go to **⚙ Settings → Printers** and add your printer — **Find printer on the network** fills in the address and model for you. Details, updating and building from source are below.

### Raspberry Pi installation

Tusj needs a **64-bit OS**: on a Raspberry Pi 3, 4 or 5, install *Raspberry Pi OS Lite (64-bit)* with Raspberry Pi Imager. The installer stops with an explanation on a 32-bit OS.

The installer and Compose pull the latest stable release for both services by default. To pin a release, set `TUSJ_IMAGE_TAG=v0.6.0` in `/srv/tusj/.env`. To opt into builds from `main`, set `TUSJ_IMAGE_TAG=edge`. You can also pass the variable in the environment of the installer.

```bash
curl -fsSL https://raw.githubusercontent.com/eiaro/tusj/main/scripts/raspberry-pi/install.sh | bash
```

The installer downloads the source, then puts the application, `compose.yaml` and initial configuration in `/srv/tusj`. It pulls the prebuilt multi-architecture images from GHCR and starts Tusj. It prefers Podman when Podman Compose is available and otherwise uses Docker Compose. The install directory must be writable by the user running the command; prepare it if needed with `sudo install -d -o "$(id -u)" -g "$(id -g)" /srv/tusj`.

**Starting after a reboot.** With rootless Podman, the installer enables lingering for your user and `podman-restart.service`, so Tusj comes back after a reboot or power cut. If it isn't allowed to enable lingering, it prints the one command to run (`sudo loginctl enable-linger <user>`). With Docker, the Docker service must be enabled at boot.

**Updating.** Run the same command again, without `--usb` even if you use a USB printer: the installer finds the earlier USB setup and refreshes it ([details](docs/usb-printers.md#updating)). The installer keeps `/srv/tusj/.env`, including any explicit image tag. If you previously used the implicit `edge` default, the next installer run pulls `latest` unless you set `TUSJ_IMAGE_TAG=edge`. `config.yaml`, your designs from the label editor and files you added to `templates/` or `plugins/` are kept. If you changed a file that ships with Tusj, it is replaced by the new version and your copy is kept next to it as `<file>.local-<date>` — give your own label types new file names to avoid that.

To choose Docker explicitly, pass `--docker` to the script:

```bash
curl -fsSL https://raw.githubusercontent.com/eiaro/tusj/main/scripts/raspberry-pi/install.sh | bash -s -- --docker
```

**USB printers.** Connect and switch on the printer, then add `--usb` (`… | bash -s -- --usb`, or `./scripts/raspberry-pi/install.sh --usb` from a checkout). The installer lists the Brother QL printers it finds, maps only those into the backend container, and tells you about any step that needs `sudo`. Then add the printer in Tusj with `usb://0x04f9:0x2042` (the ID it printed). Run it again with `--usb` after connecting another printer. Details, permissions, reboot behaviour and troubleshooting: [docs/usb-printers.md](docs/usb-printers.md).

**Hardware.** I run Tusj on a Raspberry Pi mounted under a Brother QL-700. The base I designed for that (magnetic mount, cable management) is [for sale on Cults3D](https://cults3d.com/en/3d-model/tool/brother-ql-700-raspberry-pi-base-magnetic-mount-cable-management). It's not needed to use Tusj.

GitHub Actions runs the backend tests and the frontend build first, then builds `linux/amd64` and `linux/arm64` images for pull requests and publishes them to GHCR on pushes to `main` (tagged `edge`) and version tags (`v*`). Stable releases also publish `latest`. The first time the packages are published, make `tusj-backend` and `tusj-frontend` public in their GitHub package settings if the Pi should pull images without registry credentials.

<details>
<summary>Podman in WSL</summary>

Without systemd, builds fail with `sd-bus call: Permission denied`. Tell Podman to use cgroupfs in `~/.config/containers/containers.conf`:

```toml
[engine]
cgroup_manager = "cgroupfs"
events_logger = "file"
```
</details>

## Label types

| | |
|---|---|
| <img src="docs/images/label-premade.png" alt="Premade food label" width="320"> | **Premade food** — title, made date, expiry from presets (+3 days … +1 month) or a custom date, and allergens. |
| <img src="docs/images/label-spice.png" alt="Spice jar label with an ornate frame" width="320"> | **Spice jar** — big centred name in a decorative frame, optional expiry. Choose a simple, double or ornate frame in the label editor. |
| <img src="docs/images/label-part.png" alt="InvenTree part label with QR code" width="320"> | **InvenTree part / location** — search as you type; the QR code uses your InvenTree's own barcode format, so scanning it in the InvenTree app opens the part. |
| | **InvenTree stock item** — once the InvenTree plugin is configured, open the stock item tile and search by part, serial number or batch. Select a result to preview or print its part name, IPN, stock item ID, quantity and a QR code for that stock item. |
| <img src="docs/images/label-quick.png" alt="Quick label with QR code" width="320"> | **Quick label** — free text, small text and an optional symbol: a QR code (`QR https://…`, a link, a Wi-Fi password, anything), an emoji (`🔥`, `:tada:`, `:)`) or a [Material Design Icon](https://pictogrammers.com/library/mdi/) (`mdi:home`). |

Labels are drawn for the tape that is loaded, from 12 mm up to 102 mm — here the same part on 29 mm tape:

<img src="docs/images/label-part-29mm.png" alt="The InvenTree part label on 29 mm tape" width="190">

### Your own labels

**The label editor** is the easiest way: open **✎** at the top of the app on a computer.

<p align="center">
  <img src="docs/images/editor.png" alt="The label editor: an InvenTree part label with a QR code, name, IPN and description on the canvas, the Data panel on the left listing part variables with sample values, and label settings on the right" width="760">
</p>

- **Place things in mm** on a label of a fixed size — text, QR codes, barcodes, icons ([Material Design Icons](https://pictogrammers.com/library/mdi/) or emoji), boxes, lines and a decorative frame that follows the edge of the label. Drag to move, handles to resize, with snapping, undo and keyboard shortcuts.
- **What you see is what prints:** the label on the screen is drawn by the backend with the same code that prints it.
- **Data:** add fields that are filled in when printing (text, dates with presets, choices, allergens), and pick a data source such as an InvenTree part. Drag a field or a variable onto the label from the **Data** panel; search for a real part to see the label with real data.
- **Endless or die-cut labels**, across or along the tape, text per language.
- **Fit any tape.** Choose *Any endless tape* as the label size, and one design works on 12–102 mm: it is drawn at 62 mm and scaled when printing. The length follows the content – long text wraps and moves what is below it down, and empty fields leave no gap. *How it prints* shows the result on each tape. QR codes and barcodes are scaled too, so check that they are large enough on narrow tape.
- **Barcodes:** Code 128, EAN-13 and EAN-8, with fixed content or from a field or data source. EAN numbers must have all digits and a correct check digit. A barcode that isn't valid, or has too little room for bars that scan, gives an error and is not printed. The narrowest bar is at least 0.17 mm; for goods that will be scanned in shops, make an EAN-13 at least 39 mm wide, which gives the standard size.
- **Publish**, and the label appears on the start page. Designs are saved as JSON in `designs/`.

The labels that come with Tusj – **Premade food**, **Spice jar**, **Freezer bag** and the InvenTree designs – are added to `designs/` the first time a version with them starts. Open one in the editor to change it. Updates keep your edits and don't bring back designs you deleted. Premade food and Spice jar fit any endless tape; the others are made for 62 mm.

A published design is also a label type in the API, so other systems can print it and Tusj looks up the data: `POST http://<host>:8000/print/designs.<design>` with `{"part": 12}` prints part 12 from InvenTree on your design.

For labels the editor can't draw:

- **A YAML file** in `templates/` still works for simple labels — see [templates/README.md](templates/README.md). The label editor can do more, so use that for new ones.
- **A Python plugin** in `plugins/<name>/plugin.py` can fetch data from anywhere and draw anything, with search-as-you-type fields, settings (including secrets) and its own translations. See **[docs/plugins.md](docs/plugins.md)**; the bundled `backend/bundled_plugins/quick_label` is a small example and `backend/bundled_plugins/inventree` a complete one.

Plugins are switched on and off, and configured, under **Settings → Plugins**.

## Printers

Set up printers under **Settings → Printers**. Each printer knows which tape is loaded, and the preview is drawn for the printer you print to.

- **Brother QL** over the network (`tcp://host`), USB (`usb://0x04f9:0x209d`) or a Linux device (`file:///dev/usb/lp0`). See [Brother printer compatibility](docs/brother-printers.md) for supported configurations and print outcomes.
- **Save as image** writes each label as a PNG to `prints/<printer id>/` instead of printing — handy for trying out a plugin without using labels.

Under **Settings → Printers → Default printers by label**, choose a printer for any label type, including published editor designs. For example, set InvenTree parts to a 29 mm printer and stock locations to a 62 mm printer. Choose **Use plugin or system default** to clear a label's preference.

Preview and printing use your explicit selection first, then the label's default, the plugin's default, and finally the first configured printer. Missing saved printers are skipped. An explicit printer that no longer exists returns an error. If the chosen printer has incompatible media, select a compatible printer or change the loaded media.

Preferences are saved in the optional `label_printers` mapping in `config.yaml`, using full label IDs such as `inventree.part` or `designs.inventree-stock-item` as keys and printer IDs as values. Plugin defaults still use `plugins.<plugin>.printer`. Jobs to the same printer are queued. Settings shows whether each printer answers and lists the last 50 prints with **Print again**.

> Over the network a QL printer can't report back, so the status is "sent" — an empty roll or an open cover isn't detected. USB can report back.

### Print history

Tusj creates `data/print-history.sqlite3` on first startup, including when upgrading an installation without a database. On upgrade from v0.3.0, the database starts empty because earlier jobs were kept in memory. The installer keeps it under `/srv/tusj/data/` by default, and Compose mounts that directory at `/data` in the backend. For a standalone backend, set `TUSJ_DATA_DIR` to use a different writable directory. Keep the data directory with the installation when recreating the container.

Recent prints shows the newest 50 jobs. Tusj removes older finished records as new results are recorded. It retains unfinished records until they finish or a backend restart marks them interrupted. An interrupted job may already have reached the printer. Tusj never replays it automatically. Use **Print again** only after checking the output. A saved job uses its original printer if that printer still exists, or the label's current default otherwise. Reprinting still requires an available label type and compatible media.

Stop the backend before copying or restoring the data directory for a backup. Rootful Docker can create the database as root, so use an account that can read it for the backup. Back up `prints/` separately if you want to keep saved PNGs. History stores submitted label inputs for reprinting, so it can contain personal or inventory data. Plugin settings, credentials and API tokens from configuration are excluded. Keep secrets out of label text and QR contents. Anyone who can access Tusj can read its print history, so protect the database and backups as you would the label data.

If Tusj cannot record a job before submission, it stops before sending anything. If recording the outcome fails after a submission attempt, Tusj reports the driver outcome with a history warning. Check the printer or output file before retrying.

## Configuration

Printer and plugin settings live in `config.yaml` and can be edited from the app. Git ignores this file because it holds plugin API tokens. See `config.example.yaml` for the format. Set `TUSJ_CONFIG=/path/to/other.yaml` to use a different file.

| | |
|---|---|
| App | `http://<host>:8080` |
| API | `http://<host>:8000` — interactive docs at `/docs` |
| [Optional MCP server](docs/mcp.md) | `http://<host>:8000/mcp` — disabled by default, trusted networks only |
| Health | `GET /health`, used by the container healthcheck |
| Mounted into the backend | `config.yaml`, `templates/`, `plugins/` (your own), `designs/`, `prints/`, `data/` |

## Shared token authentication

Tusj is designed for trusted private networks. Do not expose Tusj directly to the public internet, even when token authentication is enabled. For remote access, use a trusted VPN or an appropriately secured access gateway. Use HTTPS when transmitting authentication tokens over untrusted networks.

Authentication is off by default. Without it, anyone who can reach Tusj can change settings,
read history and print. **One shared token grants full application access**, including REST,
the web app and MCP when enabled. There are no per-client permissions.

Generate a fresh token locally with `python3 -c 'import secrets; print(secrets.token_urlsafe(32))'`.
In `config.yaml`, replace the empty string with that generated value before starting the backend.

```yaml
auth:
  enabled: true
  token: ""  # paste the generated token here
```

Protect this plaintext file and its backups. An empty or malformed token prevents startup
when enabled. Restart the backend after changing authentication. If your editor replaces
the bind-mounted file, recreate the backend with your existing Compose files, including
`compose.usb.yaml` on USB installations. To revoke a token, replace it with a newly generated
one, restart or recreate the backend and update each client. Setting `enabled: false`
restores unauthenticated access.

The web app prompts for the token and remembers it in the tab's session storage.
Choose **Settings → Forget token** to remove it. The static frontend remains public.
The backend checks the bearer header before serving REST, API documentation and MCP.
Missing or invalid credentials return HTTP 401. Anonymous `GET /health` returns only
`{"status":"ok"}` when protected. Authenticated health requests retain full diagnostics.

### Token only for MCP

To use the web app without a token while MCP clients need one, add `scope: mcp` and restart the backend:

```yaml
auth:
  enabled: true
  token: ""  # paste the generated token here
  scope: mcp  # default: all
```

Only `/mcp` then requires the token. **The REST API is as open as the web app**, because the web app uses it.
Anyone who can reach Tusj can still print, read history and change settings. The token keeps
unauthorized MCP clients out, but doesn't protect Tusj itself.

### Using the token with REST

For REST, save one line, `Authorization: Bearer YOUR_GENERATED_TOKEN`, in a private file
such as `~/.tusj-header` readable only by you. Keep tokens out of URLs and command arguments.

```bash
curl --fail --header "@$HOME/.tusj-header" http://tusj.local:8000/printers
```

See [Claude Desktop with mcp-remote](docs/mcp.md#claude-desktop-with-mcp-remote)
for the same credential with an MCP client.

## Translations

Tusj ships in English and Norwegian Bokmål; the language follows the browser and can be changed under Settings. To add a language, e.g. Swedish (`sv`):

1. Copy `frontend/src/locales/en.js` to `sv.js`, translate it, and register it in `frontend/src/i18n.svelte.js`.
2. Add `"sv"` to `LANGUAGES` in `backend/i18n.py` (and a date format in `format_date` if it differs from English).
3. Add `sv:` entries to the names, labels and texts in `backend/example_designs/*.json` and `backend/allergens.yaml`. Anything left out falls back to English.

## Development

| | |
|---|---|
| Backend | Python, FastAPI, Pillow, [Prent](https://github.com/eiaro/prent) — `backend/` |
| Frontend | Svelte 5 + Vite — `frontend/` |
| Containers | `backend/Containerfile`, `frontend/Containerfile` (nginx), `compose.yaml` |

```bash
# Build and run the containers from source instead of pulling images
cp config.example.yaml config.yaml   # create it first, or the runtime makes a folder with that name
podman compose up -d --build

# Backend, with reload
cd backend && pip install -r requirements-dev.txt
uvicorn main:app --reload --port 8000

# Frontend; proxies /api to localhost:8000
cd frontend && npm install && npm run dev

# Tests (Linux/WSL: fake printers listen on loopback addresses)
cd backend && python -m pytest
```

The tests never touch your `config.yaml` or a real printer.

## Status

**Alpha** — it works, but expect rough edges. Known gaps:

- The label editor is new and made for a computer, not the phone. Images aren't in it yet.
- Die-cut labels only work with designs from the label editor, and narrow tape (12 mm) would look better with rotated text.
- The optional shared token grants the same access to every client. It can cover everything or only MCP.

What's new is in the **[changelog](CHANGELOG.md)**, what's next in the **[roadmap](ROADMAP.md)**.

## License

Ronny Eia licenses Tusj's frontend and backend source code, including all historical revisions, under the [MIT License](LICENSE). Copyright (c) 2026 Ronny Eia. The backend uses MIT-licensed [Prent 0.2.1](https://pypi.org/project/prent/0.2.1/). Third-party components retain their upstream licenses, including the [Pictogrammers terms](backend/assets/mdi/LICENSE) for Material Design Icons.

The [historical GPLv3 offer](docs/distribution.md#historical-distributions) covers only earlier combined backend distributions containing `brother-ql-next`.

Instructions for downloading the exact sources for a container build are in [Container distribution and source](docs/distribution.md). See also [Third-party notices](THIRD_PARTY_NOTICES.md).

If Tusj is useful to you, you can [buy me a coffee on Ko-fi](https://ko-fi.com/eiaro).
