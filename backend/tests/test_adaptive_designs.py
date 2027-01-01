"""Designs whose length follows the content, and designs for any endless tape."""
import io

import pytest
from PIL import Image

import design
import layout
from media import DOTS_PER_MM, MEDIA_GEOMETRY, Media

ENDLESS = [m for m, geometry in MEDIA_GEOMETRY.items() if geometry[1] is None]
TAPE_62 = Media.from_label("62")


def text(y, content, **extra):
    return {"type": "text", "x": 2, "y": y, "w": 54, "h": 6, "text": content, "size": 12, "fit": "grow", **extra}


def auto(*elements, **overrides) -> dict:
    return design.validate({
        "name": "Food", "media": "62", "length_mm": 29, "auto_length": True,
        "fields": [{"id": k, "type": "text", "label": k} for k in ("title", "made", "allergens")],
        "elements": list(elements), **overrides,
    })


def px(mm):
    return round(mm * DOTS_PER_MM)


def rows(image, left=0, right=None) -> list[tuple[int, int]]:
    """Start and end of each run of rows with ink, between two columns."""
    image = image.convert("L").crop((left, 0, right or image.width, image.height))
    out, start = [], None
    for y in range(image.height + 1):
        ink = y < image.height and image.crop((0, y, image.width, y + 1)).getextrema()[0] < 128
        if ink and start is None:
            start = y
        elif not ink and start is not None:
            out.append((start, y))
            start = None
    return out


STACK = [text(2, "{title}"), text(10, "{made}"), text(18, "{allergens}")]
SHORT = {"title": "HHH", "made": "HHH", "allergens": "HHH"}


def test_nothing_moves_when_everything_fits():
    d = auto(*STACK, {"type": "rect", "x": 0.5, "y": 0.5, "w": 57, "h": 28})
    shown, drawn = (design.render(d, SHORT, TAPE_62, as_drawn=v) for v in (False, True))
    assert shown.size == (696, px(29))
    assert shown.tobytes() == drawn.tobytes()


def test_long_text_pushes_what_is_below_and_lengthens_the_label():
    d = auto(*STACK)
    before = design.render(d, SHORT, TAPE_62)
    after = design.render(d, {**SHORT, "made": "HHH " * 40}, TAPE_62)
    extra = after.height - before.height
    assert extra > 0
    assert rows(after)[0] == rows(before)[0]
    assert rows(after)[-1] == tuple(y + extra for y in rows(before)[-1])
    # In the editor everything stays where it was placed.
    assert design.render(d, {**SHORT, "made": "HHH " * 40}, TAPE_62, as_drawn=True).height == before.height


@pytest.mark.parametrize("empty, moved", [("made", 8), ("title", 8), ("allergens", 0)])
def test_left_out_element_closes_its_gap(empty, moved):
    d = auto(*STACK)
    before, after = design.render(d, SHORT, TAPE_62), design.render(d, {**SHORT, empty: ""}, TAPE_62)
    assert abs(before.height - after.height - px(8)) <= 1
    assert len(rows(after)) == 2
    assert abs(rows(before)[2 if moved else 1][0] - px(moved) - rows(after)[-1][0]) <= 1


def test_several_left_out_in_a_row():
    d = auto(*STACK)
    after = design.render(d, {"title": "", "made": "", "allergens": "HHH"}, TAPE_62)
    assert abs(rows(after)[0][0] - rows(design.render(d, SHORT, TAPE_62))[0][0]) <= 1
    assert design.render(d, {k: "" for k in SHORT}, TAPE_62).height == px(29)


def test_side_by_side_elements_wait_for_the_longest():
    left, right = text(2, "{title}", w=25), text(2, "{made}", w=25, x=30)
    d = auto(left, right, text(10, "{allergens}"))
    base = design.render(d, SHORT, TAPE_62)
    for grown in ("title", "made"):
        image = design.render(d, {**SHORT, grown: "HHH " * 20}, TAPE_62)
        assert rows(image)[-1][0] > rows(base)[-1][0]
    # One of the two missing: the row is still there, so nothing moves.
    assert rows(design.render(d, {**SHORT, "title": ""}, TAPE_62))[-1] == rows(base)[-1]


def test_boxes_and_dividers_stretch_with_their_content():
    frame = {"type": "rect", "x": 0.5, "y": 0.5, "w": 57.5, "h": 28, "stroke": 0.5}
    divider = {"type": "rect", "x": 57, "y": 1.5, "w": 0.5, "h": 26, "fill": True}
    d = auto(*STACK, frame, divider)
    image = design.render(d, {**SHORT, "made": "HHH " * 40}, TAPE_62)
    assert image.height > px(29)
    assert rows(image, px(0.5), px(0.8)) == [(px(0.5), image.height - (px(29) - px(28.5)))]
    (start, end), = rows(image, px(57.1), px(57.4))[1:-1] or rows(image, px(57.1), px(57.4))
    assert end - start > px(26)


def test_grow_shrinks_to_one_line_before_it_wraps():
    title = "Meatballs in gravy"
    d = auto(text(2, "{title}", size=30, min_size=10, h=12))
    assert len(rows(design.render(d, {"title": title.replace("g", "a").replace("p", "a")}, TAPE_62))) == 1
    wrapped = design.render(auto(text(2, "{title}", size=30, h=12)), {"title": title * 2}, TAPE_62)
    assert wrapped.height > px(29)


@pytest.mark.parametrize("media_id", ENDLESS)
def test_adaptive_design_is_complete_and_readable_on_every_tape(media_id):
    media = Media.from_label(media_id)
    d = auto(text(2, "{title}", size=22, min_size=12, h=10), text(13, "{made}", size=10), text(19, "{allergens}", size=9),
             media="endless")
    values = {"title": "Meatballs in gravy", "made": "01.01.2027", "allergens": "Milk, Gluten, Celery, Mustard, Sesame"}
    image = design.render(d, values, media)
    assert image.width == media.width_px
    last = rows(image)[-1]
    assert last[1] < image.height, "the last line is not cut off"
    # Without the last element the label is shorter: it really was drawn in full below the others.
    assert design.render(d, {**values, "allergens": ""}, media).height <= image.height - layout.MIN_FONT_PX


@pytest.mark.parametrize("fit", ["shrink", "none"])
def test_fixed_text_shows_a_whole_line_on_narrow_tape(fit):
    d = auto(text(2, "HHH", fit=fit, h=5), media="endless")
    (start, end), = rows(design.render(d, {}, Media.from_label("12")))
    full = design.render(auto(text(2, "HHH"), media="endless"), {}, Media.from_label("12"))
    assert [(start, end)] == rows(full)


def test_adaptive_design_scales_from_62_mm():
    d = auto(text(2, "{title}"), media="endless")
    assert design.render(d, SHORT, TAPE_62).tobytes() == \
        design.render({**d, "media": "62"}, SHORT, TAPE_62).tobytes()
    wide = Media.from_label("102")
    assert abs(design.render(d, SHORT, wide).height - px(29) * wide.width_px / 696) <= 2


FRAMES = ["simple", "double", "ornate"]


@pytest.mark.parametrize("style", FRAMES)
@pytest.mark.parametrize("media_id", ["12", "29", "62", "102"])
def test_frame_is_the_kitchen_label_frame_on_every_tape(style, media_id):
    media = Media.from_label(media_id)
    image = design.render(auto({"type": "frame", "style": style}, media="endless"), {}, media)
    expected = Image.new("RGB", image.size, "white")
    layout.draw_border(expected, style, layout.Scale(media.width_px))
    assert image.tobytes() == expected.tobytes()


@pytest.mark.parametrize("style", FRAMES)
def test_frame_follows_the_length_without_changing_it(style):
    frame, values = {"type": "frame", "style": style}, {**SHORT, "made": "HHH " * 40}
    for v in (SHORT, values, {**SHORT, "allergens": ""}):
        plain = design.render(auto(*STACK), v, TAPE_62)
        framed = design.render(auto(*STACK, frame), v, TAPE_62)
        assert framed.size == plain.size
        bottom = framed.height - 1 - layout.Scale(696).px(8)
        assert framed.convert("L").getpixel((150, bottom)) < 128, "the frame ends at the bottom of the label"


def test_frame_on_die_cut_and_landscape_labels():
    for change in ({"media": "62x29", "length_mm": None}, {"orientation": "landscape", "length_mm": 80}):
        d = design.validate({"name": "x", "media": "62", "length_mm": 29, "elements": [{"type": "frame", "style": "ornate"}],
                             **change})
        media = Media.from_label(d["media"])
        seen = design.render(d, {}, media, turn=False)
        expected = Image.new("RGB", seen.size, "white")
        layout.draw_border(expected, "ornate", layout.Scale(media.width_px))
        assert seen.tobytes() == expected.tobytes()


def test_frame_has_no_position_and_a_known_style(client):
    d = auto({"type": "frame", "id": "e1", "style": "double", "x": 3, "w": 9999})
    assert d["elements"] == [{"type": "frame", "id": "e1", "style": "double"}]
    assert auto({"type": "frame"})["elements"][0]["style"] == "simple"
    with pytest.raises(design.AppError) as e:
        auto({"type": "frame", "style": "wavy"})
    assert e.value.code == "invalid_design"
    meta = client.get("/designs/meta").json()
    assert [f["id"] for f in meta["frames"]] == FRAMES
    assert all(0 < f["padding_mm"] < 6 for f in meta["frames"])


def test_too_long_label_is_refused():
    with pytest.raises(design.AppError) as e:
        design.render(auto(text(2, "{title}", size=100)), {"title": "HHH " * 400}, TAPE_62)
    assert e.value.code == "label_too_long"


@pytest.mark.parametrize("change", [
    {"media": "62x29"},
    {"orientation": "landscape"},
    {"media": "endless", "orientation": "landscape"},
    {"auto_length": False, "elements": [text(2, "{title}")]},
    {"elements": [text(2, "{title}", min_size=1)]},
])
def test_combinations_that_make_no_sense_are_refused(change):
    with pytest.raises(design.AppError) as e:
        auto(**{"elements": [], **change}) if "elements" not in change else design.validate(
            {"name": "x", "media": "62", "length_mm": 29, "auto_length": True, **change})
    assert e.value.code == "invalid_design"


def test_publish_and_print_on_any_endless_printer(client, prints_dir):
    d = auto(*STACK, media="endless")
    assert client.put("/designs/food", json=d).json()["auto_length"] is True
    lt = next(lt for lt in client.get("/label-types").json() if lt["id"] == "designs.food")
    assert lt["media"]["id"] is None and lt["media"]["endless"] and not lt["media"]["die_cut"] and lt["media_ok"]
    for media_id, ok in [("12", True), ("62red", True), ("102", True), ("62x29", False)]:
        printer = client.post("/printers", json={"name": media_id, "driver": "file", "media": media_id}).json()["id"]
        r = client.post(f"/print/designs.food?printer={printer}", json=SHORT)
        assert r.status_code == (200 if ok else 400), r.text
        if ok:
            preview = client.post(f"/preview/designs.food?printer={printer}", json=SHORT)
            with Image.open(prints_dir.parent / r.json()["file"]) as saved:
                assert saved.tobytes() == Image.open(io.BytesIO(preview.content)).tobytes()
        else:
            assert r.json()["detail"]["code"] == "media_not_supported"


def test_editor_preview_with_other_sample_data(client):
    fields = [{"id": "title", "type": "text", "label": "Title", "required": True},
              {"id": "allergens", "type": "allergens", "label": "Allergens"}]
    d = auto(text(2, "{title}"), text(10, "{allergens}"), fields=fields)
    length = {}
    for sample in ("typical", "required", "long"):
        r = client.post("/designs/preview", json={"design": d, "sample": sample})
        length[sample] = float(r.headers["x-label-length-mm"])
    assert length["required"] < length["typical"] < length["long"]
    typed = client.post("/designs/preview", json={"design": d, "sample": "required", "values": {"allergens": ["milk"]}})
    assert float(typed.headers["x-label-length-mm"]) == length["typical"]


def test_editor_preview_on_a_chosen_tape(client):
    d = auto(*STACK, media="endless")
    assert next(m for m in client.get("/designs/meta").json()["media"] if m["id"] == "endless")["adaptive"] is True
    for media_id in (None, "29", "102"):
        r = client.post("/designs/preview", json={"design": d, "values": SHORT, "media": media_id})
        image = Image.open(io.BytesIO(r.content))
        assert image.width == Media.from_label(media_id or "62").width_px
        assert float(r.headers["x-label-length-mm"]) > image.height / DOTS_PER_MM
    r = client.post("/designs/preview", json={"design": d, "media": "62x29"})
    assert r.json()["detail"]["code"] == "media_not_supported"
