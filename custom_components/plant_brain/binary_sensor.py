"""Binary sensors: one per care task and plant."""
from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import TASKS
from .coordinator import PlantCoordinator
from .entity import PlantEntity
from .runtime import PlantBrainConfigEntry

PARALLEL_UPDATES = 0


async def async_setup_entry(hass: HomeAssistant, entry: PlantBrainConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    for sid, coordinator in entry.runtime_data.plants.items():
        async_add_entities([PlantTaskSensor(coordinator, t) for t in TASKS], config_subentry_id=sid)


class PlantTaskSensor(PlantEntity, BinarySensorEntity):
    def __init__(self, coordinator: PlantCoordinator, task: str) -> None:
        super().__init__(coordinator, f"needs_{task}")
        self._task = task
        if task == "environment":
            self._attr_device_class = BinarySensorDeviceClass.PROBLEM

    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.data["tasks"][self._task])

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        d = self.coordinator.data
        attrs: dict[str, Any] = {"task": self._task, "device_id": self.coordinator.device_id}
        if self._task == "environment":
            attrs["reasons"] = d["environment"]
        elif self._task == "fertilize":
            attrs["pause_reasons"] = d["fertilize_pause"]
        elif self._task == "repot":
            attrs["last_repot_unknown"] = d["repot_unknown"]
        return attrs
