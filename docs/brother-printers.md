# Brother printer compatibility in Tusj 0.4.0

Tusj uses the public API of [Prent 0.1.0](https://pypi.org/project/prent/0.1.0/).
Keep `driver: brother_ql` and your existing printer ID, model, media and
connection URI. Printer selection, label designs, and the print history
database use the existing formats. Save as image supports all existing media IDs.

Brother printing supports monochrome stock at 300 dpi. Check your model and media
pair in [Prent's support matrix](https://github.com/eiaro/prent/blob/v0.1.0/docs/user/supported-printers-and-media.md).
Tusj reports an error for incompatible pairs without changing the configuration.

- Prent 0.1.0 cannot print to `QL-500`, `QL-560`, `QL-600`, `QL-710W`, `QL-720NW`,
  `QL-1100NWB` or `QL-1115NWB`.
- Prent rejects `18`, `39x90` and black/red `62red`. Other media can be restricted
  to specific models.
- The SDK's printable areas for `23x23`, `29x42`, `54x29`, `60x86` and `102`
  differ from Tusj's design dimensions. Tusj rejects these for physical printing
  to preserve the stored layout. They remain available for PNG output.

Each submission carries all copies and requests a cut after each label. Tusj
preserves the color preview and centers short continuous labels at the model's
minimum length. Prent converts the print raster to monochrome with luminance
180 as the first white level.

- **Sent** means the transport accepted the full job. TCP, Linux printer devices
  and write-only USB can only confirm transmission.
- **Printed** requires completion evidence. Prent 0.1.0 can confirm completion
  over bidirectional USB on QL-700 when the printer completes the required status sequence.
- **Failed** is reported as a printer error. A failure after transmission begins
  can leave partial output.
- **Unknown** is reported as an error and recorded as interrupted in history.
  Check the printer before using **Print again**. Tusj never automatically resends.

USB connections use `usb://vendor:product[/serial]`. Supply a serial when
several connected devices match the same IDs. Prent accepts Linux device-file
printing on Linux. Hardware verification for particular models and media is
documented by [Prent](https://github.com/eiaro/prent/blob/v0.1.0/docs/reference/hardware-verification.md).
