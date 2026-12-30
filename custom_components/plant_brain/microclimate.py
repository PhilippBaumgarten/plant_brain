"""Microclimate at the plant (pure Python, unit-testable).

The room sensors measure the room. A plant on a windowsill above a radiator lives in
another climate: while the radiator heats, warm air rises past it. The water content
of that air is the same as in the room, so its relative humidity drops steeply, the
vapour pressure deficit rises and the pot is warmed from below. A windowsill without
a radiator is cooler than the room on cold days (cold glass) and warmer in direct sun.

    local temperature = room - glass coupling x (room - outdoor)       cold glass
                        + sun heating x transmitted direct sun (W/m²)  sun on the sill
                        + radiator offset x heat load (0..1)           only above a radiator
    local humidity    = same absolute humidity as the room, at the local temperature

The heat load comes from the radiator thermostat (heating power %, or heating/idle)
and is smoothed, because a radiator stays warm after the valve closes. Without a
thermostat it is estimated from the outdoor temperature (heating limit temperature).
All coefficients are start values; the learning factor k calibrates the watering model.
"""
from __future__ import annotations

import math

from .model import clamp, svp_kpa

PLACEMENTS = ["room", "near_window", "windowsill", "windowsill_radiator", "outdoor_sheltered",
              "outdoor_exposed"]
WINDOW_PLACEMENTS = frozenset({"near_window", "windowsill", "windowsill_radiator"})
OUTDOOR_PLACEMENTS = frozenset({"outdoor_sheltered", "outdoor_exposed"})
DEFAULT_LIGHT_FACTOR = {"room": 1.0, "near_window": 0.5, "windowsill": 1.0, "windowsill_radiator": 1.0,
                        "outdoor_sheltered": 0.5, "outdoor_exposed": 1.0}
GLASS_COUPLING = {"near_window": 0.03, "windowsill": 0.07, "windowsill_radiator": 0.07}
SUN_HEAT_K_PER_W = {"near_window": 0.002, "windowsill": 0.005, "windowsill_radiator": 0.005}
RADIATOR_OFFSET_K = 6.0          # air above a fully heating radiator, at pot height
RADIATOR_DRAIN_BOOST = 0.25      # +25 % drying at full heat load: the sill warms the pot
HEAT_TAU_H = 0.5                 # radiator cools down within about an hour
HEATING_LIMIT_C = 15.0           # German "Heizgrenztemperatur"
DESIGN_OUTDOOR_C = -12.0         # coldest design day: full heat load
RAIN_PCT_PER_MM_14CM = 5.0       # 1 mm rain into a 14 cm pot ~ 5 % of its plant-available water


def heating_from_outdoor(t_out: float | None, heating_limit: float = HEATING_LIMIT_C,
                         design: float = DESIGN_OUTDOOR_C) -> float:
    """Estimated heat load 0..1 when no thermostat is known."""
    if t_out is None:
        return 0.0
    return clamp((heating_limit - t_out) / (heating_limit - design), 0.0, 1.0)


def smooth(previous: float | None, target: float, dt_h: float, tau_h: float = HEAT_TAU_H) -> float:
    """First-order lag (radiator warms up and cools down with a delay)."""
    if previous is None:
        return target
    a = 1 - math.exp(-max(dt_h, 0.0) / tau_h)
    return previous + (target - previous) * a


def rh_at(t_from: float, rh_from: float, t_to: float) -> float:
    """Relative humidity of the same air (same water content) at another temperature."""
    return clamp(rh_from * svp_kpa(t_from) / svp_kpa(t_to), 1.0, 100.0)


def local_climate(placement: str, t_room: float | None, rh_room: float | None, t_out: float | None,
                  heat: float, radiator_offset_k: float = RADIATOR_OFFSET_K,
                  sun_beam_w: float = 0.0) -> tuple[float | None, float | None]:
    """(temperature, relative humidity) at the plant for indoor placements."""
    if t_room is None:
        return None, rh_room
    t = t_room
    if t_out is not None and t_out < t_room:
        t -= GLASS_COUPLING.get(placement, 0.0) * (t_room - t_out)
    t += SUN_HEAT_K_PER_W.get(placement, 0.0) * max(sun_beam_w, 0.0)
    if placement == "windowsill_radiator":
        t += radiator_offset_k * clamp(heat, 0.0, 1.0)
    rh = rh_at(t_room, rh_room, t) if rh_room is not None else None
    return round(t, 2), (round(rh, 1) if rh is not None else None)


def drain_boost(placement: str, heat: float) -> float:
    """Extra drying of a pot standing on a warm sill above the radiator."""
    return 1 + RADIATOR_DRAIN_BOOST * clamp(heat, 0.0, 1.0) if placement == "windowsill_radiator" else 1.0


def rain_refill_pct(rain_mm: float, pot_cm: float) -> float:
    """Rain caught by the pot opening, as % of the plant-available water (area/volume ~ 1/d)."""
    return max(0.0, rain_mm) * RAIN_PCT_PER_MM_14CM * 14.0 / max(pot_cm, 4.0)
