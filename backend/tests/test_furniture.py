"""Furniture the user places: inside a room only, moves and turns, follows its room, goes with it, can be deleted."""
from pydantic import TypeAdapter

from app.geometry.derive import derive_model
from app.geometry.operations import Operation, apply_operations


def _ops(*ops):
    return TypeAdapter(list[Operation]).validate_python(list(ops))


def _centre(room):
    xs, ys = [p.x for p in room.polygon], [p.y for p in room.polygon]
    return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2


def test_furniture_is_placed_moved_turned_carried_and_deleted(two_rooms):
    m = two_rooms
    room = m.building.floors[0].rooms[0]
    x, y = _centre(room)
    m, res = apply_operations(m, _ops({"op": "add_furniture", "kind": "sofa", "x": x, "y": y}))
    assert res[0].ok, res[0].message
    fid = res[0].created_id
    m, res = apply_operations(m, _ops({"op": "move_furniture", "furniture_id": fid, "dx": 100, "dy": -50, "rotate_deg": 450}))
    assert res[0].ok
    item = derive_model(m)["floors"][0]["furniture"][0]
    assert (item["kind"], item["position"], item["rotation_deg"]) == ("sofa", (x + 100, y - 50), 90)
    # moving the room carries its furniture
    m, res = apply_operations(m, _ops({"op": "move_room", "room_id": room.id, "dx": 500, "dy": 0}))
    assert res[0].ok and m.building.floors[0].furniture[0].position.x == x + 600
    m, _ = apply_operations(m, _ops({"op": "delete_entity", "entity_id": fid}))
    assert m.building.floors[0].furniture == []


def test_furniture_stays_inside_the_house(two_rooms):
    m, res = apply_operations(two_rooms, _ops({"op": "add_furniture", "kind": "bed_double", "x": -99999, "y": -99999}))
    assert not res[0].ok and "inside a room" in res[0].message
    x, y = _centre(two_rooms.building.floors[0].rooms[0])
    m, res = apply_operations(two_rooms, _ops({"op": "add_furniture", "kind": "bed_double", "x": x, "y": y}))
    m, res = apply_operations(m, _ops({"op": "move_furniture", "furniture_id": res[0].created_id, "dx": 99999}))
    assert not res[0].ok and m.building.floors[0].furniture[0].position.x == x


def test_deleting_a_room_removes_its_furniture(two_rooms):
    room = two_rooms.building.floors[0].rooms[0]
    x, y = _centre(room)
    m, _ = apply_operations(two_rooms, _ops({"op": "add_furniture", "kind": "chair", "x": x, "y": y}))
    m, res = apply_operations(m, _ops({"op": "delete_room", "room_id": room.id}))
    assert res[0].ok and m.building.floors[0].furniture == []
