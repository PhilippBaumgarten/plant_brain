"""Sun and daylight model (pure Python, no Home Assistant imports, unit-testable).

Turns the sun position and the weather into the light that falls through a window
of a given direction onto a plant:

    sun position (sun integration, or computed here)  ->  elevation, azimuth
    irradiance sensor (W/m², like DWD "Sun irradiance") or clear sky x cloud cover
        -> global horizontal irradiance (GHI)
    Erbs split -> direct (DNI) + diffuse (DHI)
    vertical window of azimuth A: beam x cos(incidence) x glass angle loss + DHI/2 + ground reflection
    x glass transmission x light factor of the spot -> PPFD (µmol/m²/s) at the plant

All coefficients are textbook start values (Haurwitz clear sky, Kasten-Czeplak cloud
model, Erbs diffuse fraction, ASHRAE incidence angle modifier).
"""
from __future__ import annotations

import math
from datetime import datetime

SOLAR_CONSTANT = 1361.0          # W/m²
GROUND_ALBEDO = 0.2
SW_TO_PPFD = 2.0                 # µmol/m²/s per W/m² of global (shortwave) radiation
IAM_B0 = 0.05                    # ASHRAE incidence angle modifier of glazing
DIRECTION_AZIMUTH: dict[str, float] = {
    "north": 0.0, "northeast": 45.0, "east": 90.0, "southeast": 135.0,
    "south": 180.0, "southwest": 225.0, "west": 270.0, "northwest": 315.0,
}
# weather condition -> cloud fraction (used only when no cloud coverage value exists)
CONDITION_CLOUD: dict[str, float] = {
    "sunny": 0.05, "clear-night": 0.05, "windy": 0.3, "partlycloudy": 0.5, "windy-variant": 0.6,
    "exceptional": 0.6, "cloudy": 0.95, "fog": 1.0, "rainy": 0.95, "pouring": 1.0, "snowy": 1.0,
    "snowy-rainy": 1.0, "hail": 1.0, "lightning": 0.9, "lightning-rainy": 1.0,
}


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def sun_position(when_utc: datetime, latitude: float, longitude: float) -> tuple[float, float]:
    """(elevation, azimuth) in degrees; azimuth clockwise from north. NOAA approximation (~0.5°)."""
    doy = when_utc.timetuple().tm_yday
    hour = when_utc.hour + when_utc.minute / 60 + when_utc.second / 3600
    g = 2 * math.pi / 365 * (doy - 1 + (hour - 12) / 24)
    eqtime = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                       - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
            + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    true_solar_min = hour * 60 + eqtime + 4 * longitude
    hour_angle = math.radians(true_solar_min / 4 - 180)
    lat = math.radians(latitude)
    cos_zen = math.sin(lat) * math.sin(decl) + math.cos(lat) * math.cos(decl) * math.cos(hour_angle)
    zenith = math.acos(_clamp(cos_zen, -1.0, 1.0))
    azimuth = math.degrees(math.atan2(
        math.sin(hour_angle), math.cos(hour_angle) * math.sin(lat) - math.tan(decl) * math.cos(lat))) + 180
    return 90 - math.degrees(zenith), azimuth % 360


def extraterrestrial(doy: int) -> float:
    return SOLAR_CONSTANT * (1 + 0.033 * math.cos(2 * math.pi * doy / 365))


def clear_sky_ghi(elevation: float) -> float:
    """Haurwitz clear-sky global horizontal irradiance (W/m²)."""
    if elevation <= 0:
        return 0.0
    s = math.sin(math.radians(elevation))
    return 1098 * s * math.exp(-0.057 / s)


def ghi_from_cloud(elevation: float, cloud_fraction: float) -> float:
    """Kasten-Czeplak: GHI = clear sky x (1 - 0.75 x cloud^3.4)."""
    return clear_sky_ghi(elevation) * (1 - 0.75 * _clamp(cloud_fraction, 0, 1) ** 3.4)


def split_erbs(ghi: float, elevation: float, doy: int) -> tuple[float, float]:
    """(DNI, DHI) from GHI with the Erbs diffuse fraction."""
    if ghi <= 0 or elevation <= 0:
        return 0.0, 0.0
    s = max(math.sin(math.radians(elevation)), 0.035)    # below ~2° the split is meaningless
    kt = _clamp(ghi / (extraterrestrial(doy) * s), 0, 1.2)
    if kt <= 0.22:
        kd = 1 - 0.09 * kt
    elif kt <= 0.80:
        kd = 0.9511 - 0.1604 * kt + 4.388 * kt**2 - 16.638 * kt**3 + 12.336 * kt**4
    else:
        kd = 0.165
    dhi = ghi * _clamp(kd, 0, 1)
    return max(0.0, (ghi - dhi) / s), dhi


def window_irradiance(ghi: float, elevation: float, azimuth: float, window_azimuth: float, doy: int,
                      ) -> tuple[float, float]:
    """(total, beam) shortwave irradiance in W/m² on the outside of a vertical window."""
    if ghi <= 0 or elevation <= 0:
        return 0.0, 0.0
    dni, dhi = split_erbs(ghi, elevation, doy)
    cos_inc = math.cos(math.radians(elevation)) * math.cos(math.radians(azimuth - window_azimuth))
    beam = 0.0
    if cos_inc > 0.02:
        iam = _clamp(1 - IAM_B0 * (1 / cos_inc - 1), 0, 1)      # more reflection at grazing angles
        beam = dni * cos_inc * iam
    return beam + dhi * 0.5 + ghi * GROUND_ALBEDO * 0.5, beam


def plant_ppfd(*, ghi: float, elevation: float, azimuth: float, doy: int, window_direction: str | None,
               transmission: float, light_factor: float, outdoor: bool = False) -> tuple[float, float]:
    """(PPFD at the plant in µmol/m²/s, transmitted beam W/m² for the sun heating of a sill).

    outdoor: no glass, horizontal exposure. window_direction None/"none": no window model.
    """
    if outdoor:
        return max(0.0, ghi) * SW_TO_PPFD * light_factor, 0.0
    if not window_direction or window_direction not in DIRECTION_AZIMUTH:
        return 0.0, 0.0
    total, beam = window_irradiance(ghi, elevation, azimuth, DIRECTION_AZIMUTH[window_direction], doy)
    return total * transmission * SW_TO_PPFD * light_factor, beam * transmission


def cloud_from_condition(condition: str | None) -> float | None:
    return CONDITION_CLOUD.get(condition or "")
