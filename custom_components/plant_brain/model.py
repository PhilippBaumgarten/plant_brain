"""Pure-Python plant model (no Home Assistant imports, unit-testable).

All coefficients are START VALUES. The per-plant learning factor k calibrates
the model through user feedback (soil still wet / still moist / dry / dried out).
"""
from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class WateringGroup:
    key: str
    threshold_pct: float      # water when estimated moisture <= threshold
    base_drain_pct_day: float  # drain at reference conditions


GROUPS: dict[str, WateringGroup] = {
    "moist": WateringGroup("moist", 60, 12),
    "topdry": WateringGroup("topdry", 40, 9),
    "mostlydry": WateringGroup("mostlydry", 25, 6),
    "succulent": WateringGroup("succulent", 10, 3),
    "orchid_bark": WateringGroup("orchid_bark", 20, 8),
}

MATERIAL_FACTOR = {
    "plastic": 1.0,
    "glazed_ceramic": 1.0,
    "glass": 0.9,
    "terracotta": 1.3,
    "self_watering": 0.5,
}

REF_POT_CM = 14.0
REF_VPD_KPA = 0.8
REF_DLI = 6.0          # mol/m²/d, typical bright indoor spot
LUX_TO_PPFD = 0.0185   # daylight approximation µmol/m²/s per lux
K_MIN, K_MAX = 0.25, 4.0
LEARN_ALPHA = 0.35
LEARN_ALPHA_RECALIBRATE = 0.6   # faster learning right after a move or repotting


def clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def svp_kpa(temp_c: float) -> float:
    """Saturation vapour pressure (Tetens)."""
    return 0.6108 * math.exp(17.27 * temp_c / (temp_c + 237.3))


def vpd_kpa(temp_c: float, rh: float) -> float:
    return max(0.0, svp_kpa(temp_c) * (1 - clamp(rh, 0, 100) / 100))


def ppfd_from_lux(lux: float) -> float:
    return max(0.0, lux) * LUX_TO_PPFD


def drain_pct_per_hour(
    group: str,
    k: float,
    vpd: float | None,
    dli_avg: float | None,
    pot_cm: float,
    material: str,
    dormant: bool,
    species_factor: float = 1.0,
    extra_factor: float = 1.0,
) -> float:
    g = GROUPS[group]
    f_vpd = clamp((vpd / REF_VPD_KPA) ** 0.5, 0.4, 2.2) if vpd is not None else 1.0
    f_light = clamp((dli_avg / REF_DLI) ** 0.25, 0.6, 1.6) if dli_avg else 1.0
    f_pot = clamp((REF_POT_CM / max(pot_cm, 4.0)) ** 0.5, 0.5, 1.8)
    f_mat = MATERIAL_FACTOR.get(material, 1.0)
    f_dorm = 0.75 if dormant else 1.0
    return (g.base_drain_pct_day / 24 * k * species_factor * f_vpd * f_light * f_pot * f_mat * f_dorm
            * extra_factor)


def observed_level(group: str, soil_state: str) -> float:
    """Translate the user's check at the depth of the watering group into a moisture estimate.

    dry is the watering threshold; still moist waits about two days (check again in one or two days),
    still wet much longer; dried out is past the threshold.
    """
    t = GROUPS[group].threshold_pct
    return {
        "wet": min(95.0, t + 40),
        "still_moist": min(90.0, t + 15),
        "dry": t,
        "bone_dry": max(0.0, t - 20),
    }[soil_state]


def learn_k(k: float, predicted: float, observed: float, alpha: float = LEARN_ALPHA) -> float:
    """Adjust k so predicted consumption converges to the observed one."""
    used_pred = 100 - predicted
    used_obs = 100 - observed
    if used_pred < 5:
        return k
    ratio = clamp(used_obs / used_pred, 0.33, 3.0)
    return clamp(k * ((1 - alpha) + alpha * ratio), K_MIN, K_MAX)


def k_after_repot(k: float) -> float:
    """New pot and fresh substrate: keep the plant's share of k, drop the pot's share.

    k mixes plant effects (leaf area, root mass) and pot/substrate effects. After
    repotting only the first part is still valid, so k moves halfway back to 1 on a
    log scale (k=2 -> 1.41, k=0.5 -> 0.71). Start value; re-learned from feedback.
    """
    return clamp(math.sqrt(max(k, K_MIN)), K_MIN, K_MAX)


def hours_until(moisture: float, threshold: float, rate_per_hour: float) -> float:
    if moisture <= threshold:
        return 0.0
    if rate_per_hour <= 0:
        return float("inf")
    return (moisture - threshold) / rate_per_hour
