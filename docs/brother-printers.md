# Brother printer compatibility in Tusj 0.4.0

Tusj uses the public API of [Prent 0.2.1](https://pypi.org/project/prent/0.2.1/).
Keep `driver: brother_ql` and your existing printer ID, model, media and
connection URI. Printer selection, label designs, and the print history
database use the existing formats. Save as image supports all existing media IDs.

Tusj lists all 18 Brother models from Prent. The SDK validates each model
and stock combination before printing. To inspect the supported stock for a
model, run `python -c "import prent; print([m.identifier for m in prent.media('QL-700')])"`
in the backend environment.

- The `18` stock remains available for PNG output only. Tusj sends the saved
  `39x90` ID to Prent as `38x90` for the same 38 mm stock.
- Black/red `62red` uses Prent's two-color mode on supported models.
- Tusj sends the saved design at its original pixel dimensions. This includes
  1164 columns on `102`, 598 of the available 602 columns on `54x29`, and
  954 rows on `60x86`. [Prent's release notes](https://github.com/eiaro/prent/releases/tag/v0.2.1)
  flag physical output beyond row 944 as unverified. Check the loaded stock
  before printing over TCP or a device file, where the printer may accept
  another label of the same width.

Each submission carries all copies and requests a cut after each label where
supported. The QL-500 has a manual cutter. Tusj centers short continuous labels
at the model minimum and uses a luminance threshold of 180.

- **Sent** means the transport accepted the full job. TCP, Linux printer devices
  and write-only USB can only confirm transmission.
- **Printed** requires completion evidence. Prent checks for completion on
  bidirectional USB. Physical verification by Prent covers selected QL-700 setups.
- **Failed** is reported as a printer error. A failure after transmission begins
  can leave partial output.
- **Unknown** is reported as an error and recorded as interrupted in history.
  Check the printer before using **Print again**. Tusj never automatically resends.

USB connections use `usb://vendor:product[/serial]`. Supply a serial when
several connected devices match the same IDs. Prent accepts Linux device-file
printing on Linux.
