"""Sensors: per plant (moisture, dates, microclimate, status) and for the hub (overview, outdoor light)."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass, SensorEntity, SensorEntityDescription, SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfIrradiance, UnitOfPressure, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CARE_GUIDE_ATTRIBUTES, SUBENTRY_PLANT
from .coordinator import PlantCoordinator
from .entity import HubEntity, PlantEntity
from .knowledge_store import ui_language
from .runtime import HubCoordinator, PlantBrainConfigEntry

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class PlantSensorDescription(SensorEntityDescription):
    value_fn: Callable[[dict[str, Any]], Any]


SENSORS: tuple[PlantSensorDescription, ...] = (
    PlantSensorDescription(key="moisture", device_class=SensorDeviceClass.MOISTURE,
                           native_unit_of_measurement=PERCENTAGE, state_class=SensorStateClass.MEASUREMENT,
                           value_fn=lambda d: d["moisture"]),
    PlantSensorDescription(key="next_watering", device_class=SensorDeviceClass.TIMESTAMP,
                           value_fn=lambda d: d["next_watering"]),
    PlantSensorDescription(key="next_fertilizing", device_class=SensorDeviceClass.TIMESTAMP,
                           value_fn=lambda d: d["next_fertilizing"]),
    PlantSensorDescription(key="next_repot", device_class=SensorDeviceClass.TIMESTAMP,
                           value_fn=lambda d: d["next_repot"]),
    PlantSensorDescription(key="last_watered", device_class=SensorDeviceClass.TIMESTAMP,
                           value_fn=lambda d: d["last_watered"]),
    PlantSensorDescription(key="last_repotted", device_class=SensorDeviceClass.TIMESTAMP,
                           entity_category=EntityCategory.DIAGNOSTIC, value_fn=lambda d: d["last_repotted"]),
    PlantSensorDescription(key="status", device_class=SensorDeviceClass.ENUM,
                           options=["ok", "water", "environment", "fertilize", "repot", "rotate"],
                           value_fn=lambda d: d["status"]),
    PlantSensorDescription(key="plant_temperature", device_class=SensorDeviceClass.TEMPERATURE,
                           native_unit_of_measurement=UnitOfTemperature.CELSIUS,
                           state_class=SensorStateClass.MEASUREMENT, value_fn=lambda d: d["temperature"]),
    PlantSensorDescription(key="plant_humidity", device_class=SensorDeviceClass.HUMIDITY,
                           native_unit_of_measurement=PERCENTAGE, state_class=SensorStateClass.MEASUREMENT,
                           value_fn=lambda d: d["humidity"]),
    PlantSensorDescription(key="light", native_unit_of_measurement="µmol/(m²⋅s)",
                           state_class=SensorStateClass.MEASUREMENT, value_fn=lambda d: d["ppfd"]),
    PlantSensorDescription(key="dli", native_unit_of_measurement="mol/(m²⋅d)",
                           state_class=SensorStateClass.MEASUREMENT, value_fn=lambda d: d["dli"]),
    PlantSensorDescription(key="data_quality", device_class=SensorDeviceClass.ENUM,
                           options=["verified", "disputed", "partial", "no_species_data"],
                           entity_category=EntityCategory.DIAGNOSTIC, value_fn=lambda d: d["data_quality"]),
    PlantSensorDescription(key="radiator_heat", native_unit_of_measurement=PERCENTAGE,
                           state_class=SensorStateClass.MEASUREMENT, entity_category=EntityCategory.DIAGNOSTIC,
                           entity_registry_enabled_default=False, value_fn=lambda d: round(d["heat"] * 100)),
    PlantSensorDescription(key="vpd", device_class=SensorDeviceClass.PRESSURE,
                           native_unit_of_measurement=UnitOfPressure.KPA, state_class=SensorStateClass.MEASUREMENT,
                           entity_category=EntityCategory.DIAGNOSTIC, entity_registry_enabled_default=False,
                           value_fn=lambda d: d["vpd"]),
    PlantSensorDescription(key="drain_rate", native_unit_of_measurement="%/d",
                           state_class=SensorStateClass.MEASUREMENT, entity_category=EntityCategory.DIAGNOSTIC,
                           entity_registry_enabled_default=False, value_fn=lambda d: d["drain_pct_day"]),
    PlantSensorDescription(key="learning_factor", state_class=SensorStateClass.MEASUREMENT,
                           entity_category=EntityCategory.DIAGNOSTIC, value_fn=lambda d: d["k"]),
)


async def async_setup_entry(hass: HomeAssistant, entry: PlantBrainConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    runtime = entry.runtime_data
    async_add_entities([PlantsToWaterSensor(runtime.hub), OutdoorLightSensor(runtime.hub),
                        EstimatedHeatingPowerSensor(runtime.hub)])
    for sid, coordinator in runtime.plants.items():
        if entry.subentries[sid].subentry_type == SUBENTRY_PLANT:
            async_add_entities([(CareProfileSensor if d.key == "data_quality" else PlantSensor)(coordinator, d)
                                for d in SENSORS], config_subentry_id=sid)


class PlantSensor(PlantEntity, SensorEntity):
    entity_description: PlantSensorDescription
    # change with every update or are long: kept out of the recorder (the values have sensors of their own)
    _unrecorded_attributes = frozenset({
        "history", "room_temperature", "room_humidity", "outdoor_temperature", "forecast_max_today",
        "radiator_heat", "room_value", "direct_sun_through_window_w_m2", "today_so_far"})

    def __init__(self, coordinator: PlantCoordinator, description: PlantSensorDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        key = self.entity_description.key
        d, c = self.coordinator.data, self.coordinator
        room = c.room
        if key == "status":
            return {"tasks": d["tasks"], "environment": d["environment"], "fertilize_pause": d["fertilize_pause"],
                    "dormant": d["dormant"], "health": d["health"], "repot_unknown": d["repot_unknown"],
                    "room": d.get("room"), "placement": d["placement"], "window_direction": d["window_direction"],
                    "room_temperature": d["room_temperature"], "room_humidity": d["room_humidity"],
                    "outdoor_temperature": d["outdoor_temperature"], "forecast_max_today": d["forecast_max"],
                    "radiator_heat": d["heat"], "radiator_heat_source": d["heat_source"],
                    "light_source": d["light_source"], "pot": d["pot"], "recalibrating": d["recalibrating"],
                    "soil_check_latest": d["calibration_check"],
                    "history": c.s.get("log", [])[-10:]}
        if key in ("plant_temperature", "plant_humidity") and room is not None:
            reading = room.temperature if key == "plant_temperature" else room.humidity
            return {"room_value": d["room_temperature" if key == "plant_temperature" else "room_humidity"],
                    "room_sources": reading.sources, "room_source_origin": reading.origin,
                    "placement": d["placement"]}
        if key == "light":
            return {"source": d["light_source"], "direct_sun_through_window_w_m2": d["sun_beam_w"],
                    "room_illuminance_sources": room.illuminance.sources if room else []}
        if key == "dli":
            return {"today_so_far": d["dli_today"], "history_7d": c.s["dli_hist"]}
        if key == "learning_factor":
            return {"feedback": c.s.get("feedback", [])}
        return None


class CareProfileSensor(PlantSensor):
    """Care profile: the state says how well the values are backed, the attributes hold the care guide."""

    _unrecorded_attributes = frozenset(CARE_GUIDE_ATTRIBUTES)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        return self.coordinator.care_guide(ui_language(self.hass))


# ---------------------------------------------------------------- hub
class PlantsToWaterSensor(HubEntity, SensorEntity):
    """How many plants need water now (with the list as attribute)."""

    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: HubCoordinator) -> None:
        super().__init__(coordinator, "plants_to_water")

    def _due(self, task: str) -> list[dict[str, Any]]:
        return [{"plant": c.plant_name, "room": c.data.get("room"), "device_id": c.device_id}
                for c in self.coordinator.runtime.plants.values() if c.data and c.data["tasks"].get(task)]

    @property
    def native_value(self) -> int:
        return len(self._due("water"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"water": self._due("water"), "fertilize": self._due("fertilize"),
                "environment": self._due("environment"), "repot": self._due("repot"),
                "rotate": self._due("rotate"), "plants": len(self.coordinator.runtime.plants)}


class OutdoorLightSensor(HubEntity, SensorEntity):
    """Global horizontal irradiance used by the light model (measured or estimated).

    With an irradiance sensor (like DWD "Sun irradiance") the value is a copy of it, so this is a diagnostic
    entity, off by default: it shows which sources the light model found and uses.
    """

    _attr_device_class = SensorDeviceClass.IRRADIANCE
    _attr_native_unit_of_measurement = UnitOfIrradiance.WATTS_PER_SQUARE_METER
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False

    def __init__(self, coordinator: HubCoordinator) -> None:
        super().__init__(coordinator, "outdoor_light")

    @property
    def native_value(self) -> float:
        return round(self.coordinator.data.ghi, 1)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        snap = self.coordinator.data
        return {"sun_elevation": round(snap.elevation, 1), "sun_azimuth": round(snap.azimuth, 1),
                "cloud_coverage": round(snap.cloud * 100) if snap.cloud is not None else None,
                "outdoor_temperature": snap.temperature, "outdoor_humidity": snap.humidity,
                "forecast_max_today": snap.forecast_max, "forecast_min_today": snap.forecast_min,
                "sources": snap.sources}


class EstimatedHeatingPowerSensor(HubEntity, SensorEntity):
    """Heating power of the radiators estimated from the outdoor temperature (used where no thermostat is known).

    0 % at the heating limit temperature, 100 % at the coldest design day; 0 outside the heating period.
    """

    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: HubCoordinator) -> None:
        super().__init__(coordinator, "estimated_heating_power")

    @property
    def native_value(self) -> int:
        snap = self.coordinator.data
        return round(snap.heating * 100) if snap.heating_period else 0

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"heating_period": self.coordinator.data.heating_period}
