"""Outdoor conditions shared by all plants (global settings: weather, sun, outdoor sensors).

One snapshot every few minutes for the whole home: outdoor temperature and humidity,
sun position, global irradiance (measured, or clear sky x cloud cover), forecast
extremes, rain and the estimated heating demand. Sensors of the weather device (like
the DWD "Sun irradiance" and "Cloud coverage" sensors) are found automatically.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from typing import Any

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import TemperatureConverter

from . import solar
from .const import (
    CONF_CLOUD, CONF_HEATING_LIMIT, CONF_IRRADIANCE, CONF_OUT_HUMIDITY, CONF_OUT_TEMP, CONF_PRECIP, CONF_SUN,
    CONF_WEATHER, DEFAULT_HEATING_LIMIT, FORECAST_CACHE_MINUTES, OUTDOOR_CACHE_MINUTES,
)
from .microclimate import heating_from_outdoor

_LOGGER = logging.getLogger(__name__)
DWD_PLATFORMS = ("dwd_weather", "dwd")
CLIMATOLOGY_CLOUD = 0.65          # Central European average when nothing is known


@dataclass
class OutdoorSnapshot:
    when: datetime
    temperature: float | None = None
    humidity: float | None = None
    elevation: float = 0.0
    azimuth: float = 180.0
    doy: int = 1
    ghi: float = 0.0
    cloud: float | None = None
    forecast_max: float | None = None
    forecast_min: float | None = None
    rain_mm_h: float | None = None
    heating: float = 0.0
    heating_period: bool = False
    sources: dict[str, str | None] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out["when"] = self.when.isoformat()
        return out


@callback
def async_default_weather(hass: HomeAssistant) -> str | None:
    """DWD weather if installed, else the home weather entity, else the first one."""
    ids = sorted(hass.states.async_entity_ids("weather"))
    reg = er.async_get(hass)
    for ent_id in ids:
        if (ent := reg.async_get(ent_id)) and ent.platform in DWD_PLATFORMS:
            return ent_id
    for preferred in ("weather.home", "weather.forecast_home"):
        if preferred in ids:
            return preferred
    return ids[0] if ids else None


@callback
def async_weather_device_sensors(hass: HomeAssistant, weather_id: str | None) -> dict[str, str]:
    """Enabled sensors on the device of the weather entity: irradiance, cloud, temperature, ..."""
    reg = er.async_get(hass)
    ent = reg.async_get(weather_id) if weather_id else None
    if ent is None or ent.device_id is None:
        return {}
    found: dict[str, str] = {}
    for e in sorted(er.async_entries_for_device(reg, ent.device_id), key=lambda x: x.entity_id):
        if e.domain != "sensor" or e.disabled_by is not None:
            continue
        dc = e.device_class or e.original_device_class
        hint = f"{e.entity_id} {e.original_name or ''} {e.translation_key or ''}".casefold()
        unit = e.unit_of_measurement
        if dc == "irradiance" or (unit == "W/m²" and any(h in hint for h in ("irradiance", "radiation", "strahlung"))):
            found.setdefault(CONF_IRRADIANCE, e.entity_id)
        elif unit == "%" and any(h in hint for h in ("cloud", "wolke")):
            found.setdefault(CONF_CLOUD, e.entity_id)
        elif dc == "temperature" and not any(h in hint for h in ("dew", "feel", "apparent", "taupunkt")):
            found.setdefault(CONF_OUT_TEMP, e.entity_id)
        elif dc == "humidity" and "absolute" not in hint:
            found.setdefault(CONF_OUT_HUMIDITY, e.entity_id)
        elif dc in ("precipitation_intensity", "precipitation") and not any(
                h in hint for h in ("probab", "duration", "wahrscheinlich", "dauer")):
            found.setdefault(CONF_PRECIP, e.entity_id)
    return found


class OutdoorContext:
    """Cached outdoor snapshot for all plants."""

    def __init__(self, hass: HomeAssistant, options: dict[str, Any]) -> None:
        self.hass = hass
        self.options = options
        self.need_rain = False
        self._snapshot: OutdoorSnapshot | None = None
        self._lock = asyncio.Lock()
        self._fc_daily: tuple[datetime, list[dict[str, Any]]] | None = None
        self._fc_hourly: tuple[datetime, list[dict[str, Any]]] | None = None

    @property
    def snapshot(self) -> OutdoorSnapshot | None:
        return self._snapshot

    @property
    def weather_entity(self) -> str | None:
        return self.options.get(CONF_WEATHER) or async_default_weather(self.hass)

    def sensor(self, key: str) -> str | None:
        """Chosen sensor, else the matching sensor of the weather device."""
        return self.options.get(key) or async_weather_device_sensors(self.hass, self.weather_entity).get(key)

    def configured_entities(self) -> dict[str, str]:
        """Entities the user chose explicitly (checked for existence)."""
        return {k: v for k in (CONF_WEATHER, CONF_SUN, CONF_OUT_TEMP, CONF_OUT_HUMIDITY, CONF_IRRADIANCE,
                               CONF_CLOUD, CONF_PRECIP) if (v := self.options.get(k))}

    # ---------------------------------------------------------------- readers
    def _num(self, entity_id: str | None) -> tuple[float | None, str | None]:
        st = self.hass.states.get(entity_id) if entity_id else None
        if st is None or st.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return None, None
        try:
            return float(st.state), st.attributes.get("unit_of_measurement")
        except ValueError:
            return None, None

    def _temperature(self, weather: Any) -> tuple[float | None, str | None]:
        ent = self.sensor(CONF_OUT_TEMP)
        val, unit = self._num(ent)
        if val is not None:
            return (TemperatureConverter.convert(val, unit, "°C") if unit in ("°F", "K") else val), ent
        if weather is not None and (t := weather.attributes.get("temperature")) is not None:
            unit = weather.attributes.get("temperature_unit")
            t = float(t)
            return (TemperatureConverter.convert(t, unit, "°C") if unit in ("°F", "K") else t), weather.entity_id
        return None, None

    def _humidity(self, weather: Any) -> tuple[float | None, str | None]:
        ent = self.sensor(CONF_OUT_HUMIDITY)
        val, _ = self._num(ent)
        if val is not None:
            return val, ent
        if weather is not None and (h := weather.attributes.get("humidity")) is not None:
            return float(h), weather.entity_id
        return None, None

    def _sun(self, now: datetime) -> tuple[float, float, str]:
        ent = self.options.get(CONF_SUN) or ("sun.sun" if self.hass.states.get("sun.sun") else None)
        st = self.hass.states.get(ent) if ent else None
        if st is not None:
            try:
                return float(st.attributes["elevation"]), float(st.attributes["azimuth"]), ent
            except (KeyError, TypeError, ValueError):
                pass
        el, az = solar.sun_position(now, self.hass.config.latitude, self.hass.config.longitude)
        return el, az, "computed"

    async def _forecast(self, kind: str) -> list[dict[str, Any]]:
        weather = self.weather_entity
        if not weather:
            return []
        cache = self._fc_daily if kind == "daily" else self._fc_hourly
        now = dt_util.utcnow()
        if cache and now - cache[0] < timedelta(minutes=FORECAST_CACHE_MINUTES):
            return cache[1]
        items: list[dict[str, Any]] = []
        try:
            resp = await self.hass.services.async_call(
                "weather", "get_forecasts", {"entity_id": weather, "type": kind},
                blocking=True, return_response=True)
            items = list(((resp or {}).get(weather) or {}).get("forecast") or [])
        except (HomeAssistantError, ValueError, TypeError, AttributeError) as err:
            _LOGGER.debug("%s forecast of %s not available: %s", kind, weather, err)
        if kind == "daily":
            self._fc_daily = (now, items)
        else:
            self._fc_hourly = (now, items)
        return items

    def _current_hour(self, items: list[dict[str, Any]], now: datetime) -> dict[str, Any] | None:
        for item in items:
            start = dt_util.parse_datetime(str(item.get("datetime", "")))
            if start is not None and start <= now < start + timedelta(hours=1):
                return item
        return items[0] if items else None

    # ---------------------------------------------------------------- snapshot
    async def async_snapshot(self, force: bool = False) -> OutdoorSnapshot:
        async with self._lock:
            now = dt_util.utcnow()
            if (not force and self._snapshot
                    and now - self._snapshot.when < timedelta(minutes=OUTDOOR_CACHE_MINUTES)):
                return self._snapshot
            self._snapshot = await self._build(now)
            return self._snapshot

    async def _build(self, now: datetime) -> OutdoorSnapshot:
        weather_id = self.weather_entity
        weather = self.hass.states.get(weather_id) if weather_id else None
        if weather is not None and weather.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            weather = None
        snap = OutdoorSnapshot(when=now, doy=now.timetuple().tm_yday)
        snap.sources["weather"] = weather_id if weather is not None else None
        snap.temperature, snap.sources["temperature"] = self._temperature(weather)
        snap.humidity, snap.sources["humidity"] = self._humidity(weather)
        snap.elevation, snap.azimuth, snap.sources["sun"] = self._sun(now)

        # global irradiance: measured > cloud cover (sensor, weather, forecast, condition) > climatology
        hourly: list[dict[str, Any]] | None = None
        irr_ent = self.sensor(CONF_IRRADIANCE)
        irr, _ = self._num(irr_ent)
        cloud_ent = self.sensor(CONF_CLOUD)
        cloud, _ = self._num(cloud_ent)
        if cloud is not None:
            snap.cloud, snap.sources["cloud"] = cloud / 100, cloud_ent
        elif weather is not None and weather.attributes.get("cloud_coverage") is not None:
            snap.cloud, snap.sources["cloud"] = float(weather.attributes["cloud_coverage"]) / 100, weather_id
        elif weather is not None and irr is None:
            hourly = await self._forecast("hourly")
            hour = self._current_hour(hourly, now)
            if hour and hour.get("cloud_coverage") is not None:
                snap.cloud, snap.sources["cloud"] = float(hour["cloud_coverage"]) / 100, "forecast"
            elif (c := solar.cloud_from_condition(weather.state)) is not None:
                snap.cloud, snap.sources["cloud"] = c, "condition"
        if irr is not None:
            snap.ghi, snap.sources["irradiance"] = max(0.0, irr), irr_ent
        elif snap.elevation > 0:
            cloud_frac = snap.cloud if snap.cloud is not None else CLIMATOLOGY_CLOUD
            snap.ghi = solar.ghi_from_cloud(snap.elevation, cloud_frac)
            snap.sources["irradiance"] = "clear_sky_x_cloud" if snap.cloud is not None else "clear_sky_x_average"
        else:
            snap.ghi, snap.sources["irradiance"] = 0.0, "night"

        # forecast extremes (heat warning, frost for outdoor plants, heating period)
        daily = await self._forecast("daily") if weather is not None else []
        if daily:
            today = daily[0]
            snap.forecast_max = _float(today.get("temperature"))
            snap.forecast_min = _float(today.get("templow"))
            unit = weather.attributes.get("temperature_unit") if weather else None
            if unit in ("°F", "K"):
                snap.forecast_max = _conv(snap.forecast_max, unit)
                snap.forecast_min = _conv(snap.forecast_min, unit)

        # rain (only needed for plants outside in the rain)
        if self.need_rain:
            rain_ent = self.sensor(CONF_PRECIP)
            rain, _ = self._num(rain_ent)
            if rain is not None:
                snap.rain_mm_h, snap.sources["rain"] = max(0.0, rain), rain_ent
            elif weather is not None:
                hourly = hourly if hourly is not None else await self._forecast("hourly")
                hour = self._current_hour(hourly, now)
                if hour and hour.get("precipitation") is not None:
                    prob = _float(hour.get("precipitation_probability"))
                    snap.rain_mm_h = float(hour["precipitation"]) * (prob / 100 if prob is not None else 1.0)
                    snap.sources["rain"] = "forecast"

        limit = float(self.options.get(CONF_HEATING_LIMIT, DEFAULT_HEATING_LIMIT))
        snap.heating = heating_from_outdoor(snap.temperature, limit)
        day_mean = ((snap.forecast_max + snap.forecast_min) / 2
                    if snap.forecast_max is not None and snap.forecast_min is not None else snap.temperature)
        snap.heating_period = day_mean is not None and day_mean < limit
        return snap


def _float(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _conv(value: float | None, unit: str) -> float | None:
    return TemperatureConverter.convert(value, unit, "°C") if value is not None else None
