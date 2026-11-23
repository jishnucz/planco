"""Interior choices per room: floor finish and wall paint, set with update_room and reset with "auto"."""
import pytest
from pydantic import TypeAdapter, ValidationError

from app.geometry.derive import derive_model
from app.geometry.operations import Operation, apply_operations


def _ops(*ops):
    return TypeAdapter(list[Operation]).validate_python(list(ops))


def test_a_room_keeps_its_floor_finish_and_wall_colour_until_reset(two_rooms):
    m = two_rooms
    rid = m.building.floors[0].rooms[0].id
    m, res = apply_operations(m, _ops({"op": "update_room", "room_id": rid, "floor_finish": "wood", "wall_colour": "#C9D6C3"}))
    assert res[0].ok
    room = derive_model(m)["floors"][0]["rooms"][0]
    assert (room["floor_finish"], room["wall_colour"]) == ("wood", "#c9d6c3")
    m, _ = apply_operations(m, _ops({"op": "update_room", "room_id": rid, "floor_finish": "auto", "wall_colour": "auto"}))
    assert (m.building.floors[0].rooms[0].floor_finish, m.building.floors[0].rooms[0].wall_colour) == (None, None)


@pytest.mark.parametrize("bad", [{"wall_colour": "red"}, {"wall_colour": "#12345"}, {"floor_finish": "carpet"}])
def test_unknown_finishes_and_colours_are_refused(bad):
    with pytest.raises(ValidationError):
        _ops({"op": "update_room", "room_id": "R1", **bad})
