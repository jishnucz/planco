import pytest

from app.geometry.derive import derive_model
from app.geometry.openings_auto import place_auto_openings
from app.geometry.operations import (
    AddOpening, AddRoom, DeleteRoom, MoveEdge, MoveRoom, PlaceAdjacent, SetRoomSize, SwapRooms, UpdateOpening,
    UpdateRoom, apply_operation,
)


def room(m, rid):
    return next(r for r in derive_model(m)["floors"][0]["rooms"] if r["id"] == rid)


def test_set_room_size_exact_clear_dimensions(three_rooms):
    res = apply_operation(three_rooms, SetRoomSize(room_id="R-liv", clear_x=4200), strict=False)
    assert res.ok, res.message
    assert room(res.model, "R-liv")["clear_width"] == pytest.approx(4200)
    # the original model is untouched
    assert room(three_rooms, "R-liv")["clear_width"] == pytest.approx(4000 - 172.5)


def test_shared_wall_moves_neighbour_without_gap(three_rooms):
    res = apply_operation(three_rooms, MoveEdge(room_id="R-liv", side="E", delta=500), strict=False)
    assert res.ok
    assert set(res.changed) == {"R-liv", "R-bed"}
    issues = [c for c in res.new_errors]
    assert issues == []
    bed = room(res.model, "R-bed")
    assert bed["clear_width"] == pytest.approx(3500 - 115 - 500)


def test_locked_room_blocks_edge_move(three_rooms):
    three_rooms.building.floors[0].rooms[1].locked = True
    res = apply_operation(three_rooms, MoveEdge(room_id="R-liv", side="E", delta=500))
    assert not res.ok and "locked" in res.message


def test_preserve_list_picks_other_wall(three_rooms):
    # grow the bedroom without changing the living room: only the kitchen side may move
    res = apply_operation(three_rooms, SetRoomSize(room_id="R-bed", clear_x=3500, preserve=["R-liv"]), strict=False)
    assert res.ok, res.message
    assert room(res.model, "R-liv")["clear_width"] == pytest.approx(room(three_rooms, "R-liv")["clear_width"])
    assert room(res.model, "R-bed")["clear_width"] == pytest.approx(3500)
    assert "Store" in res.message


def test_resize_refuses_to_squeeze_neighbour(three_rooms):
    # the store is 1300 wide; taking 615 from it would leave it below its usable minimum
    res = apply_operation(three_rooms, SetRoomSize(room_id="R-bed", clear_x=4000, preserve=["R-liv"]))
    assert not res.ok
    assert "too narrow" in res.message or "collapses" in res.message


def test_strict_mode_rejects_new_errors(two_rooms):
    res = apply_operation(two_rooms, MoveRoom(room_id="R-bed", dx=-1000), strict=True)
    assert not res.ok and "Not applied" in res.message
    loose = apply_operation(two_rooms, MoveRoom(room_id="R-bed", dx=-1000), strict=False)
    assert loose.ok and any(e["code"] == "room_overlap" for e in loose.new_errors)


def test_swap_and_place_adjacent(three_rooms):
    res = apply_operation(three_rooms, SwapRooms(room_a="R-liv", room_b="R-kit"))
    assert res.ok
    f = res.model.building.floors[0]
    assert next(r for r in f.rooms if r.id == "R-kit").polygon[0].x == 2000
    res2 = apply_operation(three_rooms, PlaceAdjacent(room_id="R-kit", target_id="R-liv"))
    assert res2.ok and "exchanging places with Bedroom" in res2.message


def test_openings_keep_ids_after_edits(three_rooms):
    f = three_rooms.building.floors[0]
    place_auto_openings(three_rooms, f)
    ids_before = {o.id for o in f.openings}
    assert ids_before
    res = apply_operation(three_rooms, MoveEdge(room_id="R-liv", side="E", delta=200))
    ids_after = {o.id for o in res.model.building.floors[0].openings}
    assert ids_before & ids_after  # valid openings survive with stable ids


def test_add_update_delete_opening(two_rooms):
    res = apply_operation(two_rooms, AddOpening(room_id="R-liv", kind="window", width=1500, side="N"))
    assert res.ok and res.created_id
    o = next(o for o in res.model.building.floors[0].openings if o.id == res.created_id)
    assert o.offset == pytest.approx((4000 - 1500) / 2)
    res2 = apply_operation(res.model, UpdateOpening(opening_id=res.created_id, width=5000))
    assert res2.ok and any(e["code"] == "opening_outside_edge" for e in res2.new_errors)
    res3 = apply_operation(res.model, UpdateOpening(opening_id=res.created_id, width=5000), strict=True)
    assert not res3.ok


def test_add_and_delete_room(two_rooms):
    res = apply_operation(two_rooms, AddRoom(name="Store", type="store", x=9500, y=4000, width=1500, depth=2000))
    assert res.ok and len(res.model.building.floors[0].rooms) == 3
    res2 = apply_operation(res.model, DeleteRoom(room_id=res.created_id))
    assert res2.ok and len(res2.model.building.floors[0].rooms) == 2


def test_unknown_room_is_reported(two_rooms):
    res = apply_operation(two_rooms, UpdateRoom(room_id="nope", name="x"))
    assert not res.ok and "not found" in res.message
