"""Life events of a plant: moving and repotting (pure Python, unit-testable).

The state dict `s` is the persisted per-plant state of the coordinator.

Moving (same pot, same soil, only the spot changes: room, placement, window or light)
    kept:   estimated soil moisture, learning factor k, all care dates, health
    reset:  light history (belonged to the old spot), rotation timer (new window)
    faster: the next RECALIBRATION_FEEDBACKS watering feedbacks learn faster

Repotting (same spot, new pot and/or fresh substrate)
    set:    last repotted date (next repotting and the fertilizer pause count from it)
    pot:    new diameter/material are applied by the caller
    k:      partly reset (model.k_after_repot), then faster re-learning
    water:  watered after repotting -> 100 %; otherwise halfway between threshold and 100 %
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .model import k_after_repot

RECALIBRATION_FEEDBACKS = 3
LOG_MAX = 30


def log_event(s: dict[str, Any], when: str, event: str, **details: Any) -> None:
    entry = {"t": when, "event": event, **{k: v for k, v in details.items() if v is not None}}
    s["log"] = [*s.get("log", []), entry][-LOG_MAX:]


def location_fingerprint(area_id: str | None, placement: str, window_direction: str,
                         light_factor: float) -> list[Any]:
    """What defines the spot of a plant. A change of any part counts as a move."""
    return [area_id, placement, window_direction, round(float(light_factor), 2)]


def apply_move(s: dict[str, Any], when: str, new: list[Any], old_room: str | None = None,
               new_room: str | None = None) -> None:
    old = s.get("location")
    s["location"] = new
    if old is None:            # first run: nothing moved
        return
    s["dli_hist"], s["dli_today"] = [], 0.0
    s["last_rotated"] = when
    s["recalibrate"] = RECALIBRATION_FEEDBACKS
    s.get("snooze", {}).pop("environment", None)
    same_room = old[0] == new[0]
    last = (s.get("log") or [None])[-1]
    if same_room and last and last.get("event") == "moved" and last.get("to_room") == new_room:
        last["t"] = when          # spot details confirmed right after a move: one log entry
        return
    log_event(s, when, "moved", from_room=old_room, to_room=new_room, same_room=same_room or None)


def apply_repot(s: dict[str, Any], when: str, *, watered: bool, threshold: float,
                pot_from: str | None = None, pot_to: str | None = None, newer_watering: bool = False) -> None:
    """newer_watering: a watering was logged after the repot date; that state is newer and kept."""
    s["last_repotted"] = when
    s["k"] = round(k_after_repot(float(s.get("k", 1.0))), 4)
    s["recalibrate"] = RECALIBRATION_FEEDBACKS
    if newer_watering:
        pass
    elif watered:
        s["moisture"], s["last_watered"] = 100.0, when
    else:
        s["moisture"] = round(threshold + (100.0 - threshold) / 2, 1)
    s.get("snooze", {}).pop("repot", None)
    s["due"] = [t for t in s.get("due", []) if t != "repot"]
    log_event(s, when, "repotted", pot_from=pot_from, pot_to=pot_to, watered=watered)


def owned_statistic_ids(entries: Iterable[Any], platform: str, prefixes: Iterable[str]) -> list[str]:
    """Entity IDs of sensors of `platform` whose unique ID starts with one of the prefixes.

    Unique IDs are "<subentry id>_<key>" for plants and "<entry id>_<key>" for the hub, so the
    prefixes select exactly the sensors of deleted plants (or of the whole entry). Only sensors have
    long-term statistics. `entries` are registry entries, also deleted ones (entity_id, platform,
    unique_id, domain).
    """
    starts = tuple(f"{p}_" for p in prefixes if p)
    if not starts:
        return []
    return sorted({e.entity_id for e in entries
                   if e.platform == platform and e.domain == "sensor" and str(e.unique_id).startswith(starts)})
