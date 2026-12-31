"""Runtime of the PlantBrain entry: global settings, rooms, plants and the hub coordinator.

One config entry ("PlantBrain") holds the global settings (weather, sun, sensor rules,
physics defaults) as options. Plants and rooms are config sub-entries. The update
listener reloads the entry when the user changed something; changes the integration
writes itself (a new pot after repotting) do not cause a reload.
"""
from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CoreState, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .classify import DEFAULT_SOURCE_CLASSES
from .const import (
    CONF_AREA, CONF_CLEAR_STATISTICS, CONF_PLACEMENT, CONF_SOURCE_CLASSES, DEFAULT_CLEAR_STATISTICS, DOMAIN,
    ROOM_KEYS, STORAGE_VERSION, SUBENTRY_PLANT, SUBENTRY_ROOM, UPDATE_MINUTES,
)
from .lifecycle import owned_statistic_ids
from .outdoor import OutdoorContext, OutdoorSnapshot
from .rooms import async_detect_room

if TYPE_CHECKING:
    from .coordinator import PlantCoordinator

_LOGGER = logging.getLogger(__name__)
INDEX_KEY = f"{DOMAIN}.index"

type PlantBrainConfigEntry = ConfigEntry[PlantBrainRuntime]


def config_fingerprint(entry: ConfigEntry, pending: dict[str, Mapping[str, Any]] | None = None) -> str:
    """Everything the user configures: options and all sub-entries.

    `pending` replaces the data of sub-entries that are about to be written, so the
    fingerprint can be set before the write (update listeners may run during it).
    """
    pending = pending or {}
    return json.dumps({
        "options": dict(entry.options),
        "subentries": {sid: [sub.subentry_type, sub.title, dict(pending.get(sid, sub.data))]
                       for sid, sub in entry.subentries.items()},
    }, sort_keys=True, default=str)


class HubCoordinator(DataUpdateCoordinator[OutdoorSnapshot]):
    """Refreshes the outdoor snapshot; hub entities also follow plant updates."""

    config_entry: PlantBrainConfigEntry

    def __init__(self, hass: HomeAssistant, entry: PlantBrainConfigEntry, runtime: PlantBrainRuntime) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=f"{DOMAIN} outdoor",
                         update_interval=timedelta(minutes=UPDATE_MINUTES))
        self.runtime = runtime

    async def _async_update_data(self) -> OutdoorSnapshot:
        snap = await self.runtime.outdoor.async_snapshot(force=True)
        self.runtime.check_global_entities()
        return snap


class PlantBrainRuntime:
    """Shared state of the loaded entry."""

    def __init__(self, hass: HomeAssistant, entry: PlantBrainConfigEntry, kb: dict[str, dict]) -> None:
        self.hass = hass
        self.entry = entry
        self.kb = kb
        self.options: dict[str, Any] = dict(entry.options)
        self.outdoor = OutdoorContext(hass, self.options)
        self.plants: dict[str, PlantCoordinator] = {}
        self.by_device: dict[str, PlantCoordinator] = {}
        self.rooms: dict[str, dict[str, Any]] = {}
        self.room_subentry: dict[str, str] = {}
        for sub in entry.subentries.values():
            if sub.subentry_type == SUBENTRY_ROOM and (area := sub.data.get(CONF_AREA)):
                self.rooms[area] = dict(sub.data)
                self.room_subentry[area] = sub.subentry_id
        self.outdoor.need_rain = any(sub.data.get(CONF_PLACEMENT) == "outdoor_exposed"
                                     for sub in entry.subentries.values() if sub.subentry_type == SUBENTRY_PLANT)
        self.fingerprint = config_fingerprint(entry)
        self.hub = HubCoordinator(hass, entry, self)
        self.hub_device_id: str | None = None
        self._detect: dict[str | None, tuple[Any, dict[str, Any]]] = {}

    @callback
    def detect(self, area_id: str | None) -> dict[str, Any]:
        """Automatic room detection, cached for a few minutes (shared by all plants of a room)."""
        now = dt_util.utcnow()
        cached = self._detect.get(area_id)
        if cached and now - cached[0] < timedelta(minutes=5):
            return cached[1]
        found = async_detect_room(self.hass, area_id, self.source_classes)
        self._detect[area_id] = (now, found)
        return found

    @property
    def source_classes(self) -> list[str]:
        return list(self.options.get(CONF_SOURCE_CLASSES) or DEFAULT_SOURCE_CLASSES)

    def add_plant(self, coordinator: PlantCoordinator) -> None:
        self.plants[coordinator.subentry_id] = coordinator
        self.by_device[coordinator.device_id] = coordinator
        # hub entities (counts) follow each plant, once its new data is set
        self.entry.async_on_unload(coordinator.async_add_listener(self.hub.async_update_listeners))

    @callback
    def async_update_plant_data(self, subentry_id: str, data: dict[str, Any]) -> None:
        """Write plant settings changed by the integration itself (no reload)."""
        subentry = self.entry.subentries[subentry_id]
        # first the fingerprint: Home Assistant starts the update listener eagerly, inside the update call
        self.fingerprint = config_fingerprint(self.entry, {subentry_id: data})
        self.outdoor.need_rain = self.outdoor.need_rain or data.get(CONF_PLACEMENT) == "outdoor_exposed"
        self.hass.config_entries.async_update_subentry(self.entry, subentry, data=data)

    def check_global_entities(self) -> None:
        """Repair issues for chosen global or room entities that no longer exist (one issue per setting)."""
        if self.hass.state is not CoreState.running:
            return
        checks: list[tuple[str, list[str], str | None]] = [
            (f"missing_global_{key}", [ent], None) for key, ent in self.outdoor.configured_entities().items()]
        for area, room in self.rooms.items():
            sid = self.room_subentry[area]
            checks.extend((f"missing_room_{sid}_{key}", room.get(key) or [], sid) for key in ROOM_KEYS)
        reg = er.async_get(self.hass)
        for issue_id, entities, sid in checks:
            if missing := [e for e in entities if self.hass.states.get(e) is None and reg.async_get(e) is None]:
                kwargs: dict[str, Any] = {"config_entry_id": self.entry.entry_id}
                if sid:
                    kwargs["config_subentry_id"] = sid
                ir.async_create_issue(
                    self.hass, DOMAIN, issue_id, is_fixable=False, severity=ir.IssueSeverity.WARNING,
                    translation_key="missing_room_entity" if sid else "missing_global_entity",
                    translation_placeholders={"entity": ", ".join(missing),
                                              "room": self.entry.subentries[sid].title if sid else "-"},
                    **kwargs)
            else:
                ir.async_delete_issue(self.hass, DOMAIN, issue_id)

    async def async_forget_deleted_plants(self) -> None:
        """Delete the stored state of plants that were removed, and their statistics if enabled."""
        index: Store[dict[str, Any]] = Store(self.hass, STORAGE_VERSION, INDEX_KEY)
        known = set((await index.async_load() or {}).get("plants", []))
        current = set(self.plants)
        gone = known - current
        for sid in gone:
            await Store(self.hass, STORAGE_VERSION, f"{DOMAIN}.{sid}").async_remove()
            _LOGGER.debug("Removed stored state of deleted plant %s", sid)
        if gone and self.options.get(CONF_CLEAR_STATISTICS, DEFAULT_CLEAR_STATISTICS):
            # Home Assistant keeps removed entities as deleted entries for a while. An entity ID that is
            # registered again belongs to a new plant: its statistics stay.
            ent_reg = er.async_get(self.hass)
            async_clear_statistics(self.hass, [
                entity_id for entity_id in owned_statistic_ids(ent_reg.deleted_entities.values(), DOMAIN, gone)
                if ent_reg.async_get(entity_id) is None])
        if known != current:
            await index.async_save({"plants": sorted(current)})


@callback
def async_clear_statistics(hass: HomeAssistant, statistic_ids: list[str]) -> None:
    """Delete long-term statistics of PlantBrain sensors that are gone (Home Assistant keeps them otherwise)."""
    if not statistic_ids or "recorder" not in hass.config.components:
        return
    from homeassistant.components.recorder import get_instance  # noqa: PLC0415 - only when the recorder runs

    _LOGGER.info("Deleting the long-term statistics of %s", ", ".join(statistic_ids))
    get_instance(hass).async_clear_statistics(statistic_ids)


async def async_remove_all_stores(hass: HomeAssistant) -> None:
    index: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, INDEX_KEY)
    for sid in (await index.async_load() or {}).get("plants", []):
        await Store(hass, STORAGE_VERSION, f"{DOMAIN}.{sid}").async_remove()
    await index.async_remove()
