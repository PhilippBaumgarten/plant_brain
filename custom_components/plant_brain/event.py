"""Event entity: fires when a new care task becomes due (use it as automation trigger)."""
from __future__ import annotations

from typing import Any

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import TASKS
from .coordinator import PlantCoordinator
from .entity import PlantEntity
from .runtime import PlantBrainConfigEntry

PARALLEL_UPDATES = 0


async def async_setup_entry(hass: HomeAssistant, entry: PlantBrainConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    for sid, coordinator in entry.runtime_data.plants.items():
        async_add_entities([PlantCareEvent(coordinator)], config_subentry_id=sid)


class PlantCareEvent(PlantEntity, EventEntity):
    _attr_event_types = TASKS

    def __init__(self, coordinator: PlantCoordinator) -> None:
        super().__init__(coordinator, "care_task")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.coordinator.async_add_task_listener(self._handle_task))

    @callback
    def async_entity_id_changed(self, old_entity_id: str) -> None:
        """Renaming the entity ID keeps the task listener (nothing is keyed on the entity ID)."""
        super().async_entity_id_changed(old_entity_id)

    @callback
    def _handle_task(self, task: str, attributes: dict[str, Any]) -> None:
        self._trigger_event(task, attributes)
        self.async_write_ha_state()
