"""Moving and repotting (no Home Assistant needed)."""
from tests._pure import lifecycle as lc, model


def _state():
    return {"moisture": 55.0, "k": 2.0, "last_watered": "2026-12-20T08:00:00+00:00",
            "last_fertilized": "2026-12-01T08:00:00+00:00", "last_repotted": "2024-04-01T08:00:00+00:00",
            "last_rotated": "2026-12-01T08:00:00+00:00", "dli_hist": [4.0, 5.0, 6.0], "dli_today": 1.2,
            "snooze": {"environment": "x", "repot": "y"}, "due": ["repot", "water"], "log": [], "location": None}


def test_first_run_sets_location_without_move():
    s = _state()
    lc.apply_move(s, "2026-12-28T10:00:00+00:00", ["bedroom", "east", 1.0])
    assert s["location"] == ["bedroom", "east", 1.0]
    assert s["dli_hist"] == [4.0, 5.0, 6.0] and s["log"] == []


def test_move_keeps_pot_soil_and_learning_but_resets_light_and_rotation():
    s = _state()
    s["location"] = ["bedroom", "east", 1.0]
    lc.apply_move(s, "2026-12-28T10:00:00+00:00", ["guest_room", "south", 0.8], "Bedroom", "Guest room")
    assert s["moisture"] == 55.0 and s["k"] == 2.0                     # same pot, same soil, same plant
    assert s["last_watered"] == "2026-12-20T08:00:00+00:00"            # care dates kept
    assert s["dli_hist"] == [] and s["dli_today"] == 0.0               # light of the old spot is not valid
    assert s["last_rotated"] == "2026-12-28T10:00:00+00:00"            # new window: start rotating anew
    assert s["recalibrate"] == lc.RECALIBRATION_FEEDBACKS
    assert s["log"][-1]["event"] == "moved" and s["log"][-1]["to_room"] == "Guest room"
    assert "environment" not in s["snooze"]


def test_repot_same_spot():
    s = _state()
    s["location"] = ["bedroom", "east", 1.0]
    lc.apply_repot(s, "2026-12-28T10:00:00+00:00", watered=True, threshold=40,
                   pot_from="14 cm plastic", pot_to="17 cm terracotta")
    assert s["location"] == ["bedroom", "east", 1.0]                   # spot unchanged
    assert s["last_repotted"] == "2026-12-28T10:00:00+00:00"
    assert abs(s["k"] - 2 ** 0.5) < 1e-3                               # plant share of k kept
    assert s["moisture"] == 100.0 and s["last_watered"] == "2026-12-28T10:00:00+00:00"
    assert "repot" not in s["due"] and "repot" not in s["snooze"]
    assert s["recalibrate"] == lc.RECALIBRATION_FEEDBACKS
    assert s["log"][-1] == {"t": "2026-12-28T10:00:00+00:00", "event": "repotted",
                            "pot_from": "14 cm plastic", "pot_to": "17 cm terracotta", "watered": True}


def test_repot_without_watering_is_half_moist():
    s = _state()
    lc.apply_repot(s, "2026-12-28T10:00:00+00:00", watered=False, threshold=40)
    assert s["moisture"] == 70.0
    assert s["last_watered"] == "2026-12-20T08:00:00+00:00"


def test_recalibration_learns_faster():
    obs = model.observed_level("topdry", "bone_dry")
    normal = model.learn_k(1.0, 60, obs)
    fast = model.learn_k(1.0, 60, obs, model.LEARN_ALPHA_RECALIBRATE)
    assert fast > normal > 1.0
    assert model.k_after_repot(0.5) > 0.5 and model.k_after_repot(4.0) == 2.0


def test_log_is_bounded():
    s = {}
    for i in range(lc.LOG_MAX + 10):
        lc.log_event(s, f"t{i}", "watered")
    assert len(s["log"]) == lc.LOG_MAX and s["log"][-1]["t"] == f"t{lc.LOG_MAX + 9}"


def test_confirming_the_spot_after_a_move_logs_once():
    s = _state()
    s["location"] = ["bedroom", "east", 1.0]
    lc.apply_move(s, "2026-12-28T10:00:00+00:00", ["guest_room", "east", 1.0], "Bedroom", "Guest room")
    lc.apply_move(s, "2026-12-28T10:05:00+00:00", ["guest_room", "south", 0.7], "Guest room", "Guest room")
    assert [e["event"] for e in s["log"]] == ["moved"]
    assert s["log"][-1]["t"] == "2026-12-28T10:05:00+00:00" and s["location"] == ["guest_room", "south", 0.7]
    lc.apply_move(s, "2026-12-29T09:00:00+00:00", ["guest_room", "south", 0.5], "Guest room", "Guest room")
    assert s["log"][-1]["t"] == "2026-12-29T09:00:00+00:00"


def test_placement_change_is_a_move_in_the_same_room():
    a = lc.location_fingerprint("bedroom", "windowsill_radiator", "south", 1.0)
    b = lc.location_fingerprint("bedroom", "windowsill", "south", 1.0)
    assert a != b and a[0] == b[0]
    s = _state()
    s["location"] = a
    lc.apply_move(s, "2026-12-28T10:00:00+00:00", b, "Bedroom", "Bedroom")
    assert s["moisture"] == 55.0 and s["log"][-1]["same_room"] is True


def test_statistics_of_deleted_plants_only():
    from types import SimpleNamespace as E

    entries = [
        E(entity_id="sensor.bedroom_orchid_moisture", platform="plant_brain", domain="sensor", unique_id="sub1_moisture"),
        E(entity_id="sensor.bedroom_orchid_dli", platform="plant_brain", domain="sensor", unique_id="sub1_dli"),
        E(entity_id="button.bedroom_orchid_watered", platform="plant_brain", domain="button", unique_id="sub1_mark_watered"),
        E(entity_id="sensor.bedroom_fern_moisture", platform="plant_brain", domain="sensor", unique_id="sub12_moisture"),
        E(entity_id="sensor.other_moisture", platform="other", domain="sensor", unique_id="sub1_moisture"),
    ]
    assert lc.owned_statistic_ids(entries, "plant_brain", ["sub1"]) == [
        "sensor.bedroom_orchid_dli", "sensor.bedroom_orchid_moisture"]       # not sub12, not buttons, not others
    assert lc.owned_statistic_ids(entries, "plant_brain", []) == []
