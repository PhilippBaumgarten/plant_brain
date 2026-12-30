"""Config, options and sub-entry flows.

PlantBrain entry (once): global settings in its options (Configure):
    weather and sun, outdoor sensors, which devices may tell a room's climate, physics defaults
Sub-entry "plant" (Add plant):
    1 identify (botanical name + friendly name, checked online)
    2 location (room, placement like "windowsill above a radiator", window direction, light)
    3 pot and care history
    Reconfigure: name and species | spot | repot | care settings
Sub-entry "room" (Pin room sensors, optional, once per room):
    the climate sources of one room, pre-filled with what automatic detection found
"""
from __future__ import annotations

from typing import Any

import probatio as vol

from homeassistant.config_entries import (
    SOURCE_USER, ConfigEntry, ConfigEntryState, ConfigFlow, ConfigFlowResult, ConfigSubentryFlow, FlowType,
    OptionsFlow, SubentryFlowContext, SubentryFlowResult,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers import area_registry as ar, selector as sel
from homeassistant.util import dt as dt_util

from .classify import DEFAULT_SOURCE_CLASSES, SOURCE_CLASSES
from .const import (
    CONF_AREA, CONF_BOTANICAL, CONF_CLOUD, CONF_COVER, CONF_DISPLAY_NAME, CONF_GROW_LIGHT, CONF_GROW_PPFD,
    CONF_HEATING_LIMIT, CONF_HUMIDITY, CONF_ILLUMINANCE, CONF_IRRADIANCE, CONF_LIGHT_FACTOR,
    CONF_LOCATION_AREA, CONF_OUT_HUMIDITY, CONF_OUT_TEMP, CONF_PLACEMENT, CONF_POT_DIAMETER,
    CONF_POT_MATERIAL, CONF_PRECIP, CONF_RADIATOR_OFFSET, CONF_REPOT_DATE, CONF_ROOM_HEATING,
    CONF_ROOM_HUMIDITY, CONF_ROOM_LUX, CONF_ROOM_TEMP, CONF_ROOM_WINDOWS, CONF_SOURCE_CLASSES, CONF_SPECIES,
    CONF_STRICT, CONF_SUN, CONF_TAXON, CONF_TEMP, CONF_TRANSMISSION, CONF_WATERED, CONF_WATERING_GROUP,
    CONF_WEATHER, CONF_WINDOW_DIRECTION, CARE_KEYS, DATE_KEYS, DEFAULT_HEATING_LIMIT,
    DEFAULT_RADIATOR_OFFSET, DEFAULT_TRANSMISSION, DOMAIN, HUB_ENTITY_KEYS, LIGHT_KEYS, OUTDOOR_SENSOR_KEYS,
    PLACEMENT_OPTIONS, PLANT_ENTITY_KEYS, PLANT_SENSOR_KEYS, POT_MATERIALS, ROOM_KEYS, SECTION_ADVANCED,
    SECTION_DETECTION, SECTION_LIGHT, SECTION_OUTDOOR, SECTION_PHYSICS, SECTION_PLANT_SENSORS, SPOT_KEYS,
    SUBENTRY_PLANT, SUBENTRY_ROOM, WINDOW_DIRECTIONS,
)
from .knowledge_store import async_get_kb
from .microclimate import DEFAULT_LIGHT_FACTOR
from .model import GROUPS
from .name_check import async_check_name
from .outdoor import async_default_weather, async_weather_device_sensors
from .rooms import async_detect_room
from .taxonomy import BotanicalName, InvalidName, NameCheck, match_species, parse, try_parse

# online check result -> confirmation menu
CONFIRM_STEP = {"synonym": "name_synonym", "corrected": "name_corrected",
                "not_found": "name_unknown", "higher_rank": "name_unknown", "ambiguous": "name_unknown"}


# ---------------------------------------------------------------- selectors and schemas
def _entity(domain: str | list[str], device_class: str | None = None, multiple: bool = False) -> sel.EntitySelector:
    extra = {"device_class": device_class} if device_class else {}   # selector configs take no None values
    return sel.EntitySelector(sel.EntitySelectorConfig(domain=domain, multiple=multiple, **extra))


def _filtered(filters: list[dict[str, Any]], multiple: bool = True) -> sel.EntitySelector:
    return sel.EntitySelector(sel.EntitySelectorConfig(filter=filters, multiple=multiple))


def _select(options: list[str], key: str, multiple: bool = False) -> sel.SelectSelector:
    return sel.SelectSelector(sel.SelectSelectorConfig(
        options=options, translation_key=key, multiple=multiple,
        mode=sel.SelectSelectorMode.LIST if multiple else sel.SelectSelectorMode.DROPDOWN))


def _number(low: float, high: float, step: float, unit: str | None = None) -> sel.NumberSelector:
    extra = {"unit_of_measurement": unit} if unit else {}   # must be a string when given, never None
    return sel.NumberSelector(sel.NumberSelectorConfig(
        min=low, max=high, step=step, mode=sel.NumberSelectorMode.BOX, **extra))


def _runtime(entry: ConfigEntry) -> Any:
    """Runtime data of a loaded hub, else None (it is set only by a completed setup)."""
    if entry.state is not ConfigEntryState.LOADED:
        return None
    return getattr(entry, "runtime_data", None)


def _language(hass: HomeAssistant) -> str:
    return (hass.config.language or "en").split("-")[0]


def _flatten(user_input: dict[str, Any], *sections: str) -> dict[str, Any]:
    out = {k: v for k, v in user_input.items() if k not in sections}
    for name in sections:
        out.update(user_input.get(name) or {})
    return out


def _nest(values: dict[str, Any], layout: dict[str, tuple[str, ...]]) -> dict[str, Any]:
    nested = {k for keys in layout.values() for k in keys}
    out = {k: v for k, v in values.items() if k not in nested}
    for section_key, keys in layout.items():
        out[section_key] = {k: values[k] for k in keys if k in values}
    return out


def _missing_entities(hass: HomeAssistant, values: dict[str, Any], keys: tuple[str, ...]) -> list[str]:
    """test-before-configure: every chosen entity must exist."""
    missing: list[str] = []
    for key in keys:
        chosen = values.get(key)
        for ent in chosen if isinstance(chosen, list) else [chosen] if chosen else []:
            if hass.states.get(ent) is None:
                missing.append(ent)
    return missing


def _area_name(hass: HomeAssistant, area_id: str | None) -> str | None:
    area = ar.async_get(hass).async_get_area(area_id) if area_id else None
    return area.name if area else None


# ---------------------------------------------------------------- global settings
def global_schema() -> vol.Schema:
    return vol.Schema({
        vol.Optional(CONF_WEATHER): _entity("weather"),
        vol.Optional(CONF_SUN): _entity("sun"),
        vol.Required(SECTION_OUTDOOR): section(vol.Schema({
            vol.Optional(CONF_OUT_TEMP): _entity("sensor", "temperature"),
            vol.Optional(CONF_OUT_HUMIDITY): _entity("sensor", "humidity"),
            vol.Optional(CONF_IRRADIANCE): _entity("sensor", "irradiance"),
            vol.Optional(CONF_CLOUD): _entity("sensor"),
            vol.Optional(CONF_PRECIP): _entity("sensor"),
        }), {"collapsed": True}),
        vol.Required(SECTION_DETECTION): section(vol.Schema({
            vol.Required(CONF_SOURCE_CLASSES, default=DEFAULT_SOURCE_CLASSES):
                _select(SOURCE_CLASSES, CONF_SOURCE_CLASSES, multiple=True),
        }), {"collapsed": True}),
        vol.Required(SECTION_PHYSICS): section(vol.Schema({
            vol.Required(CONF_TRANSMISSION, default=DEFAULT_TRANSMISSION): _number(20, 95, 5, "%"),
            vol.Required(CONF_HEATING_LIMIT, default=DEFAULT_HEATING_LIMIT): _number(8, 20, 0.5, "°C"),
            vol.Required(CONF_RADIATOR_OFFSET, default=DEFAULT_RADIATOR_OFFSET): _number(0, 15, 0.5, "K"),
        }), {"collapsed": True}),
    })


GLOBAL_LAYOUT = {SECTION_OUTDOOR: OUTDOOR_SENSOR_KEYS, SECTION_DETECTION: (CONF_SOURCE_CLASSES,),
                 SECTION_PHYSICS: (CONF_TRANSMISSION, CONF_HEATING_LIMIT, CONF_RADIATOR_OFFSET)}


def _global_placeholders(hass: HomeAssistant, options: dict[str, Any]) -> dict[str, str]:
    weather = options.get(CONF_WEATHER) or async_default_weather(hass)
    found = async_weather_device_sensors(hass, weather)
    return {"weather": weather or "-",
            "found": ", ".join(found.values()) or "-"}


class PlantBrainConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up PlantBrain once; plants are added afterwards."""

    VERSION = 3
    MINOR_VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            values = _flatten(user_input, *GLOBAL_LAYOUT)
            if _missing_entities(self.hass, values, HUB_ENTITY_KEYS):
                errors["base"] = "entity_not_found"
            else:
                return self.async_create_entry(title="PlantBrain", data={}, options=values)
        suggested = user_input or {CONF_WEATHER: async_default_weather(self.hass),
                                   CONF_SUN: "sun.sun" if self.hass.states.get("sun.sun") else None}
        return self.async_show_form(
            step_id="user", errors=errors,
            data_schema=self.add_suggested_values_to_schema(global_schema(), {k: v for k, v in suggested.items() if v}),
            description_placeholders=_global_placeholders(self.hass, suggested))

    async def async_on_create_entry(self, result: ConfigFlowResult) -> ConfigFlowResult:
        """Continue right away with adding the first plant."""
        sub = await self.hass.config_entries.subentries.async_init(
            (result["result"].entry_id, SUBENTRY_PLANT), context=SubentryFlowContext(source=SOURCE_USER))
        result["next_flow"] = (FlowType.CONFIG_SUBENTRIES_FLOW, sub["flow_id"])
        return result

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> PlantBrainOptionsFlow:
        return PlantBrainOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(cls, config_entry: ConfigEntry) -> dict[str, type[ConfigSubentryFlow]]:
        return {SUBENTRY_PLANT: PlantSubentryFlow, SUBENTRY_ROOM: RoomSubentryFlow}


class PlantBrainOptionsFlow(OptionsFlow):
    """Global settings. The entry reloads through its update listener (it also follows sub-entries)."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            values = _flatten(user_input, *GLOBAL_LAYOUT)
            if _missing_entities(self.hass, values, HUB_ENTITY_KEYS):
                errors["base"] = "entity_not_found"
            else:
                return self.async_create_entry(data=values)
        current = user_input or _nest(dict(self.config_entry.options), GLOBAL_LAYOUT)
        return self.async_show_form(
            step_id="init", errors=errors,
            data_schema=self.add_suggested_values_to_schema(global_schema(), current),
            description_placeholders=_global_placeholders(self.hass, dict(self.config_entry.options)))


# ---------------------------------------------------------------- plant schemas
def identity_schema(require_display: bool) -> vol.Schema:
    display = vol.Required if require_display else vol.Optional
    return vol.Schema({
        vol.Required(CONF_BOTANICAL): sel.TextSelector(),
        display(CONF_DISPLAY_NAME): sel.TextSelector(),
    })


def spot_schema(with_area: bool) -> vol.Schema:
    fields: dict[Any, Any] = {}
    if with_area:
        fields[vol.Required(CONF_AREA)] = sel.AreaSelector()
    fields.update({
        vol.Required(CONF_PLACEMENT, default="room"): _select(PLACEMENT_OPTIONS, CONF_PLACEMENT),
        vol.Required(CONF_WINDOW_DIRECTION, default="none"): _select(WINDOW_DIRECTIONS, CONF_WINDOW_DIRECTION),
        vol.Optional(CONF_LIGHT_FACTOR): _number(0.05, 5, 0.05),
        vol.Required(SECTION_PLANT_SENSORS): section(vol.Schema({
            vol.Optional(CONF_TEMP): _entity("sensor", "temperature"),
            vol.Optional(CONF_HUMIDITY): _entity("sensor", "humidity"),
            vol.Optional(CONF_ILLUMINANCE): _entity("sensor", "illuminance"),
        }), {"collapsed": True}),
        vol.Required(SECTION_LIGHT): section(vol.Schema({
            vol.Optional(CONF_COVER): _entity("cover"),
            vol.Optional(CONF_GROW_LIGHT): _entity(["light", "switch"]),
            vol.Optional(CONF_GROW_PPFD): _number(0, 1000, 10, "µmol/(m²⋅s)"),
        }), {"collapsed": True}),
    })
    return vol.Schema(fields)


SPOT_LAYOUT = {SECTION_PLANT_SENSORS: PLANT_SENSOR_KEYS, SECTION_LIGHT: LIGHT_KEYS}


def _spot_values(user_input: dict[str, Any]) -> dict[str, Any]:
    values = _flatten(user_input, *SPOT_LAYOUT)
    if values.get(CONF_LIGHT_FACTOR) is None:   # empty: typical value of the placement
        values[CONF_LIGHT_FACTOR] = DEFAULT_LIGHT_FACTOR.get(values.get(CONF_PLACEMENT, "room"), 1.0)
    return values


def _species_options(hass: HomeAssistant, kb: dict[str, dict]) -> list[sel.SelectOptionDict]:
    lang = _language(hass)
    out = []
    for sid, raw in sorted(kb.items()):
        names = raw.get("common_names") or {}
        common = names.get(lang) or names.get("en")
        label = raw.get("botanical_name") or sid
        out.append(sel.SelectOptionDict(value=sid, label=f"{label} ({common})" if common else label))
    return out


def pot_fields() -> dict[Any, Any]:
    return {
        vol.Required(CONF_POT_DIAMETER, default=14): _number(4, 120, 1, "cm"),
        vol.Required(CONF_POT_MATERIAL, default="plastic"): _select(POT_MATERIALS, CONF_POT_MATERIAL),
    }


def care_fields(hass: HomeAssistant, kb: dict[str, dict]) -> dict[Any, Any]:
    fields: dict[Any, Any] = {
        vol.Required(CONF_WATERING_GROUP, default="topdry"): _select(list(GROUPS), CONF_WATERING_GROUP),
        vol.Required(CONF_STRICT, default=True): sel.BooleanSelector(),
    }
    if kb:
        fields[vol.Optional(CONF_SPECIES)] = sel.SelectSelector(
            sel.SelectSelectorConfig(options=_species_options(hass, kb), sort=True))
    return fields


def pot_schema(hass: HomeAssistant, kb: dict[str, dict]) -> vol.Schema:
    return vol.Schema({
        **pot_fields(),
        vol.Optional(DATE_KEYS[0]): sel.DateSelector(),
        vol.Optional(DATE_KEYS[1]): sel.DateSelector(),
        vol.Optional(DATE_KEYS[2]): sel.DateSelector(),
        vol.Required(SECTION_ADVANCED): section(vol.Schema(care_fields(hass, kb)), {"collapsed": True}),
    })


def repot_schema() -> vol.Schema:
    return vol.Schema({
        vol.Required(CONF_REPOT_DATE): sel.DateSelector(),
        vol.Required(CONF_POT_DIAMETER): _number(4, 120, 1, "cm"),
        vol.Required(CONF_POT_MATERIAL): _select(POT_MATERIALS, CONF_POT_MATERIAL),
        vol.Required(CONF_WATERED, default=True): sel.BooleanSelector(),
    })


# ---------------------------------------------------------------- plant sub-entry flow
class PlantSubentryFlow(ConfigSubentryFlow):
    """Add or change a plant."""

    def __init__(self) -> None:
        super().__init__()
        self._name: BotanicalName | None = None
        self._check: NameCheck | None = None
        self._display: str | None = None
        self._spot: dict[str, Any] = {}
        self._reconfiguring = False

    # ---- helpers
    def _titles(self, exclude: str | None) -> set[str]:
        return {sub.title.strip().casefold() for sid, sub in self._get_entry().subentries.items()
                if sub.subentry_type == SUBENTRY_PLANT and sid != exclude}

    def _unique_title(self, base: str) -> str:
        title, n, taken = base, 2, self._titles(None)
        while title.strip().casefold() in taken:
            title, n = f"{base} {n}", n + 1
        return title

    def _validate_identity(self, user_input: dict[str, Any], exclude: str | None) -> dict[str, str]:
        errors: dict[str, str] = {}
        try:
            self._name = parse(user_input[CONF_BOTANICAL])
        except InvalidName as err:
            errors[CONF_BOTANICAL] = f"name_{err.reason}"
        display = (user_input.get(CONF_DISPLAY_NAME) or "").strip()
        if display and display.casefold() in self._titles(exclude):
            errors[CONF_DISPLAY_NAME] = "name_exists"
        self._display = display or None
        return errors

    def _placeholders(self) -> dict[str, str]:
        check = self._check or NameCheck("offline")
        return {"entered": self._name.canonical if self._name else "-",
                "suggestion": check.suggestion or "-", "family": check.family or "-"}

    def _taxon(self) -> dict[str, Any]:
        return (self._check or NameCheck("offline")).as_dict(dt_util.now().date().isoformat())

    def _coordinator(self) -> Any:
        runtime = _runtime(self._get_entry())
        return runtime.plants.get(self._get_reconfigure_subentry().subentry_id) if runtime else None

    # ---- name check (shared by add and reconfigure)
    async def _async_check_name(self) -> SubentryFlowResult:
        assert self._name is not None
        self._check = await async_check_name(self.hass, self._name)
        if step := CONFIRM_STEP.get(self._check.status):
            return await getattr(self, f"async_step_{step}")()
        return await self._async_name_done()

    def _menu(self, step_id: str, options: list[str]) -> SubentryFlowResult:
        return self.async_show_menu(step_id=step_id, menu_options=options,
                                    description_placeholders=self._placeholders())

    async def async_step_name_synonym(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return self._menu("name_synonym", ["use_suggestion", "keep_name", "edit_name"])

    async def async_step_name_corrected(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return self._menu("name_corrected", ["use_suggestion", "keep_name", "edit_name"])

    async def async_step_name_unknown(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return self._menu("name_unknown", ["keep_name", "edit_name"])

    async def async_step_use_suggestion(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        check = self._check
        if check and check.suggestion and (better := try_parse(check.suggestion)):
            self._name = better
            self._check = NameCheck("accepted", None, check.key, check.family, check.rank)
        return await self._async_name_done()

    async def async_step_keep_name(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self._async_name_done()

    async def async_step_edit_name(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await (self.async_step_identity() if self._reconfiguring else self.async_step_user())

    async def _async_name_done(self) -> SubentryFlowResult:
        if not self._reconfiguring:
            return await self.async_step_location()
        subentry = self._get_reconfigure_subentry()
        data = dict(subentry.data)
        if self._name is not None:
            data[CONF_BOTANICAL] = self._name.canonical
        if self._check is not None:
            data[CONF_TAXON] = self._taxon()
        return self.async_update_and_abort(self._get_entry(), subentry, title=self._display or subentry.title,
                                           data=data)

    # ---- add a plant
    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = self._validate_identity(user_input, None)
            if not errors:
                return await self._async_check_name()
        return self.async_show_form(
            step_id="user", errors=errors, last_step=False,
            data_schema=self.add_suggested_values_to_schema(identity_schema(False), user_input or {}))

    async def async_step_location(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            values = _spot_values(user_input)
            if _missing_entities(self.hass, values, PLANT_ENTITY_KEYS):
                errors["base"] = "entity_not_found"
            else:
                self._spot = values
                return await self.async_step_pot()
        return self.async_show_form(
            step_id="location", errors=errors, last_step=False,
            data_schema=self.add_suggested_values_to_schema(spot_schema(True), user_input or {}))

    async def async_step_pot(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        kb = await async_get_kb(self.hass)
        if user_input is not None:
            values = _flatten(user_input, SECTION_ADVANCED)
            for key in DATE_KEYS:
                if values.get(key):
                    values[key] = str(values[key])
            data = {CONF_BOTANICAL: self._name.canonical if self._name else "", CONF_TAXON: self._taxon(),
                    **self._spot, CONF_LOCATION_AREA: self._spot.get(CONF_AREA), **values}
            return self.async_create_entry(title=self._display or self._default_title(kb), data=data)
        return self.async_show_form(step_id="pot", data_schema=pot_schema(self.hass, kb))

    def _default_title(self, kb: dict[str, dict]) -> str:
        """Common name in the user's language if a species file knows it, else the botanical name."""
        accepted = self._check.suggestion if self._check and self._check.status == "synonym" else None
        sid, _ = match_species(kb, self._name, accepted)
        common = ((kb.get(sid) or {}).get("common_names") or {}).get(_language(self.hass)) if sid else None
        return self._unique_title(common or (self._name.canonical if self._name else "Plant"))

    # ---- change a plant
    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        self._reconfiguring = True
        subentry = self._get_reconfigure_subentry()
        return self.async_show_menu(
            step_id="reconfigure", menu_options=["identity", "spot", "repot", "care"],
            description_placeholders={"plant": subentry.title,
                                      "botanical": subentry.data.get(CONF_BOTANICAL) or "-"})

    async def async_step_identity(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        subentry = self._get_reconfigure_subentry()
        current = subentry.data.get(CONF_BOTANICAL, "")
        if user_input is not None:
            errors = self._validate_identity(user_input, subentry.subentry_id)
            if not errors:
                if self._name == try_parse(current):      # same plant, only a new friendly name
                    self._check = None
                    return await self._async_name_done()
                return await self._async_check_name()
        suggested = user_input or {CONF_BOTANICAL: current, CONF_DISPLAY_NAME: subentry.title}
        return self.async_show_form(
            step_id="identity", errors=errors,
            data_schema=self.add_suggested_values_to_schema(identity_schema(True), suggested))

    async def async_step_spot(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Spot details; the room itself is the area of the plant device."""
        errors: dict[str, str] = {}
        subentry = self._get_reconfigure_subentry()
        coordinator = self._coordinator()
        area_id = coordinator.area_id if coordinator else subentry.data.get(CONF_LOCATION_AREA)
        if user_input is not None:
            values = _spot_values(user_input)
            if _missing_entities(self.hass, values, PLANT_ENTITY_KEYS):
                errors["base"] = "entity_not_found"
            else:
                data = {k: v for k, v in subentry.data.items() if k not in SPOT_KEYS}
                data.update(values)
                data[CONF_LOCATION_AREA] = area_id
                return self.async_update_and_abort(self._get_entry(), subentry, data=data)
        current = user_input or _nest(dict(subentry.data), SPOT_LAYOUT)
        return self.async_show_form(
            step_id="spot", errors=errors,
            data_schema=self.add_suggested_values_to_schema(spot_schema(False), current),
            description_placeholders={"room": _area_name(self.hass, area_id) or "-"})

    async def async_step_repot(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """New pot and/or fresh substrate at the same spot."""
        coordinator = self._coordinator()
        if coordinator is None:
            return self.async_abort(reason="not_loaded")
        if user_input is not None:
            await coordinator.async_repotted(
                when=user_input.get(CONF_REPOT_DATE), pot_diameter_cm=user_input[CONF_POT_DIAMETER],
                pot_material=user_input[CONF_POT_MATERIAL], watered=user_input.get(CONF_WATERED, True))
            return self.async_abort(reason="repotted", description_placeholders={"pot": coordinator.pot_text})
        cfg = coordinator.cfg
        suggested = {CONF_REPOT_DATE: dt_util.now().date().isoformat(),
                     CONF_POT_DIAMETER: cfg.get(CONF_POT_DIAMETER, 14),
                     CONF_POT_MATERIAL: cfg.get(CONF_POT_MATERIAL, "plastic"), CONF_WATERED: True}
        return self.async_show_form(
            step_id="repot", data_schema=self.add_suggested_values_to_schema(repot_schema(), suggested),
            description_placeholders={"pot": coordinator.pot_text})

    async def async_step_care(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        kb = await async_get_kb(self.hass)
        subentry = self._get_reconfigure_subentry()
        if user_input is not None:
            data = {k: v for k, v in subentry.data.items() if k not in CARE_KEYS}
            data.update(user_input)
            return self.async_update_and_abort(self._get_entry(), subentry, data=data)
        schema = vol.Schema({**care_fields(self.hass, kb), **pot_fields()})
        return self.async_show_form(
            step_id="care", data_schema=self.add_suggested_values_to_schema(schema, dict(subentry.data)))


# ---------------------------------------------------------------- room sub-entry flow
ROOM_FILTERS: dict[str, list[dict[str, Any]]] = {
    CONF_ROOM_TEMP: [{"domain": "sensor", "device_class": "temperature"}, {"domain": "climate"}],
    CONF_ROOM_HUMIDITY: [{"domain": "sensor", "device_class": "humidity"}, {"domain": "climate"}],
    CONF_ROOM_LUX: [{"domain": "sensor", "device_class": "illuminance"}],
    CONF_ROOM_WINDOWS: [{"domain": "binary_sensor", "device_class": ["window", "door", "opening"]}],
    CONF_ROOM_HEATING: [{"domain": "climate"}, {"domain": "sensor"}, {"domain": "binary_sensor"}],
}


def room_schema() -> vol.Schema:
    return vol.Schema({vol.Optional(key): _filtered(filters) for key, filters in ROOM_FILTERS.items()})


class RoomSubentryFlow(ConfigSubentryFlow):
    """Pin the climate sources of one room (overrides automatic detection for all plants in it)."""

    def __init__(self) -> None:
        super().__init__()
        self._area: str | None = None

    def _detected(self, area_id: str) -> dict[str, Any]:
        entry = self._get_entry()
        runtime = _runtime(entry)
        classes = runtime.source_classes if runtime else entry.options.get("source_classes")
        return async_detect_room(self.hass, area_id, list(classes or []) or ["multisensor", "thermostat",
                                                                            "climate_sensor"])

    def _placeholders(self, area_id: str, found: dict[str, Any]) -> dict[str, str]:
        devices = found.get("devices", {})
        return {"room": _area_name(self.hass, area_id) or area_id,
                "devices": ", ".join(f"{name} ({kind})" for name, kind in sorted(devices.items())) or "-"}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            area_id = user_input[CONF_AREA]
            if any(sub.unique_id == area_id for sub in self._get_entry().subentries.values()
                   if sub.subentry_type == SUBENTRY_ROOM):
                errors[CONF_AREA] = "room_exists"
            else:
                self._area = area_id
                return await self.async_step_sources()
        return self.async_show_form(step_id="user", errors=errors, last_step=False,
                                    data_schema=vol.Schema({vol.Required(CONF_AREA): sel.AreaSelector()}))

    async def async_step_sources(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        assert self._area is not None
        errors: dict[str, str] = {}
        found = self._detected(self._area)
        if user_input is not None:
            if _missing_entities(self.hass, user_input, ROOM_KEYS):
                errors["base"] = "entity_not_found"
            else:
                return self.async_create_entry(
                    title=_area_name(self.hass, self._area) or self._area, unique_id=self._area,
                    data={CONF_AREA: self._area, **{k: list(user_input.get(k) or []) for k in ROOM_KEYS}})
        suggested = user_input or {k: found.get(k, []) for k in ROOM_KEYS}
        return self.async_show_form(
            step_id="sources", errors=errors,
            data_schema=self.add_suggested_values_to_schema(room_schema(), suggested),
            description_placeholders=self._placeholders(self._area, found))

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        subentry = self._get_reconfigure_subentry()
        area_id = subentry.data[CONF_AREA]
        if user_input is not None:
            if _missing_entities(self.hass, user_input, ROOM_KEYS):
                errors["base"] = "entity_not_found"
            else:
                return self.async_update_and_abort(
                    self._get_entry(), subentry,
                    data={CONF_AREA: area_id, **{k: list(user_input.get(k) or []) for k in ROOM_KEYS}})
        return self.async_show_form(
            step_id="reconfigure", errors=errors,
            data_schema=self.add_suggested_values_to_schema(room_schema(), user_input or dict(subentry.data)),
            description_placeholders=self._placeholders(area_id, self._detected(area_id)))


__all__ = ["PlantBrainConfigFlow"]
