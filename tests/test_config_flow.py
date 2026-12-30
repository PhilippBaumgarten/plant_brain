"""Config, options and sub-entry flows (pytest-homeassistant)."""
from unittest.mock import patch

import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant.common import MockConfigEntry

from custom_components.plant_brain.const import DOMAIN
from custom_components.plant_brain.taxonomy import NameCheck

CHECK = "custom_components.plant_brain.config_flow.async_check_name"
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
    with patch(CHECK, return_value=NameCheck("accepted", None, "1", "Orchidaceae", "GENUS")):
        result = await hass.config_entries.subentries.async_configure(
            result["flow_id"], {"botanical_name": "phalaenopsis HYBRID", "display_name": "Orchid"})
    assert result["step_id"] == "location"
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {
        "area": "bedroom", "placement": "windowsill_radiator", "window_direction": "south",
        "plant_sensors": {}, "light_extras": {}})
    assert result["step_id"] == "pot"
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {
        "pot_diameter_cm": 20, "pot_material": "plastic", "last_watered": "2026-12-27", "advanced": {}})
    assert result["type"] is FlowResultType.CREATE_ENTRY and result["title"] == "Orchid"
    sub = next(iter(hub.subentries.values()))
    assert sub.data["botanical_name"] == "Phalaenopsis hybrid" and sub.data["placement"] == "windowsill_radiator"
    assert sub.data["light_factor"] == 1.0 and sub.data["location_area"] == "bedroom"


@pytest.mark.parametrize(("name", "error"), [
    ("Phalaenopsis", "name_genus_only"), ("Ficus sp.", "name_unspecific"),
    ("orchid", "name_genus_only"),      # a common name is one word: ask for genus and species
    ("4 orchids", "name_format"),       # not a botanical name at all
])
async def test_invalid_names(hass: HomeAssistant, hub: MockConfigEntry, name: str, error: str) -> None:
    result = await _start_plant(hass, hub)
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"botanical_name": name})
    assert result["errors"] == {"botanical_name": error}


async def test_synonym_menu(hass: HomeAssistant, hub: MockConfigEntry) -> None:
    result = await _start_plant(hass, hub)
    with patch(CHECK, return_value=NameCheck("synonym", "Dracaena trifasciata", "9", "Asparagaceae", "SPECIES")):
        result = await hass.config_entries.subentries.async_configure(
            result["flow_id"], {"botanical_name": "Sansevieria trifasciata"})
    assert result["type"] is FlowResultType.MENU and result["step_id"] == "name_synonym"
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"next_step_id": "use_suggestion"})
    assert result["step_id"] == "location"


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
