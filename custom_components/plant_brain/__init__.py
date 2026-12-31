"""PlantBrain: sensorless, self-calibrating houseplant care for Home Assistant.

One config entry (the PlantBrain hub) holds the global settings: weather, sun,
outdoor sensors and the rules for room sensors. Each plant is a config sub-entry
with its own device; rooms whose sensors should be pinned are sub-entries too.
"""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import area_registry as ar, config_validation as cv, device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_device_registry_updated_event
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import slugify

from .const import (
    CONF_AREA, CONF_BOTANICAL, CONF_CLEAR_STATISTICS, DEFAULT_CLEAR_STATISTICS, DOMAIN, RENAMED_HUB_SENSORS,
    SUBENTRY_PLANT,
)
from .coordinator import PlantCoordinator
from .knowledge_store import async_get_kb
from .lifecycle import owned_statistic_ids
from .runtime import (
    PlantBrainConfigEntry, PlantBrainRuntime, async_clear_statistics, async_remove_all_stores, config_fingerprint,
)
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
    _async_migrate_renamed_hub_sensors(hass, entry, hub.name or entry.title)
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
            model=subentry.data.get(CONF_BOTANICAL) or None, model_id="plant",
            suggested_area=area.name if area else None, via_device_id=hub.id)
        coordinator = PlantCoordinator(hass, entry, runtime, subentry, device.id)
        await coordinator.async_load()
        await coordinator.async_config_entry_first_refresh()
        runtime.add_plant(coordinator)
        entry.async_on_unload(async_track_device_registry_updated_event(
            hass, device.id, coordinator.async_device_updated))

    await runtime.async_forget_deleted_plants()
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)


@callback
def _async_migrate_renamed_hub_sensors(hass: HomeAssistant, entry: PlantBrainConfigEntry, hub_name: str) -> None:
    """Give hub sensors whose key was renamed the new unique ID, so they keep their history.

    The entity ID follows the new name only while it is still the one Home Assistant made from the
    old name; an entity ID the user chose stays as it is.
    """
    ent_reg = er.async_get(hass)
    prefix = slugify(hub_name)
    for old_key, (new_key, names) in RENAMED_HUB_SENSORS.items():
        new_unique_id = f"{entry.entry_id}_{new_key}"
        entity_id = ent_reg.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_{old_key}")
        if entity_id is None or ent_reg.async_get_entity_id("sensor", DOMAIN, new_unique_id):
            continue
        updates: dict[str, Any] = {"new_unique_id": new_unique_id}
        for old_slug, new_slug in names.items():
            if entity_id == f"sensor.{prefix}_{old_slug}":
                new_entity_id = f"sensor.{prefix}_{new_slug}"
                if ent_reg.async_get(new_entity_id) is None and hass.states.get(new_entity_id) is None:
                    updates["new_entity_id"] = new_entity_id
                break
        _LOGGER.debug("Renaming hub sensor %s: %s", entity_id, updates)
        ent_reg.async_update_entity(entity_id, **updates)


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
    """Delete the stored state of all plants (and their statistics, if enabled) when PlantBrain is removed."""
    await async_remove_all_stores(hass)
    if entry.options.get(CONF_CLEAR_STATISTICS, DEFAULT_CLEAR_STATISTICS):
        # called before Home Assistant clears the registries: the entities are still registered
        ent_reg = er.async_get(hass)
        prefixes = [entry.entry_id, *entry.subentries]
        async_clear_statistics(hass, owned_statistic_ids(
            er.async_entries_for_config_entry(ent_reg, entry.entry_id), DOMAIN, prefixes))

