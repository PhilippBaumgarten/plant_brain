"""Diagnostics download (no secrets are stored by this integration)."""
from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntry

from .const import DOMAIN
from .runtime import PlantBrainConfigEntry


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: PlantBrainConfigEntry) -> dict[str, Any]:
    runtime = entry.runtime_data
    snap = runtime.outdoor.snapshot
    return {
        "global_settings": dict(entry.options),
        "outdoor": snap.as_dict() if snap else None,
        "rooms": runtime.rooms,
        "automatic_detection": {area or "-": found for area, (_, found) in runtime._detect.items()},  # noqa: SLF001
        "plants": {c.title: {**c.diagnostics(), "data": c.data} for c in runtime.plants.values()},
    }


async def async_get_device_diagnostics(hass: HomeAssistant, entry: PlantBrainConfigEntry,
                                       device: DeviceEntry) -> dict[str, Any]:
    runtime = entry.runtime_data
    for ident in device.identifiers:
        if ident[0] == DOMAIN and (c := runtime.plants.get(ident[1])) is not None:
            return {"plant": c.title, **c.diagnostics(), "data": c.data}
    return await async_get_config_entry_diagnostics(hass, entry)
