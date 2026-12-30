"""Selects: health (affects fertilizing, repotting and drying) and placement (quick move on the spot)."""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import HEALTH_STATES, PLACEMENT_OPTIONS
from .coordinator import PlantCoordinator
from .entity import PlantEntity
from .runtime import PlantBrainConfigEntry

PARALLEL_UPDATES = 0


async def async_setup_entry(hass: HomeAssistant, entry: PlantBrainConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    for sid, coordinator in entry.runtime_data.plants.items():
        async_add_entities([PlantHealth(coordinator), PlantPlacement(coordinator)], config_subentry_id=sid)


class PlantHealth(PlantEntity, SelectEntity):
    _attr_options = HEALTH_STATES
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: PlantCoordinator) -> None:
        super().__init__(coordinator, "health")

    @property
    def current_option(self) -> str:
        return self.coordinator.data["health"]

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.async_set_health(option)


class PlantPlacement(PlantEntity, SelectEntity):
    """Where the plant stands in its room, like 'windowsill above a radiator'."""

    _attr_options = PLACEMENT_OPTIONS
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: PlantCoordinator) -> None:
        super().__init__(coordinator, "placement")

    @property
    def current_option(self) -> str:
        return self.coordinator.placement

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.async_set_placement(option)
