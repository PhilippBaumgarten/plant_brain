"""Repair flow: the plant was moved to another room (device area changed).

The room sensors follow automatically. The flow asks only what Home Assistant
cannot know: where in the new room the plant stands.
"""
from __future__ import annotations

from typing import Any

import probatio as vol

from homeassistant.components.repairs import RepairsFlow, RepairsFlowResult
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import selector as sel

from .const import (
    CONF_LIGHT_FACTOR, CONF_LOCATION_AREA, CONF_PLACEMENT, CONF_WINDOW_DIRECTION, PLACEMENT_OPTIONS,
    PLANT_SENSOR_KEYS, WINDOW_DIRECTIONS,
)
from .microclimate import DEFAULT_LIGHT_FACTOR

CONF_KEEP_PLANT_SENSORS = "keep_plant_sensors"


def _select(options: list[str], key: str) -> sel.SelectSelector:
    return sel.SelectSelector(sel.SelectSelectorConfig(options=options, translation_key=key,
                                                       mode=sel.SelectSelectorMode.DROPDOWN))


class ConfirmLocationFlow(RepairsFlow):
    """Confirm the spot details after a move."""

    def __init__(self, data: dict[str, str | int | float | None] | None) -> None:
        super().__init__()
        self._issue_data = dict(data or {})

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> RepairsFlowResult:
        return await self.async_step_confirm()

    async def async_step_confirm(self, user_input: dict[str, Any] | None = None) -> RepairsFlowResult:
        data = self._issue_data
        entry = self.hass.config_entries.async_get_entry(str(data.get("entry_id")))
        subentry = entry.subentries.get(str(data.get("subentry_id"))) if entry else None
        if entry is None or subentry is None:
            return self.async_abort(reason="plant_removed")
        coordinator = (entry.runtime_data.plants.get(subentry.subentry_id)
                       if entry.state is ConfigEntryState.LOADED else None)
        if user_input is not None:
            new = dict(subentry.data)
            new[CONF_PLACEMENT] = user_input[CONF_PLACEMENT]
            new[CONF_WINDOW_DIRECTION] = user_input[CONF_WINDOW_DIRECTION]
            new[CONF_LIGHT_FACTOR] = float(user_input.get(CONF_LIGHT_FACTOR)
                                           or DEFAULT_LIGHT_FACTOR.get(user_input[CONF_PLACEMENT], 1.0))
            if not user_input.get(CONF_KEEP_PLANT_SENSORS, False):
                for key in PLANT_SENSOR_KEYS:
                    new.pop(key, None)
            new[CONF_LOCATION_AREA] = coordinator.area_id if coordinator else new.get(CONF_LOCATION_AREA)
            # the update listener of PlantBrain reloads with the new spot
            self.hass.config_entries.async_update_subentry(entry, subentry, data=new)
            return self.async_create_entry(data={})
        schema = vol.Schema({
            vol.Required(CONF_PLACEMENT, default=subentry.data.get(CONF_PLACEMENT, "room")):
                _select(PLACEMENT_OPTIONS, CONF_PLACEMENT),
            vol.Required(CONF_WINDOW_DIRECTION, default=subentry.data.get(CONF_WINDOW_DIRECTION, "none")):
                _select(WINDOW_DIRECTIONS, CONF_WINDOW_DIRECTION),
            vol.Optional(CONF_LIGHT_FACTOR): sel.NumberSelector(sel.NumberSelectorConfig(
                min=0.05, max=5, step=0.05, mode=sel.NumberSelectorMode.BOX)),
            vol.Required(CONF_KEEP_PLANT_SENSORS, default=False): sel.BooleanSelector(),
        })
        room = coordinator.area_name(coordinator.area_id) if coordinator else None
        return self.async_show_form(step_id="confirm", data_schema=schema, description_placeholders={
            "plant": coordinator.plant_name if coordinator else subentry.title, "room": room or "-"})


async def async_create_fix_flow(hass: HomeAssistant, issue_id: str,
                                data: dict[str, str | int | float | None] | None) -> RepairsFlow:
    """Only the confirm_location issue is fixable."""
    return ConfirmLocationFlow(data)
