"""PlantBrain: sensorless, self-calibrating houseplant care for Home Assistant.

One config entry (the PlantBrain hub) holds the global settings: weather, sun,
outdoor sensors and the rules for room sensors. Each plant is a config sub-entry
with its own device; rooms whose sensors should be pinned are sub-entries too.
"""
from __future__ import annotations

import logging

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar, config_validation as cv, device_registry as dr
from homeassistant.helpers.event import async_track_device_registry_updated_event
from homeassistant.helpers.typing import ConfigType

from .const import CONF_AREA, CONF_BOTANICAL, DOMAIN, SUBENTRY_PLANT
from .coordinator import PlantCoordinator
from .knowledge_store import async_get_kb
from .runtime import PlantBrainConfigEntry, PlantBrainRuntime, async_remove_all_stores, config_fingerprint
from .services import async_setup_services

_LOGGER = logging.getLogger(__name__)
PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR, Platform.BUTTON, Platform.EVENT, Platform.SELECT, Platform.SENSOR,
]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register actions once, when the integration loads."""
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: PlantBrainConfigEntry) -> None:
    kb = await async_get_kb(hass)
    runtime = PlantBrainRuntime(hass, entry, kb)
    entry.runtime_data = runtime
    dev_reg, area_reg = dr.async_get(hass), ar.async_get(hass)
    hub = dev_reg.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, entry.entry_id)}, name=entry.title,
        manufacturer="PlantBrain", model="Plant care hub", model_id="hub", entry_type=dr.DeviceEntryType.SERVICE)
    runtime.hub_device_id = hub.id
    await runtime.hub.async_config_entry_first_refresh()

    for subentry in entry.subentries.values():
        if subentry.subentry_type != SUBENTRY_PLANT:
            continue
        area_id = subentry.data.get(CONF_AREA)
        area = area_reg.async_get_area(area_id) if area_id else None
        # register the device first: the plant follows the room (area) of its device
        device = dev_reg.async_get_or_create(
            config_entry_id=entry.entry_id, config_subentry_id=subentry.subentry_id,
            identifiers={(DOMAIN, subentry.subentry_id)}, name=subentry.title, manufacturer="PlantBrain",
            model=subentry.data.get(CONF_BOTANICAL) or None, model_id="plant", suggested_area=area.name if area else None,
            via_device_id=hub.id)
        coordinator = PlantCoordinator(hass, entry, runtime, subentry, device.id)
        await coordinator.async_load()
        await coordinator.async_config_entry_first_refresh()
        runtime.add_plant(coordinator)
        entry.async_on_unload(async_track_device_registry_updated_event(
            hass, device.id, coordinator.async_device_updated))

    await runtime.async_cleanup_stores()
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)


async def _async_update_listener(hass: HomeAssistant, entry: PlantBrainConfigEntry) -> None:
    """Reload when the user changed settings, added or removed a plant or room.

    Plant settings the integration writes itself (a new pot after repotting, the
    placement select) are applied in place: the fingerprint is updated with them.
    """
    if config_fingerprint(entry) != entry.runtime_data.fingerprint:
        hass.config_entries.async_schedule_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: PlantBrainConfigEntry) -> None:
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)
    for coordinator in entry.runtime_data.plants.values():
        await coordinator.async_flush()


async def async_remove_entry(hass: HomeAssistant, entry: PlantBrainConfigEntry) -> None:
    """Delete the stored state of all plants when PlantBrain is removed."""
    await async_remove_all_stores(hass)

