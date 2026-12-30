"""Buttons for quick care logging."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import PlantCoordinator
from .entity import PlantEntity
from .runtime import PlantBrainConfigEntry

PARALLEL_UPDATES = 0
BUTTONS = ("watered", "fertilized", "repotted", "rotated", "snooze_water")


async def async_setup_entry(hass: HomeAssistant, entry: PlantBrainConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    for sid, coordinator in entry.runtime_data.plants.items():
        async_add_entities([PlantButton(coordinator, b) for b in BUTTONS], config_subentry_id=sid)


class PlantButton(PlantEntity, ButtonEntity):
    def __init__(self, coordinator: PlantCoordinator, key: str) -> None:
        super().__init__(coordinator, key if key == "snooze_water" else f"mark_{key}")
        self._key = key

    async def async_press(self) -> None:
        c = self.coordinator
        if self._key == "watered":
            await c.async_watered()
        elif self._key == "snooze_water":
            await c.async_snooze("water")
        elif self._key == "repotted":
            await c.async_repotted()      # quick log: same pot, watered today
        else:
            await c.async_mark(self._key)
