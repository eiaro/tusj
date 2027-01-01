"""Barcode elements. The barcodes are read back from the pixels that are printed."""
import io

import pytest
import yaml
from PIL import Image

import barcodes
import design
from i18n import AppError
from media import DOTS_PER_MM, Media

VALID = {"code128": ["ABC-12345", "12345678", "1234567", "a", "00", "Lot 7/2026 ~|{}", "AB123456CD", "x12345678901"],
         "ean13": ["5901234123457", "4006381333931", "0012345678905", "9780201379624"],
         "ean8": ["96385074", "00000000", "73513537"]}
CASES = [(kind, text) for kind, texts in VALID.items() for text in texts]


def barcode(**changes):
    return {"type": "barcode", "id": "b", "x": 2, "y": 2, "w": 50, "h": 14, "format": "code128",
            "data": "ABC-12345", "show_text": True, **changes}


def label(*elements, **changes):
    return {"name": "Code", "media": "62", "length_mm": 25, "orientation": "portrait",
            "fields": [{"id": "number", "type": "text", "label": "Number", "required": False}],
            "elements": list(elements), **changes}


def runs(image, y):
    """(black?, width) along a row, from edge to edge."""
    row = [image.getpixel((x, y)) == (0, 0, 0) for x in range(image.width)]
    out = []
    for black in row:
        if out and out[-1][0] == black:
            out[-1][1] += 1
        else:
            out.append([black, 1])
    return out


def read(image, kind, y=2):
    """Decode a row of pixels; also checks the quiet zones and that all bars are whole modules."""
    found = runs(image, y)
    assert not found[0][0] and not found[-1][0]
    bars = found[1:-1]
    module = min(w for _, w in bars)
    assert module >= 2 and all(w % module == 0 for _, w in bars)
    left, right = {"code128": (10, 10), "ean13": (11, 7), "ean8": (7, 7)}[kind]
    assert found[0][1] >= left * module and found[-1][1] >= right * module
    widths = [w // module for _, w in bars]
    return read_code128(widths) if kind == "code128" else read_ean(widths)


def read_code128(widths):
    assert widths[-7:] == [2, 3, 3, 1, 1, 1, 2]
    symbols = ["".join(map(str, widths[i:i + 6])) for i in range(0, len(widths) - 7, 6)]
    values = [barcodes._CODE128.index(s) for s in symbols]
    assert (values[0] + sum(i * v for i, v in enumerate(values[1:-1], 1))) % 103 == values[-1]
    code_set, text = {104: "B", 105: "C"}[values[0]], ""
    for v in values[1:-1]:
        if code_set == "B" and v == 99:
            code_set = "C"
        elif code_set == "C" and v == 100:
            code_set = "B"
        else:
            text += chr(v + 32) if code_set == "B" else f"{v:02}"
    return text


def read_ean(widths):
    # Widths of the digits 0-9 as in the EAN standard; the other parity is the same backwards.
    table = ["3211", "2221", "2122", "1411", "1132", "1231", "1114", "1312", "1213", "3112"]
    half = (len(widths) - 11) // 2
    assert widths[:3] == widths[-3:] == [1, 1, 1] and widths[3 + half:8 + half] == [1] * 5
    body = widths[3:3 + half] + widths[8 + half:-3]
    digits, parity = "", ""
    for i in range(0, len(body), 4):
        w = "".join(map(str, body[i:i + 4]))
        parity += "L" if w in table else "G"
        digits += str(table.index(w if w in table else w[::-1]))
    if half == 16:
        return digits
    return str(["LLLLLL", "LLGLGG", "LLGGLG", "LLGGGL", "LGLLGG", "LGGLLG", "LGGGLL", "LGLGLG", "LGLGGL", "LGGLGL"]
               .index(parity[:6])) + digits


# --- The barcodes ---

@pytest.mark.parametrize("show_text", [True, False])
@pytest.mark.parametrize("kind, text", CASES)
def test_reads_back(kind, text, show_text):
    for width in (700, 611, 480):
        assert read(barcodes.image(kind, text, width, 120, show_text), kind) == text


def test_published_examples():
    # Code 128 "Wikipedia" has check symbol 88; EAN-13 4003994155486 written out in full.
    modules = barcodes.encode("code128", "Wikipedia")
    assert modules.startswith("11010010000" "11101000110" "10000110100")
    check = "".join(("1" if i % 2 == 0 else "0") * int(w) for i, w in enumerate(barcodes._CODE128[88]))
    assert modules.endswith(check + "1100011101011")
    assert barcodes.encode("ean13", "4003994155486") == (
        "101" "0001101" "0100111" "0111101" "0001011" "0010111" "0011101" "01010"
        "1100110" "1001110" "1001110" "1011100" "1001000" "1010000" "101")


def test_code128_table():
    table = barcodes._CODE128
    assert len(table) == len(set(table)) == 107
    for widths in table[:106]:
        assert sum(map(int, widths)) == 11 and sum(map(int, widths[::2])) % 2 == 0


def test_digits_are_packed_in_pairs():
    assert len(barcodes.encode("code128", "1234567890")) == 11 * 7 + 13
    assert len(barcodes.encode("code128", "ABCDEFGHIJ")) == 11 * 12 + 13


@pytest.mark.parametrize("kind, text, code, params", [
    ("ean13", "590123412345", "barcode_digits", {"digits": 13}),
    ("ean13", "59012341234578", "barcode_digits", {}),
    ("ean13", "590123412345x", "barcode_digits", {}),
    ("ean13", "５901234123457", "barcode_digits", {}),
    ("ean13", "5901234123458", "barcode_check_digit", {"expected": "7"}),
    ("ean8", "5901234123457", "barcode_digits", {"digits": 8}),
    ("ean8", "96385070", "barcode_check_digit", {"expected": "4"}),
    ("code128", "Kjøtt", "barcode_characters", {"character": "ø"}),
    ("code128", "a\nb", "barcode_characters", {}),
])
def test_invalid_content(kind, text, code, params):
    with pytest.raises(AppError) as e:
        barcodes.encode(kind, text)
    assert e.value.code == code and params.items() <= e.value.params.items()


@pytest.mark.parametrize("show_text", [True, False])
@pytest.mark.parametrize("kind", barcodes.FORMATS)
def test_too_little_room_says_how_much_is_needed(kind, show_text):
    text = barcodes.FORMATS[kind]["example"]
    for code, width, height in (("barcode_too_narrow", 60, 200), ("barcode_too_low", 600, 20)):
        with pytest.raises(AppError) as e:
            barcodes.image(kind, text, width, height, show_text)
        assert e.value.code == code
        enough = round(e.value.params["min_mm"] * DOTS_PER_MM)
        size = (enough, height) if code == "barcode_too_narrow" else (width, enough)
        assert read(barcodes.image(kind, text, *size, show_text), kind) == text


# --- As an element ---

@pytest.fixture
def printer(config_file):
    config_file.write_text(yaml.safe_dump({"printers": [
        {"id": "png", "name": "PNG", "driver": "file", "media": "62"}]}))


def picture(response):
    assert response.status_code == 200, response.text
    return Image.open(io.BytesIO(response.content)).convert("RGB")


@pytest.mark.parametrize("kind", barcodes.FORMATS)
def test_publish_preview_and_print_a_field(printer, client, prints_dir, kind):
    text = VALID[kind][0]
    d = label(barcode(format=kind, data="{number}"))
    assert client.put("/designs/code", json=d).json()["elements"][0]["format"] == kind
    editor = picture(client.post("/designs/preview", json={"design": d, "values": {"number": text}}))
    shown = picture(client.post("/preview/designs.code", json={"number": text}))
    assert client.post("/print/designs.code", json={"number": text}).json()["status"] == "saved"
    printed = Image.open(next((prints_dir / "png").glob("*.png"))).convert("RGB")
    assert editor.tobytes() == shown.tobytes() == printed.tobytes()
    assert read(printed, kind, y=round(3 * DOTS_PER_MM)) == text


def test_empty_field_leaves_it_out(printer, client):
    client.put("/designs/code", json=label(barcode(data="{number}")))
    assert picture(client.post("/preview/designs.code", json={})).getextrema() == ((255, 255),) * 3


def test_wrong_number_is_not_printed(printer, client):
    client.put("/designs/code", json=label(barcode(format="ean13", data="{number}")))
    r = client.post("/print/designs.code", json={"number": "5901234123458"})
    assert (r.status_code, r.json()["detail"]["code"]) == (400, "barcode_check_digit")
    assert client.get("/jobs").json() == []


def test_fixed_content_is_checked_when_publishing(client):
    r = client.put("/designs/code", json=label(barcode(format="ean8", data="123")))
    assert (r.status_code, r.json()["detail"]["code"]) == (400, "barcode_digits")
    r = client.put("/designs/code", json=label(barcode(format="qr-ish")))
    assert r.json()["detail"]["code"] == "invalid_design"


@pytest.mark.parametrize("sample", ["typical", "long"])
def test_editor_shows_an_example_until_something_is_typed(client, sample):
    d = label(barcode(format="ean13", data="{number}"))
    image = picture(client.post("/designs/preview", json={"design": d, "sample": sample}))
    assert read(image, "ean13", y=round(3 * DOTS_PER_MM)) == "5901234123457"
    r = client.post("/designs/preview", json={"design": d, "values": {"number": "123"}, "sample": sample})
    assert r.json()["detail"]["code"] == "barcode_digits"


def test_any_endless_tape():
    d = design.validate(label(barcode(format="ean13", data="5901234123457", x=4, h=20), media="endless"))
    for tape in ("50", "62", "102"):
        image = design.render(d, {}, Media.from_label(tape))
        assert read(image, "ean13", y=round(image.height * 0.3)) == "5901234123457"
    with pytest.raises(AppError) as e:
        design.render(d, {}, Media.from_label("12"))
    assert e.value.code == "barcode_too_narrow"


def test_landscape_keeps_whole_dots():
    d = design.validate(label(barcode(), media="29", length_mm=60, orientation="landscape"))
    image = design.render(d, {}, Media.from_label("29")).transpose(Image.Transpose.ROTATE_90)
    assert read(image, "code128", y=round(3 * DOTS_PER_MM)) == "ABC-12345"


def test_meta_lists_the_formats(client):
    meta = client.get("/designs/meta").json()
    assert "barcode" in meta["element_types"]
    assert [b["id"] for b in meta["barcodes"]] == ["code128", "ean13", "ean8"]
    for b in meta["barcodes"]:
        barcodes.encode(b["id"], b["example"])
