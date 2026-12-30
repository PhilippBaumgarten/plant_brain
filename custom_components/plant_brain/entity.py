"""Base entities and device info: one hub device, one device per plant (via the hub)."""
from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN

if TYPE_CHECKING:
    from .coordinator import PlantCoordinator
    from .runtime import HubCoordinator


class PlantEntity(CoordinatorEntity["PlantCoordinator"]):
    """Entity of one plant. The device is registered in async_setup_entry."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: PlantCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.subentry_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, coordinator.subentry_id)})

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.data is not None


class HubEntity(CoordinatorEntity["HubCoordinator"]):
    """Entity of the PlantBrain hub (outdoor conditions, care overview)."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: HubCoordinator, key: str) -> None:
        super().__init__(coordinator)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry_id)})

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.data is not None
