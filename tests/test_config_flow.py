"""Config, options and sub-entry flows (pytest-homeassistant)."""
from unittest.mock import patch

import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant.common import MockConfigEntry

from custom_components.plant_brain.const import DOMAIN
GLOBAL = {"weather_entity": "weather.home", "outdoor_sensors": {}, "room_detection": {"source_classes": ["multisensor"]},
          "physics": {"window_transmission": 70, "heating_limit": 15, "radiator_offset": 6}}


@pytest.fixture
async def hub(hass: HomeAssistant) -> MockConfigEntry:
    hass.states.async_set("weather.home", "sunny", {"temperature": 3})
    entry = MockConfigEntry(domain=DOMAIN, title="PlantBrain", version=3, minor_version=1, data={}, options={})
    entry.add_to_hass(hass)
    with patch("custom_components.plant_brain.async_setup_entry", return_value=None):
        await hass.config_entries.async_setup(entry.entry_id)
    return entry


async def test_user_creates_the_hub(hass: HomeAssistant) -> None:
    hass.states.async_set("weather.home", "sunny", {"temperature": 3})
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    with patch("custom_components.plant_brain.async_setup_entry", return_value=None):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], GLOBAL)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"]["weather_entity"] == "weather.home"
    assert result["options"]["source_classes"] == ["multisensor"]
    assert result["options"]["clear_statistics"] is True          # default: statistics of deleted plants go too


async def test_hub_only_once(hass: HomeAssistant, hub: MockConfigEntry) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "single_instance_allowed"


async def test_missing_weather_entity(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {**GLOBAL, "weather_entity": "weather.none"})
    assert result["errors"] == {"base": "entity_not_found"}


async def _start_plant(hass, hub):
    return await hass.config_entries.subentries.async_init((hub.entry_id, "plant"), context={"source": SOURCE_USER})


async def test_add_plant(hass: HomeAssistant, hub: MockConfigEntry) -> None:
    result = await _start_plant(hass, hub)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"botanical_name": " phalaenopsis  HYBRID ", "display_name": "Orchid"})
    assert result["step_id"] == "location"
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {
        "area": "bedroom", "placement": "windowsill_radiator", "window_direction": "south",
        "plant_sensors": {}, "light_extras": {}})
    assert result["step_id"] == "pot"
    assert result["description_placeholders"]["entry"].startswith("Phalaenopsis")   # care guide entry found
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {
        "pot_diameter_cm": 20, "pot_material": "plastic", "last_watered": "2026-12-27", "advanced": {}})
    assert result["type"] is FlowResultType.CREATE_ENTRY and result["title"] == "Orchid"
    sub = next(iter(hub.subentries.values()))
    assert sub.data["botanical_name"] == "phalaenopsis HYBRID"          # stored as entered, nothing checked online
    assert "taxon" not in sub.data and sub.data["placement"] == "windowsill_radiator"
    assert sub.data["light_factor"] == 1.0 and sub.data["location_area"] == "bedroom"


@pytest.mark.parametrize("name", ["Aglaonema Crete Flame", "orchid", "Ficus sp.", "4 orchids"])
async def test_any_name_is_accepted(hass: HomeAssistant, hub: MockConfigEntry, name: str) -> None:
    result = await _start_plant(hass, hub)
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"botanical_name": name})
    assert result["step_id"] == "location"


async def test_blank_name(hass: HomeAssistant, hub: MockConfigEntry) -> None:
    result = await _start_plant(hass, hub)
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"botanical_name": "   "})
    assert result["errors"] == {"botanical_name": "name_missing"}


async def test_plant_without_entry_gets_the_same_flow(hass: HomeAssistant, hub: MockConfigEntry) -> None:
    result = await _start_plant(hass, hub)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"botanical_name": "Monstera deliciosa"})
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {
        "area": "bedroom", "placement": "room", "window_direction": "none", "plant_sensors": {}, "light_extras": {}})
    assert result["step_id"] == "pot" and result["description_placeholders"]["entry"] == "-"
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {
        "pot_diameter_cm": 20, "pot_material": "plastic", "advanced": {"watering_group": "moist"}})
    assert result["type"] is FlowResultType.CREATE_ENTRY and result["title"] == "Monstera deliciosa"


async def test_options_flow(hass: HomeAssistant, hub: MockConfigEntry) -> None:
    result = await hass.config_entries.options.async_init(hub.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], GLOBAL)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert hub.options["window_transmission"] == 70


async def test_room_flow_prefills_and_blocks_duplicates(hass: HomeAssistant, hub: MockConfigEntry) -> None:
    result = await hass.config_entries.subentries.async_init((hub.entry_id, "room"), context={"source": SOURCE_USER})
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"area": "bedroom"})
    assert result["step_id"] == "sources"
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    result = await hass.config_entries.subentries.async_init((hub.entry_id, "room"), context={"source": SOURCE_USER})
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"area": "bedroom"})
    assert result["errors"] == {"area": "room_exists"}
