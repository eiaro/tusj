"""What is loaded in the printer: tape width, endless or die-cut, resolution, colours."""
from dataclasses import dataclass

from i18n import AppError

DPI = 300
DOTS_PER_MM = DPI / 25.4


@dataclass(frozen=True)
class Media:
    id: str                 # Tusj label identifier, e.g. "62", "29", "62x29"
    tape_mm: float          # physical tape width
    width_px: int           # printable width
    height_px: int | None   # printable height for die-cut labels; None for endless tape
    feed_px: int            # blank tape the printer feeds before and after an endless label
    two_color: bool         # black/red tape

    @property
    def endless(self) -> bool:
        return self.height_px is None

    @property
    def printable_mm(self) -> float:
        return self.width_px / DOTS_PER_MM

    @classmethod
    def from_label(cls, label_id: str) -> "Media":
        label_id = str(label_id)
        try:
            tape_mm, _, width_px, height_px, feed_px, two_color = MEDIA_GEOMETRY[label_id]
        except KeyError:
            raise AppError(400, "unknown_media", f"Unknown label type '{label_id}'", media=label_id)
        return cls(label_id, tape_mm, width_px, height_px, feed_px, two_color)

    def dimensions(self, image_height_px: int) -> dict:
        """Physical size of the printed label in mm, including blank feed for endless tape."""
        if self.endless:
            feed_mm = self.feed_px / DOTS_PER_MM
            length_mm = image_height_px / DOTS_PER_MM + 2 * feed_mm
        else:
            length_mm = self.height_px / DOTS_PER_MM
            feed_mm = (length_mm - image_height_px / DOTS_PER_MM) / 2
        return {
            "tape": round(self.tape_mm, 1),
            "printable": round(self.printable_mm, 1),
            "length": round(length_mm, 1),
            "feed": round(feed_mm, 1),
        }


# Existing Tusj design and preview dimensions, recorded from the v0.4.0
# application. These are also used by PNG printers and saved designs.
# Tape width/length in mm, printable width/length in dots, feed, two-color.
MEDIA_GEOMETRY = {
    "12": (12, None, 106, None, 35, False),
    "18": (18, None, 234, None, 14, False),
    "29": (29, None, 306, None, 35, False),
    "38": (38, None, 413, None, 35, False),
    "50": (50, None, 554, None, 35, False),
    "54": (54, None, 590, None, 35, False),
    "62": (62, None, 696, None, 35, False),
    "62red": (62, None, 696, None, 35, True),
    "102": (102, None, 1164, None, 35, False),
    "103": (104, None, 1200, None, 35, False),
    "17x54": (17, 54, 165, 566, 0, False),
    "17x87": (17, 87, 165, 956, 0, False),
    "23x23": (23, 23, 202, 202, 0, False),
    "29x42": (29, 42, 306, 425, 0, False),
    "29x90": (29, 90, 306, 991, 0, False),
    "39x90": (38, 90, 413, 991, 0, False),
    "39x48": (39, 48, 425, 495, 0, False),
    "52x29": (52, 29, 578, 271, 0, False),
    "54x29": (54, 29, 598, 271, 0, False),
    "60x86": (60, 87, 672, 954, 0, False),
    "62x29": (62, 29, 696, 271, 0, False),
    "62x100": (62, 100, 696, 1109, 0, False),
    "102x51": (102, 51, 1164, 526, 0, False),
    "102x152": (102, 153, 1164, 1660, 0, False),
    "103x164": (104, 164, 1200, 1822, 0, False),
    "d12": (12, 12, 94, 94, 0, False),
    "d24": (24, 24, 236, 236, 0, False),
    "d58": (58, 58, 618, 618, 0, False),
}
