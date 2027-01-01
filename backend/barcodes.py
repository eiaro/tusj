"""Linear barcodes for the label editor: Code 128, EAN-13 and EAN-8.

A barcode is drawn for the box it gets: every module (the narrowest bar) is a whole number of
printer dots, as wide as fits, with the quiet zones the standards ask for inside the box. What
can't become a barcode that scans is an error, never a picture that looks like one.
"""
import math

from PIL import Image, ImageDraw

import layout
from i18n import AppError
from media import DOTS_PER_MM

MIN_MODULE_PX = 2        # 0.17 mm at 300 dpi; narrower bars don't print reliably
MIN_BAR_PX = 35          # 3 mm
MIN_TEXT_PX = 16

# Quiet zones in modules, left and right. The example is shown in the editor.
FORMATS = {
    "code128": {"quiet": (10, 10), "example": "ABC-12345"},
    "ean13": {"quiet": (11, 7), "example": "5901234123457", "digits": 13, "name": "EAN-13"},
    "ean8": {"quiet": (7, 7), "example": "96385074", "digits": 8, "name": "EAN-8"},
}

# Widths of bar, space, bar, space, bar, space for symbol 0-105, and the stop symbol.
_CODE128 = (
    "212222 222122 222221 121223 121322 131222 122213 122312 132212 221213 221312 231212 112232 122132 "
    "122231 113222 123122 123221 223211 221132 221231 213212 223112 312131 311222 321122 321221 312212 "
    "322112 322211 212123 212321 232121 111323 131123 131321 112313 132113 132311 211313 231113 231311 "
    "112133 112331 132131 113123 113321 133121 313121 211331 231131 213113 213311 213131 311123 311321 "
    "331121 312113 312311 332111 314111 221411 431111 111224 111422 121124 121421 141122 141221 112214 "
    "112412 122114 122411 142112 142211 241211 221114 413111 241112 134111 111242 121142 121241 114212 "
    "124112 124211 411212 421112 421211 212141 214121 412121 111143 111341 131141 114113 114311 411113 "
    "411311 113141 114131 311141 411131 211412 211214 211232 2331112"
).split()
_CODE_C, _CODE_B, _START_B, _START_C, _STOP = 99, 100, 104, 105, 106

_EAN_LEFT = "0001101 0011001 0010011 0111101 0100011 0110001 0101111 0111011 0110111 0001011".split()
# Which of the first six digits are drawn with the other parity; this is how the first digit is stored.
_EAN_FIRST = "LLLLLL LLGLGG LLGGLG LLGGGL LGLLGG LGGLLG LGGGLL LGLGLG LGLGGL LGGLGL".split()


def _mirror(modules: str) -> str:
    return modules.translate(str.maketrans("01", "10"))


def _code128(text: str) -> str:
    for ch in text:
        if not " " <= ch <= "~":
            raise AppError(400, "barcode_characters", f"Code 128 can't hold '{ch}', only A-Z, a-z, 0-9 and "
                           "common symbols", character=ch)

    # Shortest way to write the text from each position, with code set B (any character) or
    # C (two digits per symbol): (number of symbols, symbols).
    best = {"B": (0, []), "C": (0, [])}
    after = [best]  # after[0] is for the position just right of the current one
    for i in range(len(text) - 1, -1, -1):
        n, rest = after[0]["B"]
        b = (n + 1, [ord(text[i]) - 32, *rest])
        c = (math.inf, [])
        if text[i:i + 2].isdigit() and i + 2 <= len(text):
            n, rest = after[1]["C"]
            c = (n + 1, [int(text[i:i + 2]), *rest])
        here = {"B": min(b, (c[0] + 1, [_CODE_C, *c[1]]), key=lambda o: o[0]),
                "C": min(c, (b[0] + 1, [_CODE_B, *b[1]]), key=lambda o: o[0])}
        after = [here, *after[:1]]
    start, symbols = min(((_START_B, after[0]["B"]), (_START_C, after[0]["C"])), key=lambda o: o[1][0])
    symbols = symbols[1]
    check = (start + sum(i * s for i, s in enumerate(symbols, 1))) % 103
    widths = "".join(_CODE128[s] for s in (start, *symbols, check, _STOP))
    return "".join(("1" if i % 2 == 0 else "0") * int(w) for i, w in enumerate(widths))


def _ean(text: str, spec: dict) -> str:
    digits, name = spec["digits"], spec["name"]
    if not (text.isascii() and text.isdigit() and len(text) == digits):
        raise AppError(400, "barcode_digits", f"{name} needs exactly {digits} digits, not '{text}'",
                       format=name, digits=digits, value=text)
    weighted = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(text[:-1])))
    expected = str(-weighted % 10)
    if text[-1] != expected:
        raise AppError(400, "barcode_check_digit", f"'{text}' is not a valid {name}: the last digit should be "
                       f"{expected}", format=name, value=text, expected=expected)

    parity, body = (_EAN_FIRST[int(text[0])], text[1:]) if digits == 13 else ("LLLL", text)
    half = len(body) // 2
    right = [_mirror(_EAN_LEFT[int(d)]) for d in body]
    left = [_EAN_LEFT[int(d)] if p == "L" else r[::-1] for d, p, r in zip(body, parity, right)]
    return "101" + "".join(left[:half]) + "01010" + "".join(right[half:]) + "101"


def encode(kind: str, text: str) -> str:
    """The modules of a barcode, 1 for black and 0 for white, without quiet zones. Raises
    AppError if the text can't be written in this format or its check digit is wrong."""
    return _code128(text) if kind == "code128" else _ean(text, FORMATS[kind])


def _fit(draw, text: str, size: int, width: float):
    while size > MIN_TEXT_PX and draw.textlength(text, font=layout.font(layout.FONT_REGULAR, size)) > width:
        size -= 1
    return layout.font(layout.FONT_REGULAR, size)


def image(kind: str, text: str, width: int, height: int, show_text: bool = True) -> Image.Image:
    """Draw a barcode in a box of this size in pixels."""
    modules = encode(kind, text)
    quiet_left, quiet_right = FORMATS[kind]["quiet"]
    total = quiet_left + len(modules) + quiet_right
    x = width // total  # dots per module
    if x < MIN_MODULE_PX:
        raise AppError(400, "barcode_too_narrow", "The barcode doesn't fit; make it wider or its content shorter",
                       min_mm=math.ceil(total * MIN_MODULE_PX / DOTS_PER_MM * 10) / 10)

    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)
    left = (width - total * x) // 2 + quiet_left * x

    # What is written below the bars: (text, first module, number of modules).
    parts = []
    if show_text and kind == "code128":
        parts = [(text, -quiet_left, total)]
    elif show_text:
        half = (len(modules) - 11) // 2
        body = text[-(half // 7) * 2:]
        parts = [(body[:half // 7], 3, half), (body[half // 7:], 8 + half, half)]
        if kind == "ean13":
            parts.insert(0, (text[0], -9, 7))

    def text_size(height: int):
        """Font, lowest ink and total height of the text in a box of this height."""
        if not parts:
            return None, 0, 0
        wanted = max(MIN_TEXT_PX, min(12 * x, 48, height // 4))
        fnt = min((_fit(draw, part, wanted, count * x) for part, _, count in parts), key=lambda f: f.size)
        top, bottom = draw.textbbox((0, 0), "0" if kind != "code128" else "0gjpqy,|", font=fnt)[1::2]
        return fnt, bottom, math.ceil(bottom - top) + max(2, x)

    fnt, bottom, text_h = text_size(height)
    bars = height - text_h
    if bars < MIN_BAR_PX:
        enough = next(h for h in range(height, 1000) if h - text_size(h)[2] >= MIN_BAR_PX)
        raise AppError(400, "barcode_too_low", "The barcode is too low to scan; make it taller",
                       min_mm=math.ceil(enough / DOTS_PER_MM * 10) / 10)

    # The guard bars of an EAN reach down between the digits.
    guards = set()
    if parts and kind != "code128":
        middle = 3 + half
        guards = {*range(3), *range(middle, middle + 5), *range(len(modules) - 3, len(modules))}
    for i, module in enumerate(modules):
        if module == "1":
            bottom_y = bars + (text_h // 2 if i in guards else 0)
            draw.rectangle((left + i * x, 0, left + (i + 1) * x - 1, bottom_y - 1), fill="black")
    for part, first, count in parts:
        center = left + (first + count / 2) * x
        draw.text((center - draw.textlength(part, font=fnt) / 2, height - bottom), part, font=fnt, fill="black")
    return img
