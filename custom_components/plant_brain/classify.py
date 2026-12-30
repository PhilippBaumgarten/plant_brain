"""Which devices may tell the climate of a room (pure Python, unit-testable).

Many devices report a temperature, but only some measure the room. A door or window
contact measures its own battery corner on a cold frame; a smart plug measures its
chip. PlantBrain classifies each device by the entities it has:

    thermostat      has a climate entity (Tado, radiator valves)          -> used
    contact         door/window/opening contact                           -> never used for climate
    actuator        switch, light, cover, power metering ...              -> never used for climate
    multisensor     motion/occupancy/presence + temperature/humidity/lux  -> used
    climate_sensor  only climate/air quality/battery readings             -> used
    other           everything else (NAS, phone, router ...)               -> not used by default

Only primary entities count (diagnostic and config entities are ignored). The window
state of contacts is still used for the cold draft warning.
"""
from __future__ import annotations

from dataclasses import dataclass
from statistics import median

SOURCE_CLASSES = ["multisensor", "thermostat", "climate_sensor", "contact", "actuator", "other"]
DEFAULT_SOURCE_CLASSES = ["multisensor", "thermostat", "climate_sensor"]
CONTACT_CLASSES = frozenset({"door", "window", "opening", "garage_door"})
MOTION_CLASSES = frozenset({"motion", "occupancy", "presence"})
ROOM_VALUE_CLASSES = frozenset({"temperature", "humidity", "illuminance"})
ACTUATOR_DOMAINS = frozenset({
    "light", "switch", "fan", "cover", "media_player", "vacuum", "lock", "valve", "siren", "humidifier",
    "water_heater", "lawn_mower", "remote", "camera", "alarm_control_panel", "device_tracker",
})
POWER_CLASSES = frozenset({"power", "energy", "current", "apparent_power", "reactive_power", "power_factor"})
CLIMATE_SENSOR_CLASSES = frozenset({
    None, "temperature", "humidity", "illuminance", "pressure", "atmospheric_pressure", "carbon_dioxide",
    "carbon_monoxide", "volatile_organic_compounds", "volatile_organic_compounds_parts", "pm1", "pm25",
    "pm10", "aqi", "nitrogen_dioxide", "ozone", "battery", "signal_strength", "voltage", "moisture",
    "conductivity",
})
CLIMATE_SENSOR_BINARY = frozenset({None, "battery", "problem", "connectivity", "tamper", "moisture"})
PASSIVE_DOMAINS = frozenset({"button", "event", "update", "number", "select", "text"})
# weight of a source in the room average (a valve sits right at the radiator)
TEMPERATURE_WEIGHT = {"thermostat": 0.5}
MAX_DEVIATION = {"temperature": 3.0, "humidity": 15.0, "illuminance": float("inf")}


@dataclass(frozen=True)
class EntityInfo:
    entity_id: str
    domain: str
    device_class: str | None = None
    entity_category: str | None = None


def classify_device(entities: list[EntityInfo]) -> str:
    """Class of a device from its (enabled) entities."""
    primary = [e for e in entities if e.entity_category is None]
    if any(e.domain == "climate" for e in primary):
        return "thermostat"
    if any(e.domain == "binary_sensor" and e.device_class in CONTACT_CLASSES for e in primary):
        return "contact"
    if any(e.domain in ACTUATOR_DOMAINS for e in primary) or any(
            e.domain == "sensor" and e.device_class in POWER_CLASSES for e in primary):
        return "actuator"
    has_room_value = any(e.domain == "sensor" and e.device_class in ROOM_VALUE_CLASSES for e in primary)
    if not has_room_value:
        return "other"
    if any(e.domain == "binary_sensor" and e.device_class in MOTION_CLASSES for e in primary):
        return "multisensor"
    if all((e.domain == "sensor" and e.device_class in CLIMATE_SENSOR_CLASSES)
           or (e.domain == "binary_sensor" and e.device_class in CLIMATE_SENSOR_BINARY)
           or e.domain in PASSIVE_DOMAINS for e in primary):
        return "climate_sensor"
    return "other"


def weight(kind: str, source_class: str) -> float:
    return TEMPERATURE_WEIGHT.get(source_class, 1.0) if kind == "temperature" else 1.0


def combine(values: list[tuple[float, float]], max_deviation: float) -> float | None:
    """Weighted mean of (value, weight); with 3+ values, outliers far from the median are dropped."""
    if not values:
        return None
    kept = values
    if len(values) >= 3:
        mid = median(v for v, _ in values)
        kept = [(v, w) for v, w in values if abs(v - mid) <= max_deviation] or values
    total = sum(w for _, w in kept)
    return sum(v * w for v, w in kept) / total if total > 0 else None


def is_window_contact(device_class: str | None, name_hint: str) -> bool:
    """window/opening contacts; door contacts only when named like a window (Zigbee2MQTT default class)."""
    if device_class in ("window", "opening"):
        return True
    hint = name_hint.casefold()
    return device_class == "door" and any(w in hint for w in ("window", "fenster", "terrasse", "balkon"))
