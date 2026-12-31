"""Actions of PlantBrain (registered once in async_setup). Plants are addressed by their device."""
from __future__ import annotations

import probatio as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_DEVICE_ID
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .const import (
    CONF_POT_DIAMETER, CONF_POT_MATERIAL, CONF_REPOT_DATE, CONF_WATERED, DOMAIN, HEALTH_STATES, POT_MATERIALS,
    SOIL_STATES, TASKS,
)
from .coordinator import PlantCoordinator
from .knowledge_store import async_get_kb, async_import_species, ui_language

PLANT = {vol.Required(ATTR_DEVICE_ID): cv.string}


def _coordinator(hass: HomeAssistant, call: ServiceCall) -> PlantCoordinator:
    device_id = call.data[ATTR_DEVICE_ID]
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is not ConfigEntryState.LOADED:
            continue
        if (coordinator := entry.runtime_data.by_device.get(device_id)) is not None:
            return coordinator
    raise ServiceValidationError(translation_domain=DOMAIN, translation_key="unknown_plant",
                                 translation_placeholders={"device_id": device_id})


def async_setup_services(hass: HomeAssistant) -> None:
    async def watered(call: ServiceCall) -> None:
        await _coordinator(hass, call).async_watered(call.data.get("soil_state"))

    async def mark(call: ServiceCall) -> None:
        await _coordinator(hass, call).async_mark(call.service.removeprefix("mark_"))

    async def repotted(call: ServiceCall) -> None:
        when = call.data.get(CONF_REPOT_DATE)
        await _coordinator(hass, call).async_repotted(
            when=when.isoformat() if when else None,
            pot_diameter_cm=call.data.get(CONF_POT_DIAMETER),
            pot_material=call.data.get(CONF_POT_MATERIAL),
            watered=call.data.get(CONF_WATERED, True))

    async def snooze(call: ServiceCall) -> None:
        await _coordinator(hass, call).async_snooze(call.data["task"], call.data.get("hours"))

    async def set_health(call: ServiceCall) -> None:
        await _coordinator(hass, call).async_set_health(call.data["health"])

    async def get_care_guide(call: ServiceCall) -> ServiceResponse:
        coordinator = _coordinator(hass, call)
        language = call.data.get("language") or ui_language(hass)
        return {"plant": coordinator.plant_name, "data_quality": coordinator.profile.data_quality,
                **coordinator.care_guide(language)}

    async def _reload_entries() -> None:
        """Care guide entries are matched by the plant name: re-evaluate every plant."""
        for entry in hass.config_entries.async_entries(DOMAIN):
            if entry.state is ConfigEntryState.LOADED:
                hass.config_entries.async_schedule_reload(entry.entry_id)

    async def reload_knowledge(call: ServiceCall) -> None:
        await async_get_kb(hass, reload=True)
        await _reload_entries()

    async def import_species(call: ServiceCall) -> ServiceResponse:
        species_id = await async_import_species(hass, call.data["url"])
        await _reload_entries()
        return {"species_id": species_id}

    hass.services.async_register(DOMAIN, "watered", watered, vol.Schema(
        {**PLANT, vol.Optional("soil_state"): vol.In(SOIL_STATES)}))
    for svc in ("mark_fertilized", "mark_rotated"):
        hass.services.async_register(DOMAIN, svc, mark, vol.Schema(PLANT))
    hass.services.async_register(DOMAIN, "mark_repotted", repotted, vol.Schema({
        **PLANT,
        vol.Optional(CONF_REPOT_DATE): cv.date,
        vol.Optional(CONF_POT_DIAMETER): vol.All(vol.Coerce(float), vol.Range(min=4, max=120)),
        vol.Optional(CONF_POT_MATERIAL): vol.In(POT_MATERIALS),
        vol.Optional(CONF_WATERED, default=True): cv.boolean}))
    hass.services.async_register(DOMAIN, "snooze", snooze, vol.Schema({
        **PLANT, vol.Required("task"): vol.In(TASKS),
        vol.Optional("hours"): vol.All(vol.Coerce(float), vol.Range(min=0.5, max=24 * 60))}))
    hass.services.async_register(DOMAIN, "set_health", set_health, vol.Schema(
        {**PLANT, vol.Required("health"): vol.In(HEALTH_STATES)}))
    hass.services.async_register(DOMAIN, "get_care_guide", get_care_guide, vol.Schema(
        {**PLANT, vol.Optional("language"): vol.In(["de", "en"])}), supports_response=SupportsResponse.ONLY)
    hass.services.async_register(DOMAIN, "reload_knowledge", reload_knowledge, vol.Schema({}))
    hass.services.async_register(DOMAIN, "import_species", import_species,
                                 vol.Schema({vol.Required("url"): cv.url}),
                                 supports_response=SupportsResponse.OPTIONAL)
