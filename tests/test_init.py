"""Setup, entities, actions, placement, moving (pytest-homeassistant-custom-component)."""
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import MockConfigEntry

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


async def test_setup_and_unload(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get("sensor.orchid_estimated_soil_moisture") is not None
    assert hass.states.get("sensor.plantbrain_plants_to_water") is not None
    await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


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
    assert c.s["moisture"] == 100.0 and c.s["feedback"][-1]["soil"] == "dry"


async def test_unknown_plant_raises(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "watered", {"device_id": "nope"}, blocking=True)


async def test_placement_select_needs_no_reload(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    c = _plant(entry)
    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        await hass.services.async_call("select", "select_option",
                                       {"entity_id": "select.orchid_placement", "option": "windowsill"}, blocking=True)
        await hass.async_block_till_done()
    reload.assert_not_called()
    assert c.placement == "windowsill" and c.s["log"][-1]["event"] == "moved"
    assert entry.subentries[c.subentry_id].data["placement"] == "windowsill"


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
