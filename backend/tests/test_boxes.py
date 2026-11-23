"""Room positions from where rooms are drawn plus the sizes written in them: right even when the sketch is not to scale."""
import math

from app.ai.boxes import WALL, positions_from_boxes
from app.ai.vision import DrawingReading, RoomReading, review_reading

# the sketch_S01 layout (feet, grid of wall centrelines), written sizes = clear sizes
FT = 0.3048
ROOMS = [("SIT OUT", 0, 0, 10, 6), ("LIVING", 10, 0, 14, 12), ("BED 1", 0, 6, 10, 12), ("KITCHEN", 0, 18, 10, 10),
         ("DINING", 10, 12, 14, 10), ("BED 2", 10, 22, 10, 10), ("TOILET", 20, 22, 4, 6), ("WORK AREA", 20, 28, 4, 4)]


def _warp(v, total):  # a hand sketch: the left / bottom of the page drawn larger than the rest
    t = v / total
    return 100 + 800 * (t ** 0.8)


def _reading(scale_ok=False):
    W, D = 24, 32
    rooms = []
    for name, x, y, w, d in ROOMS:
        xs = (lambda v: 100 + 800 * v / W) if scale_ok else (lambda v: _warp(v, W))
        ys = (lambda v: 100 + 800 * v / D) if scale_ok else (lambda v: _warp(v, D))
        box = [1000 - ys(y + d), xs(x), 1000 - ys(y), xs(x + w)]  # image y down
        rooms.append(RoomReading(name=name, type="other", width_m=w * FT - WALL, length_m=d * FT - WALL, box=box, x_m=99, y_m=99))
    return rooms


def test_positions_follow_the_written_sizes_not_the_sketch_scale():
    rooms = _reading()
    assert positions_from_boxes(rooms) == 8
    for (name, x, y, w, d), r in zip(ROOMS, rooms):
        assert math.isclose(r.x_m, x * FT + WALL / 2, abs_tol=0.03), (name, r.x_m, x * FT)
        assert math.isclose(r.y_m, y * FT + WALL / 2, abs_tol=0.03), (name, r.y_m, y * FT)


def test_a_room_without_written_size_takes_its_size_from_the_grid():
    rooms = _reading(scale_ok=True)
    rooms[6].width_m = rooms[6].length_m = None  # TOILET: no size written
    positions_from_boxes(rooms)
    assert math.isclose(rooms[6].width_m, 4 * FT - WALL, abs_tol=0.05) and math.isclose(rooms[6].length_m, 6 * FT - WALL, abs_tol=0.05)


def test_review_uses_boxes_and_says_so():
    out = review_reading(DrawingReading(kind="floor_plan", confidence="high", rooms=_reading()))
    assert any("worked out from where the rooms are drawn" in n for n in out.notes)
    assert out.rooms[6].y_m != 99


def test_only_the_overall_size_written_scales_the_rooms():
    # user sketch 11: "15 m" x "7 m" around the house, no room sizes; the balcony sticks out above the 7 m
    boxes = {"Bedroom": [150, 40, 400, 270], "Bedroom 2": [400, 40, 650, 270], "living room": [150, 270, 400, 620],
             "dining": [150, 620, 400, 820], "washroom": [400, 270, 650, 500], "kitchen": [400, 700, 650, 820], "Belcony": [50, 270, 150, 620]}
    rooms = [RoomReading(name=n, type="other", box=b) for n, b in boxes.items()]
    assert positions_from_boxes(rooms, 15.0, 7.0) == 7
    inside = [r for r in rooms if r.name != "Belcony"]
    span = lambda lo, hi: max(hi(r) for r in inside) - min(lo(r) for r in inside)  # noqa: E731
    assert math.isclose(span(lambda r: r.x_m, lambda r: r.x_m + r.width_m), 15.0 - WALL, abs_tol=0.1)
    assert math.isclose(span(lambda r: r.y_m, lambda r: r.y_m + r.length_m), 7.0 - WALL, abs_tol=0.1)
    bal = rooms[-1]
    assert bal.y_m > max(r.y_m + r.length_m for r in inside) - 0.05  # still outside, above the living room


def test_rooms_read_turned_are_turned_back_to_fit_their_neighbours():
    # user sketch 12: "6' x 12'9"" sit out and "10' x 12'" bedroom are 12' wide on the drawing (the 12' column of the
    # main bedroom); the model gave them turned. Feet: (name, x, y, w, d) as drawn, then the sizes as read.
    drawn = [("SIT OUT", 0, 0, 12, 6), ("BEDROOM", 0, 6, 12, 10), ("MAIN BEDROOM", 0, 16, 12, 12),
             ("LIVING", 12, 0, 10, 12), ("TOILET", 12, 12, 10, 4), ("DINING", 12, 16, 10, 12)]
    read = {"SIT OUT": (6, 12), "BEDROOM": (10, 12)}
    W, D = 22, 28
    rooms = [RoomReading(name=n, type="other", box=[1000 - (100 + 800 * (y + d) / D), 100 + 800 * x / W, 1000 - (100 + 800 * y / D), 100 + 800 * (x + w) / W],
                         width_m=read.get(n, (w, d))[0] * FT - WALL, length_m=read.get(n, (w, d))[1] * FT - WALL) for n, x, y, w, d in drawn]
    positions_from_boxes(rooms)
    got = {r.name: (r.width_m, r.length_m) for r in rooms}
    for name, _, _, w, d in drawn:
        assert math.isclose(got[name][0], w * FT - WALL, abs_tol=0.02) and math.isclose(got[name][1], d * FT - WALL, abs_tol=0.02), (name, got[name])


def test_without_boxes_nothing_changes():
    r = [RoomReading(name="A", type="other", width_m=3, length_m=3, x_m=1, y_m=2)]
    assert positions_from_boxes(r) == 0 and r[0].x_m == 1


def test_the_layout_that_tiles_better_is_kept():
    from app.ai.boxes import layout_defects
    good = _reading(scale_ok=True)
    positions_from_boxes(good)
    bad = [r.model_copy() for r in good]
    bad[5].x_m -= 0.9  # BED 2 pushed into its neighbour
    assert layout_defects(good) < layout_defects(bad)
    # a reading whose AI positions tile well keeps them when the drawn boxes are rough
    rooms = _reading(scale_ok=True)
    positions_from_boxes(rooms)
    for r in rooms:
        r.box = [r.box[0], r.box[1], r.box[2], r.box[3] + 60]  # every box 6 % too wide to the right
    out = review_reading(DrawingReading(kind="floor_plan", confidence="high", rooms=rooms))
    assert layout_defects(out.rooms) <= layout_defects(rooms) + 1e-6


def test_bare_three_digit_sizes_are_centimetres():
    # a father's sketch wrote "294" for 2.94 m; the model turned it into 2'9"
    r = DrawingReading(kind="floor_plan", confidence="medium", rooms=[
        RoomReading(name="Bed", type="bedroom", width_m=0.8382, length_m=0.8382, as_written="294 x 294"),
        RoomReading(name="Kitchen", type="kitchen", width_m=0.8382, length_m=4.4196, as_written="294 x 438")])
    out = review_reading(r)
    assert [(x.width_m, x.length_m) for x in out.rooms] == [(2.94, 2.94), (2.94, 4.38)]
    assert out.confidence == "medium"


def test_rooms_read_impossibly_small_mark_the_reading_unreliable():
    r = DrawingReading(kind="floor_plan", confidence="medium", rooms=[
        RoomReading(name=n, type=t, width_m=0.84, length_m=0.84, as_written="2'9\" x 2'9\"")
        for n, t in (("Kitchen", "kitchen"), ("Dining", "dining"), ("Bed", "bedroom"))])
    out = review_reading(r)
    assert out.confidence == "low"
    assert any("narrower than 1.5 m" in n for n in out.notes)


def test_repeated_written_sizes_are_not_a_sign_of_a_bad_reading():
    # U08, a real 3-bedroom house on a grid: 4 of its 9 rooms are 294 x 294
    sizes = ["294 x 438", "294 x 294", "294 x 294", "294 x 438", "294 x 174", "294 x 294", "294 x 120", "294 x 294", "294 x 174"]
    r = DrawingReading(kind="floor_plan", confidence="medium", rooms=[
        RoomReading(name=f"Room {i}", type="bedroom", width_m=int(w) / 100, length_m=int(l_) / 100, as_written=t)
        for i, t in enumerate(sizes) for w, l_ in [t.split(" x ")]])
    assert review_reading(r).confidence == "medium"


def test_bare_feet_on_a_sketch_in_feet_are_converted_exactly():
    # user sketch 17: "13 x 11" bedroom on a sketch drawn in feet; the model made it 11 x 11
    r = DrawingReading(kind="floor_plan", units_seen="feet", confidence="medium", rooms=[
        RoomReading(name="Bed", type="bedroom", width_m=3.3528, length_m=3.3528, as_written="13 x 11"),
        RoomReading(name="Toilet", type="bath", width_m=1.524, length_m=2.4384, as_written="8 x 5'")])
    out = review_reading(r)
    assert [(round(x.width_m, 3), round(x.length_m, 3)) for x in out.rooms] == [(3.962, 3.353), (1.524, 2.438)]
    unknown = review_reading(r.model_copy(update={"units_seen": "unknown"}))
    assert unknown.rooms[0].width_m == 3.3528  # units not known: a bare "13" is left as the model read it


def test_a_sheet_without_a_ground_floor_plan_starts_at_its_lowest_plan():
    # user sheet 20: "1'st Floor plan" (with the entrance) and "2nd Floor plan"
    r = DrawingReading(kind="floor_plan", rooms=[RoomReading(name="Room 1", type="bedroom", floor=1),
                                                 RoomReading(name="Room 2", type="bedroom", floor=2)])
    out = review_reading(r)
    assert [x.floor for x in out.rooms] == [0, 1] and any("lowest plan" in n for n in out.notes)
    assert review_reading(DrawingReading(rooms=[RoomReading(name="A", type="other")])).notes == []


def test_half_the_rooms_with_one_size_and_scattered_marks_the_reading_unreliable():
    # user plan 18: 5 of 10 rooms came back as the same 9'2" x 9'5" (one turned), and the plan they make is full of gaps
    sizes = [(2.79, 2.87)] * 4 + [(2.87, 2.79), (3.51, 6.15), (3.6, 6.0), (2.29, 4.88), (2.2, 4.9), (1.52, 2.29)]
    r = DrawingReading(kind="floor_plan", confidence="medium", rooms=[
        RoomReading(name=f"R{i}", type="other", width_m=w, length_m=l_, x_m=i * 4.0, y_m=(i % 3) * 7.0) for i, (w, l_) in enumerate(sizes)])
    assert review_reading(r).confidence == "low"


def test_half_the_rooms_with_one_size_that_fit_together_is_a_real_grid():
    # user plan 22: two 4.00 m bays; washing area, kitchen and rest room are all 4.00 x 2.50 and the rooms tile
    rows = [("Washing", 0, 6.88, 4, 2.5), ("Rest", 4, 6.88, 4, 2.5), ("Kitchen", 0, 4.38, 4, 2.5), ("Guest", 0, 0, 4, 4.38),
            ("Bed", 4, 0, 4, 6.88), ("Porch", 4, -1.5, 4, 1.5)]
    r = DrawingReading(kind="floor_plan", confidence="medium", rooms=[
        RoomReading(name=n, type="other", width_m=w, length_m=d, x_m=x, y_m=y) for n, x, y, w, d in rows])
    assert review_reading(r).confidence == "medium"
