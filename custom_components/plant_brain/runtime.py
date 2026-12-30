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
    CONF_AREA, CONF_PLACEMENT, CONF_SOURCE_CLASSES, DOMAIN, ROOM_KEYS, STORAGE_VERSION, SUBENTRY_PLANT,
    SUBENTRY_ROOM, UPDATE_MINUTES,
)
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

    @callback
    def async_clear_detection(self) -> None:
        self._detect.clear()

    @property
    def source_classes(self) -> list[str]:
        return list(self.options.get(CONF_SOURCE_CLASSES) or DEFAULT_SOURCE_CLASSES)

    def add_plant(self, coordinator: PlantCoordinator) -> None:
        self.plants[coordinator.subentry_id] = coordinator
        self.by_device[coordinator.device_id] = coordinator

    @callback
    def async_update_plant_data(self, subentry_id: str, data: dict[str, Any]) -> None:
        """Write plant settings changed by the integration itself (no reload)."""
        subentry = self.entry.subentries[subentry_id]
        # first the fingerprint: Home Assistant starts the update listener eagerly, inside the update call
        self.fingerprint = config_fingerprint(self.entry, {subentry_id: data})
        self.hass.config_entries.async_update_subentry(self.entry, subentry, data=data)

    @callback
    def async_plant_updated(self) -> None:
        """A plant has new data: hub entities (counts) follow."""
        self.hub.async_update_listeners()

    def check_global_entities(self) -> None:
        """Repair issues for chosen global or room entities that no longer exist."""
        if self.hass.state is not CoreState.running:
            return
        checks: list[tuple[str, str, str | None]] = [
            (f"missing_global_{key}", ent, None) for key, ent in self.outdoor.configured_entities().items()]
        for area, room in self.rooms.items():
            sid = self.room_subentry[area]
            for key in ROOM_KEYS:
                checks.extend((f"missing_room_{sid}_{ent}", ent, sid) for ent in room.get(key) or [])
        reg = er.async_get(self.hass)
        for issue_id, ent, sid in checks:
            if self.hass.states.get(ent) is None and reg.async_get(ent) is None:
                kwargs: dict[str, Any] = {"config_entry_id": self.entry.entry_id}
                if sid:
                    kwargs["config_subentry_id"] = sid
                ir.async_create_issue(
                    self.hass, DOMAIN, issue_id, is_fixable=False, severity=ir.IssueSeverity.WARNING,
                    translation_key="missing_room_entity" if sid else "missing_global_entity",
                    translation_placeholders={"entity": ent, "room": self.entry.subentries[sid].title if sid else "-"},
                    **kwargs)
            else:
                ir.async_delete_issue(self.hass, DOMAIN, issue_id)

    async def async_cleanup_stores(self) -> None:
        """Delete the stored state of plants that were removed."""
        index: Store[dict[str, Any]] = Store(self.hass, STORAGE_VERSION, INDEX_KEY)
        known = set((await index.async_load() or {}).get("plants", []))
        current = set(self.plants)
        for gone in known - current:
            await Store(self.hass, STORAGE_VERSION, f"{DOMAIN}.{gone}").async_remove()
            _LOGGER.debug("Removed stored state of deleted plant %s", gone)
        if known != current:
            await index.async_save({"plants": sorted(current)})


async def async_remove_all_stores(hass: HomeAssistant) -> None:
    index: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, INDEX_KEY)
    for sid in (await index.async_load() or {}).get("plants", []):
        await Store(hass, STORAGE_VERSION, f"{DOMAIN}.{sid}").async_remove()
    await index.async_remove()
