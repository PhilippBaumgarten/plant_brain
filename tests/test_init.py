"""Setup, entities, actions, placement, moving (pytest-homeassistant)."""
import logging
from datetime import timedelta
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from custom_components.plant_brain.const import DOMAIN

ORCHID = {"botanical_name": "Phalaenopsis hybrid", "taxon": {"status": "accepted"}, "area": "bedroom",
          "location_area": "bedroom", "placement": "windowsill_radiator", "window_direction": "south",
          "light_factor": 1.0, "pot_diameter_cm": 20, "pot_material": "plastic", "watering_group": "orchid_bark",
          "strict_verification": True}


@pytest.fixture
async def entry(hass: HomeAssistant) -> MockConfigEntry:
    area = ar.async_get(hass).async_create("Bedroom")
    assert area.id == "bedroom"
    ent_reg = er.async_get(hass)
    # a multisensor-like device in the bedroom: temperature + humidity + motion
    dev_entry = MockConfigEntry(domain="test")
    dev_entry.add_to_hass(hass)
    dev = dr.async_get(hass).async_get_or_create(config_entry_id=dev_entry.entry_id, identifiers={("test", "m1")})
    dr.async_get(hass).async_update_device(dev.id, area_id="bedroom")
    for uid, eid, dc in (("t", "sensor.bed_temperature", "temperature"), ("h", "sensor.bed_humidity", "humidity"),
                         ("m", "binary_sensor.bed_motion", "motion")):
        domain = eid.split(".")[0]
        ent_reg.async_get_or_create(domain, "test", uid, device_id=dev.id, original_device_class=dc,
                                    suggested_object_id=eid.split(".")[1])
    hass.states.async_set("sensor.bed_temperature", "20", {"unit_of_measurement": "°C"})
    hass.states.async_set("sensor.bed_humidity", "50", {"unit_of_measurement": "%"})
    hass.states.async_set("binary_sensor.bed_motion", "off")
    hass.states.async_set("weather.home", "cloudy", {"temperature": 0, "temperature_unit": "°C", "humidity": 85})
    entry = MockConfigEntry(
        domain=DOMAIN, title="PlantBrain", version=3, minor_version=1, data={},
        options={"source_classes": ["multisensor", "thermostat", "climate_sensor"]},
        subentries_data=[{"data": ORCHID, "subentry_type": "plant", "title": "Orchid", "unique_id": None}])
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _plant(entry):
    return next(iter(entry.runtime_data.plants.values()))


def _entity_id(hass: HomeAssistant, entry: MockConfigEntry, platform: str, key: str, plant=None) -> str:
    """Entity ID looked up by unique ID, so the tests do not depend on how Home Assistant names entities."""
    reg = er.async_get(hass)
    entity_id = reg.async_get_entity_id(platform, DOMAIN, f"{plant.subentry_id if plant else entry.entry_id}_{key}")
    registered = sorted(e.entity_id for e in er.async_entries_for_config_entry(reg, entry.entry_id))
    assert entity_id, f"{platform} '{key}' is not registered. Registered: {registered}"
    return entity_id


EXPECTED = (("sensor", "moisture"), ("sensor", "next_watering"), ("sensor", "next_fertilizing"),
            ("sensor", "next_repot"), ("sensor", "status"), ("binary_sensor", "needs_water"),
            ("button", "mark_watered"), ("select", "placement"), ("select", "health"), ("event", "care_task"))


async def test_setup_and_unload(hass: HomeAssistant, entry: MockConfigEntry, caplog: pytest.LogCaptureFixture) -> None:
    assert entry.state is ConfigEntryState.LOADED
    errors = [r.getMessage() for r in caplog.get_records("setup") if r.levelno >= logging.ERROR]
    c = _plant(entry)
    for platform, key in EXPECTED:
        entity_id = _entity_id(hass, entry, platform, key, c)
        assert hass.states.get(entity_id) is not None, f"{entity_id} has no state. Errors during setup: {errors}"
    assert hass.states.get(_entity_id(hass, entry, "sensor", "plants_to_water")) is not None
    await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_outdoor_light_is_diagnostic_and_off(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    reg_entry = er.async_get(hass).async_get(_entity_id(hass, entry, "sensor", "outdoor_light"))
    assert reg_entry.entity_category is EntityCategory.DIAGNOSTIC
    assert reg_entry.disabled_by is er.RegistryEntryDisabler.INTEGRATION
    assert hass.states.get(reg_entry.entity_id) is None


@pytest.mark.parametrize(("old_object_id", "expected"), [
    ("plantbrain_heizbedarf", "sensor.plantbrain_geschatzte_heizleistung"),
    ("plantbrain_heating_demand", "sensor.plantbrain_estimated_heating_power"),
    ("my_heating", "sensor.my_heating"),
])
async def test_renamed_heating_sensor_keeps_its_entity(hass: HomeAssistant, old_object_id: str, expected: str) -> None:
    hass.states.async_set("weather.home", "cloudy", {"temperature": 0, "temperature_unit": "°C", "humidity": 85})
    hub = MockConfigEntry(domain=DOMAIN, title="PlantBrain", version=3, minor_version=1, data={},
                          options={"source_classes": ["multisensor", "thermostat", "climate_sensor"]})
    hub.add_to_hass(hass)
    reg = er.async_get(hass)
    reg.async_get_or_create("sensor", DOMAIN, f"{hub.entry_id}_heating_demand", config_entry=hub,
                            suggested_object_id=old_object_id)
    assert await hass.config_entries.async_setup(hub.entry_id)
    await hass.async_block_till_done()
    assert reg.async_get_entity_id("sensor", DOMAIN, f"{hub.entry_id}_heating_demand") is None
    assert reg.async_get_entity_id("sensor", DOMAIN, f"{hub.entry_id}_estimated_heating_power") == expected
    assert hass.states.get(expected) is not None


async def test_devices_hub_and_plant(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    devices = {d.model_id: d for d in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)}
    plant, hub = devices["plant"], devices["hub"]
    assert plant.name == "Orchid" and plant.model == "Phalaenopsis hybrid" and plant.area_id == "bedroom"
    assert plant.via_device_id == hub.id and plant.config_subentry_id is not None


async def test_room_sensors_found_and_radiator_dries_the_air(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    c = _plant(entry)
    assert c.room.temperature.sources == ["sensor.bed_temperature"]
    assert c.data["room_humidity"] == 50.0
    assert c.data["humidity"] < 50.0                     # warmer air above the radiator holds the same water


async def test_watered_by_device(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    c = _plant(entry)
    c.s["moisture"] = 15.0
    await hass.services.async_call(DOMAIN, "watered", {"device_id": c.device_id, "soil_state": "dry"}, blocking=True)
    # a refresh right after watering may already have dried the pot by a few millionths
    assert c.s["moisture"] == pytest.approx(100.0, abs=0.01) and c.s["feedback"][-1]["soil"] == "dry"


async def test_still_moist_is_a_check_without_watering(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    c = _plant(entry)
    c.s["moisture"], c.s["last_watered"] = 20.0, "2026-12-01T08:00:00+00:00"
    await hass.services.async_call(DOMAIN, "watered", {"device_id": c.device_id, "soil_state": "still_moist"},
                                   blocking=True)
    assert c.s["moisture"] == pytest.approx(35.0, abs=0.01)          # orchid in bark: threshold 20 % + 15
    assert c.s["last_watered"] == "2026-12-01T08:00:00+00:00"
    assert c.s["k"] < 1.0 and c.s["feedback"][-1]["soil"] == "still_moist" and c.s["log"][-1]["event"] == "checked"


async def test_water_event_says_how_to_check(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    c = _plant(entry)
    c.s["moisture"] = 5.0
    await c.async_refresh()
    await hass.async_block_till_done()
    state = hass.states.get(_entity_id(hass, entry, "event", "care_task", c))
    assert state.attributes["event_type"] == "water" and state.attributes["watering_group"] == "orchid_bark"


async def test_care_profile_shows_the_care_guide(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """The plant was set up by 0.4 (with a name check result in its data): it still finds its entry."""
    c = _plant(entry)
    entity_id = _entity_id(hass, entry, "sensor", "data_quality", c)
    assert er.async_get(hass).async_get(entity_id).entity_category is EntityCategory.DIAGNOSTIC
    state = hass.states.get(entity_id)
    a = state.attributes
    assert state.state == "verified"          # every reminder value of the Phalaenopsis entry is confirmed
    assert a["entry"] == "phalaenopsis" and a["match"] == "genus" and a["watering_group"] == "orchid_bark"
    assert a["temperature_limits_c"] == [16, 32] and a["humidity_alert_below_pct"] == 50
    assert a["toxic_to"]["cats"] == "non_toxic" and a["watering"] and len(a["problems"]) >= 3


def test_care_guide_stays_out_of_the_recorder() -> None:
    from custom_components.plant_brain.const import CARE_GUIDE_ATTRIBUTES
    from custom_components.plant_brain.sensor import CareProfileSensor

    assert CareProfileSensor._unrecorded_attributes >= frozenset(CARE_GUIDE_ATTRIBUTES)


async def test_get_care_guide_action(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    c = _plant(entry)
    de = await hass.services.async_call(DOMAIN, "get_care_guide", {"device_id": c.device_id, "language": "de"},
                                        blocking=True, return_response=True)
    en = await hass.services.async_call(DOMAIN, "get_care_guide", {"device_id": c.device_id},
                                        blocking=True, return_response=True)
    assert de["plant"] == "Orchid" and de["entry"] == "phalaenopsis" and de["data_quality"] == "verified"
    assert "Rinde" in de["watering"] and "bark" in en["watering"]


@pytest.mark.parametrize("enabled", [True, False])
async def test_deleting_a_plant_clears_its_statistics(hass: HomeAssistant, entry: MockConfigEntry, enabled: bool) -> None:
    c = _plant(entry)
    moisture = _entity_id(hass, entry, "sensor", "moisture", c)
    hub_sensor = _entity_id(hass, entry, "sensor", "plants_to_water")
    hass.config_entries.async_update_entry(entry, options={**entry.options, "clear_statistics": enabled})
    await hass.async_block_till_done()
    hass.config.components.add("recorder")
    try:
        with patch("homeassistant.components.recorder.get_instance") as recorder:
            hass.config_entries.async_remove_subentry(entry, c.subentry_id)
            await hass.async_block_till_done()
    finally:
        hass.config.components.discard("recorder")
    clear = recorder.return_value.async_clear_statistics
    if not enabled:
        assert not clear.called
        return
    ids = clear.call_args.args[0]
    assert moisture in ids and hub_sensor not in ids and all(i.startswith("sensor.") for i in ids)


async def test_removing_plantbrain_clears_all_statistics(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    c = _plant(entry)
    moisture = _entity_id(hass, entry, "sensor", "moisture", c)
    hub_sensor = _entity_id(hass, entry, "sensor", "plants_to_water")
    hass.config.components.add("recorder")
    try:
        with patch("homeassistant.components.recorder.get_instance") as recorder:
            await hass.config_entries.async_remove(entry.entry_id)
            await hass.async_block_till_done()
    finally:
        hass.config.components.discard("recorder")
    ids = recorder.return_value.async_clear_statistics.call_args.args[0]
    assert moisture in ids and hub_sensor in ids


async def test_hub_count_follows_a_plant_at_once(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    c = _plant(entry)
    hub_sensor = _entity_id(hass, entry, "sensor", "plants_to_water")
    c.s["moisture"] = 5.0
    await c.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(hub_sensor).state == "1"
    await hass.services.async_call(DOMAIN, "watered", {"device_id": c.device_id}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get(hub_sensor).state == "0"


async def test_routine_updates_write_once_an_hour(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    c = _plant(entry)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=31))     # the state of the setup is written
    await hass.async_block_till_done()
    with patch.object(c._store, "async_delay_save", wraps=c._store.async_delay_save) as save:  # noqa: SLF001
        await c.async_refresh()
        await c.async_refresh()            # does not postpone the write planned by the first one
        assert [call.args[1] for call in save.call_args_list] == [3600]
        await hass.services.async_call(DOMAIN, "mark_fertilized", {"device_id": c.device_id}, blocking=True)
        assert save.call_args_list[-1].args[1] == 30      # an action is written within 30 seconds


async def test_room_issue_clears_when_the_entity_is_removed(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    from homeassistant.config_entries import ConfigSubentry
    room = {"area": "bedroom", "temperature_sources": ["sensor.gone"], "humidity_sources": [],
            "illuminance_sources": [], "window_contacts": [], "heating_sources": []}
    hass.config_entries.async_add_subentry(entry, ConfigSubentry(
        data=room, subentry_type="room", title="Bedroom", unique_id="bedroom"))
    await hass.async_block_till_done()
    sub = next(s for s in entry.subentries.values() if s.subentry_type == "room")
    issue_id = f"missing_room_{sub.subentry_id}_temperature_sources"
    await entry.runtime_data.hub.async_refresh()
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is not None
    hass.config_entries.async_update_subentry(entry, sub, data={**room, "temperature_sources": []})
    await hass.async_block_till_done()
    await entry.runtime_data.hub.async_refresh()
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is None

async def test_unknown_plant_raises(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "watered", {"device_id": "nope"}, blocking=True)


async def test_placement_select_needs_no_reload(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    c = _plant(entry)
    placement = _entity_id(hass, entry, "select", "placement", c)
    assert hass.states.get(placement).state == "windowsill_radiator"
    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        await hass.services.async_call("select", "select_option",
                                       {"entity_id": placement, "option": "windowsill"}, blocking=True)
        await hass.async_block_till_done()
    reload.assert_not_called()
    assert c.placement == "windowsill" and c.s["log"][-1]["event"] == "moved"
    assert entry.subentries[c.subentry_id].data["placement"] == "windowsill"
    assert hass.states.get(placement).state == "windowsill"


async def test_moving_asks_for_the_new_spot(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    c = _plant(entry)
    ar.async_get(hass).async_create("Guest room")
    dr.async_get(hass).async_update_device(c.device_id, area_id="guest_room")
    await hass.async_block_till_done()
    await c.async_refresh()
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"confirm_location_{c.subentry_id}") is not None
    assert c.data["room"] == "Guest room"


async def test_adding_a_plant_reloads_once(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    from homeassistant.config_entries import ConfigSubentry
    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        hass.config_entries.async_add_subentry(entry, ConfigSubentry(
            data={**ORCHID, "placement": "room"}, subentry_type="plant", title="Second", unique_id=None))
        await hass.async_block_till_done()
    reload.assert_called_once_with(entry.entry_id)
