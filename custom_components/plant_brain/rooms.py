"""Room climate: which entities describe a room, and what they read now.

Order per value (temperature, humidity, light, window contacts, heating):
  1. a sensor standing at the plant (plant settings, optional)
  2. the room settings of the plant's area (sub-entry "room", set once per room)
  3. automatic detection in that area by device class (see classify.py)

Moving a plant = changing the area of its device; steps 2 and 3 then follow the new room.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util.unit_conversion import TemperatureConverter

from .classify import (
    MAX_DEVIATION, EntityInfo, classify_device, combine, is_window_contact, weight,
)
from .const import (
    CONF_ROOM_HEATING, CONF_ROOM_HUMIDITY, CONF_ROOM_LUX, CONF_ROOM_TEMP, CONF_ROOM_WINDOWS, DOMAIN,
)

KIND_KEY = {"temperature": CONF_ROOM_TEMP, "humidity": CONF_ROOM_HUMIDITY, "illuminance": CONF_ROOM_LUX}
CLIMATE_ATTR = {"temperature": "current_temperature", "humidity": "current_humidity"}
HEATING_HINTS = ("heating", "valve", "demand", "heizleistung", "ventil")
HEATING_ACTIONS = {"heating", "preheating"}


@dataclass
class Reading:
    value: float | None = None
    sources: list[str] = field(default_factory=list)
    origin: str = "none"          # plant | room_settings | auto | none


@dataclass
class RoomReadings:
    temperature: Reading
    humidity: Reading
    illuminance: Reading
    window_open: bool
    windows: list[str]
    heat: float | None
    heat_sources: list[str]
    origin: str


def _info(ent: er.RegistryEntry) -> EntityInfo:
    return EntityInfo(ent.entity_id, ent.domain, ent.device_class or ent.original_device_class,
                      str(ent.entity_category) if ent.entity_category else None)


@callback
def async_source_class(hass: HomeAssistant, entity_id: str) -> str:
    """Class of the device behind an entity (thermostat values are weighted lower)."""
    ent_reg = er.async_get(hass)
    ent = ent_reg.async_get(entity_id)
    if ent is None:
        return "climate" if entity_id.startswith("climate.") else "other"
    if ent.device_id is None:
        return "climate_sensor"
    return classify_device([_info(e) for e in er.async_entries_for_device(ent_reg, ent.device_id)
                            if e.disabled_by is None])


@callback
def async_detect_room(hass: HomeAssistant, area_id: str | None, allowed: list[str]) -> dict[str, Any]:
    """Automatic detection: {room key: [entity ids]}, plus 'devices' {device name: class} for transparency."""
    found: dict[str, list[str]] = {key: [] for key in (CONF_ROOM_TEMP, CONF_ROOM_HUMIDITY, CONF_ROOM_LUX,
                                                         CONF_ROOM_WINDOWS, CONF_ROOM_HEATING)}
    devices: dict[str, str] = {}
    if not area_id:
        return {**found, "devices": devices}
    ent_reg, dev_reg = er.async_get(hass), dr.async_get(hass)
    by_device: dict[str | None, list[er.RegistryEntry]] = {}
    for ent in list(ent_reg.entities.values()):
        if ent.disabled_by is not None or ent.platform == DOMAIN:
            continue
        device = dev_reg.async_get(ent.device_id) if ent.device_id else None
        area = ent.area_id or (device.area_id if device else None)
        if area == area_id:
            by_device.setdefault(ent.device_id, []).append(ent)
    for device_id, in_area in by_device.items():
        if device_id is None:
            kind = "climate_sensor"
            all_entities = in_area
        else:
            all_entities = [e for e in er.async_entries_for_device(ent_reg, device_id) if e.disabled_by is None]
            kind = classify_device([_info(e) for e in all_entities])
            device = dev_reg.async_get(device_id)
            devices[(device.name_by_user or device.name or device_id) if device else device_id] = kind
        for ent in in_area:
            info = _info(ent)
            hint = f"{ent.entity_id} {ent.original_name or ''} {ent.translation_key or ''}"
            if ent.domain == "binary_sensor" and is_window_contact(info.device_class, hint):
                found[CONF_ROOM_WINDOWS].append(ent.entity_id)      # contacts: state yes, temperature no
            if kind not in allowed or info.entity_category is not None:
                continue
            if ent.domain == "sensor" and info.device_class in KIND_KEY:
                found[KIND_KEY[info.device_class]].append(ent.entity_id)
            if kind == "thermostat":
                if ent.domain == "climate":
                    found[CONF_ROOM_HEATING].append(ent.entity_id)
                elif (ent.domain == "sensor" and ent.unit_of_measurement == "%" and info.device_class is None
                      and any(h in hint.casefold() for h in HEATING_HINTS)):
                    found[CONF_ROOM_HEATING].append(ent.entity_id)
        if kind == "thermostat" and "thermostat" in allowed:
            # a thermostat without own temperature/humidity entities: use its climate entity
            climates = [e.entity_id for e in all_entities if e.domain == "climate" and e in in_area]
            for kind_name in ("temperature", "humidity"):
                key = KIND_KEY[kind_name]
                if climates and not any(e.entity_id in found[key] for e in all_entities):
                    found[key].extend(climates)
    return {**{k: sorted(set(v)) for k, v in found.items()}, "devices": devices}


class RoomReader:
    """Reads room values; remembers unavailable sources to log only changes."""

    def __init__(self, hass: HomeAssistant, logger: Any, label: str) -> None:
        self.hass = hass
        self._log = logger
        self._label = label
        self.unavailable: set[str] = set()

    def _mark(self, entity_id: str, unavailable: bool) -> None:
        if unavailable and entity_id not in self.unavailable:
            self.unavailable.add(entity_id)
            self._log.info("%s: source %s is unavailable, using the last known model", self._label, entity_id)
        elif not unavailable and entity_id in self.unavailable:
            self.unavailable.discard(entity_id)
            self._log.info("%s: source %s is back", self._label, entity_id)

    def value(self, entity_id: str, kind: str) -> float | None:
        st = self.hass.states.get(entity_id)
        if st is None or st.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            self._mark(entity_id, True)
            return None
        self._mark(entity_id, False)
        if entity_id.startswith("climate."):
            raw = st.attributes.get(CLIMATE_ATTR.get(kind, ""))
            unit = self.hass.config.units.temperature_unit if kind == "temperature" else None
        else:
            raw, unit = st.state, st.attributes.get("unit_of_measurement")
        try:
            val = float(raw)
        except (TypeError, ValueError):
            return None
        if kind == "temperature" and unit in ("°F", "K"):
            val = TemperatureConverter.convert(val, unit, "°C")
        return val

    def combined(self, entity_ids: list[str], kind: str) -> float | None:
        values = [(v, weight(kind, async_source_class(self.hass, e)))
                  for e in entity_ids if (v := self.value(e, kind)) is not None]
        return combine(values, MAX_DEVIATION[kind])

    def heat(self, entity_ids: list[str]) -> float | None:
        """Heat load 0..1 of the room radiator(s): heating power % first, else heating/idle."""
        percent: list[float] = []
        onoff: list[float] = []
        for ent in entity_ids:
            st = self.hass.states.get(ent)
            if st is None or st.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                self._mark(ent, True)
                continue
            self._mark(ent, False)
            if ent.startswith("climate."):
                action = st.attributes.get("hvac_action")
                if action is not None:
                    onoff.append(1.0 if action in HEATING_ACTIONS else 0.0)
                elif st.state == "off":
                    onoff.append(0.0)
                else:
                    cur, target = st.attributes.get("current_temperature"), st.attributes.get("temperature")
                    try:
                        onoff.append(1.0 if float(cur) < float(target) - 0.3 else 0.0)
                    except (TypeError, ValueError):
                        continue
            elif ent.startswith("binary_sensor."):
                onoff.append(1.0 if st.state == STATE_ON else 0.0)
            else:
                try:
                    percent.append(max(0.0, min(100.0, float(st.state))) / 100)
                except ValueError:
                    continue
        values = percent or onoff
        return sum(values) / len(values) if values else None

    def any_on(self, entity_ids: list[str]) -> bool:
        return any((st := self.hass.states.get(e)) is not None and st.state == STATE_ON for e in entity_ids)

    def read(self, room_cfg: dict[str, Any] | None, auto: dict[str, Any],
             plant: dict[str, str | None]) -> RoomReadings:
        """plant: {temperature/humidity/illuminance: entity at the plant or None}."""
        origin = "room_settings" if room_cfg else "auto"
        readings: dict[str, Reading] = {}
        for kind, key in KIND_KEY.items():
            if plant.get(kind):
                ids, src = [plant[kind]], "plant"
            elif room_cfg and room_cfg.get(key):
                ids, src = list(room_cfg[key]), "room_settings"
            else:
                ids, src = list(auto.get(key, [])), "auto"
            value = self.combined(ids, kind) if ids else None
            readings[kind] = Reading(value, ids, src if ids else "none")
        windows = list((room_cfg or {}).get(CONF_ROOM_WINDOWS) or auto.get(CONF_ROOM_WINDOWS, []))
        heating = list((room_cfg or {}).get(CONF_ROOM_HEATING) or auto.get(CONF_ROOM_HEATING, []))
        return RoomReadings(readings["temperature"], readings["humidity"], readings["illuminance"],
                            self.any_on(windows), windows, self.heat(heating) if heating else None, heating,
                            origin)
