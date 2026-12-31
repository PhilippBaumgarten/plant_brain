"""Per-plant coordinator: virtual soil moisture, microclimate, light, season, location and care tasks.

One coordinator per plant (config sub-entry). Outdoor values come from the shared
OutdoorContext of the PlantBrain entry; room values from rooms.py.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import CoreState, Event, HomeAssistant, callback
from homeassistant.helpers import (
    area_registry as ar, device_registry as dr, entity_registry as er, issue_registry as ir,
)
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from . import model, solar
from .const import (
    COLD_DRAFT_OUTDOOR_C, COLD_WINDOW_OUTDOOR_C, CONF_BOTANICAL, CONF_COVER, CONF_GROW_LIGHT, CONF_GROW_PPFD,
    CONF_HUMIDITY, CONF_ILLUMINANCE, CONF_LAST_FERTILIZED, CONF_LAST_REPOTTED, CONF_LAST_WATERED,
    CONF_LIGHT_FACTOR, CONF_LOCATION_AREA, CONF_PLACEMENT, CONF_POT_DIAMETER, CONF_POT_MATERIAL,
    CONF_RADIATOR_OFFSET, CONF_SPECIES, CONF_STRICT, CONF_TEMP, CONF_TRANSMISSION, CONF_WATERING_GROUP,
    CONF_WINDOW_DIRECTION, DEFAULT_RADIATOR_OFFSET, DEFAULT_TRANSMISSION, DOMAIN, HEAT_FORECAST_C,
    PLANT_ENTITY_KEYS, RADIATOR_ACTIVE, SNOOZE_DEFAULT_H, SOIL_NOT_WATERED, STORAGE_VERSION, SUN_RISK_DIRECTIONS,
    UPDATE_MINUTES
)
from .knowledge import CORE_KEYS, TOXICITY_GROUPS, CareProfile, build_profile
from .lifecycle import apply_move, apply_repot, location_fingerprint, log_event
from .microclimate import (
    OUTDOOR_PLACEMENTS, WINDOW_PLACEMENTS, drain_boost, local_climate, rain_refill_pct, smooth,
)
from .names import clean, match_entry
from .rooms import RoomReader, RoomReadings

if TYPE_CHECKING:
    from .outdoor import OutdoorSnapshot
    from .runtime import PlantBrainConfigEntry, PlantBrainRuntime

_LOGGER = logging.getLogger(__name__)
MAX_GAP_H = 72
MAX_STEP_H = 0.5            # integrate long gaps in steps (radiator lag, night/day)
DRAFT_AFTER_MIN = 15        # an open window counts as draft after this time (short airing is fine)
FROST_AIRING_C = 0.0        # below this, even short airing hits a plant at the window pane
ENV_ON_MIN = 60             # a climate problem must last this long before it counts
ENV_OFF_MIN = 120           # ... and must be gone this long before it clears
ENV_REPEAT_H = 72           # the same problem is announced again at most every 3 days
HYST_TEMP_K, HYST_RH = 0.5, 3.0
SAVE_DELAY_S = 30           # after an action, a new task or a move
ROUTINE_SAVE_S = 3600       # routine updates: one write per hour (after a crash the gap is integrated again)
CALIBRATION_CHECK_DAYS = 42  # until the first soil feedback: ask to check the soil at the latest after 6 weeks
INSTANT_FAMILIES = frozenset({"draft", "sun", "night"})

TaskListener = Callable[[str, dict[str, Any]], None]


def to_utc_iso(value: str | None) -> str | None:
    """Accept YYYY-MM-DD (local midnight) or an ISO datetime."""
    if not value:
        return None
    if len(value) == 10 and (d := dt_util.parse_date(value)) is not None:
        return dt_util.as_utc(dt_util.start_of_local_day(d)).isoformat()
    if (dtv := dt_util.parse_datetime(value)) is not None:
        return dt_util.as_utc(dtv).isoformat()
    return None


def _dt(value: str | None) -> datetime | None:
    return dt_util.parse_datetime(value) if value else None


class PlantCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Owns the state of one plant."""

    config_entry: PlantBrainConfigEntry

    def __init__(self, hass: HomeAssistant, entry: PlantBrainConfigEntry, runtime: PlantBrainRuntime,
                 subentry: ConfigSubentry, device_id: str) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=f"{DOMAIN} {subentry.title}",
                         update_interval=timedelta(minutes=UPDATE_MINUTES))
        self.runtime = runtime
        self.subentry_id = subentry.subentry_id
        self.device_id = device_id
        self.cfg: dict[str, Any] = dict(subentry.data)
        kb = runtime.kb
        self.botanical: str = clean(self.cfg.get(CONF_BOTANICAL))
        self.species_id, self.match_level = match_entry(kb, self.botanical, self.cfg.get(CONF_SPECIES))
        self.profile: CareProfile = build_profile(
            kb.get(self.species_id) if self.species_id else None,
            self.cfg.get(CONF_WATERING_GROUP, "topdry"), self.cfg.get(CONF_STRICT, True))
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{self.subentry_id}")
        self.s: dict[str, Any] = {}
        self._save_due: datetime | None = None
        self.reader = RoomReader(hass, _LOGGER, subentry.title)
        self.room: RoomReadings | None = None
        self._task_listeners: list[TaskListener] = []

    # ------------------------------------------------------------ identity / location
    @property
    def subentry(self) -> ConfigSubentry:
        return self.config_entry.subentries[self.subentry_id]

    @property
    def title(self) -> str:
        return self.subentry.title

    @property
    def device(self) -> dr.DeviceEntry | None:
        return dr.async_get(self.hass).async_get(self.device_id)

    @property
    def area_id(self) -> str | None:
        return dev.area_id if (dev := self.device) else None

    def area_name(self, area_id: str | None) -> str | None:
        area = ar.async_get(self.hass).async_get_area(area_id) if area_id else None
        return area.name if area else None

    @property
    def plant_name(self) -> str:
        """Name the user knows the plant by (device name set in the UI wins)."""
        dev = self.device
        return (dev.name_by_user if dev and dev.name_by_user else None) or self.title

    @property
    def placement(self) -> str:
        return self.cfg.get(CONF_PLACEMENT, "room")

    @property
    def window_direction(self) -> str:
        return self.cfg.get(CONF_WINDOW_DIRECTION, "none")

    @property
    def pot_text(self) -> str:
        return f"{float(self.cfg.get(CONF_POT_DIAMETER, 14)):g} cm {self.cfg.get(CONF_POT_MATERIAL, 'plastic')}"

    @callback
    def async_device_updated(self, event: Event[dr.EventDeviceRegistryUpdatedData]) -> None:
        """The user changed the room or the name of the plant device: re-evaluate now."""
        changes = event.data.get("changes") or {}
        if event.data.get("action") == "update" and {"area_id", "name_by_user"} & set(changes):
            self.config_entry.async_create_background_task(
                self.hass, self.async_request_refresh(), f"{DOMAIN}_device_update_{self.subentry_id}")

    # ------------------------------------------------------------ storage
    async def async_load(self) -> None:
        stored = await self._store.async_load()
        now = dt_util.utcnow().isoformat()
        if stored:
            self.s = stored
            for key, default in (("snooze", {}), ("due", []), ("log", []), ("recalibrate", 0), ("location", None),
                                 ("heat", None), ("feedback", []), ("env", {}), ("env_prev", []),
                                 ("env_announced", {})):
                self.s.setdefault(key, default)
            return
        self.s = {
            "moisture": 100.0, "last_update": now, "k": 1.0,
            "last_watered": to_utc_iso(self.cfg.get(CONF_LAST_WATERED)) or now,
            # unknown fertilizing date: count from setup, do not nag immediately
            "last_fertilized": to_utc_iso(self.cfg.get(CONF_LAST_FERTILIZED)) or now,
            # unknown repot date: ask once in the next repot window
            "last_repotted": to_utc_iso(self.cfg.get(CONF_LAST_REPOTTED)),
            "last_rotated": now, "health": "healthy",
            "dli_today": 0.0, "dli_day": dt_util.now().date().isoformat(), "dli_hist": [],
            "snooze": {}, "due": [], "feedback": [], "log": [], "recalibrate": 0, "location": None, "heat": None,
            "env": {}, "env_prev": [], "env_announced": {},
        }
        # watered before today: start from the watering date (catch-up runs on the first refresh)
        self.s["last_update"] = self.s["last_watered"]

    def _save(self, delay: float = SAVE_DELAY_S) -> None:
        """Delayed write; an earlier pending write is kept (Home Assistant restarts the delay on every call)."""
        due = dt_util.utcnow() + timedelta(seconds=delay)
        if self._save_due is None or due < self._save_due:
            self._save_due = due
            self._store.async_delay_save(self._stored, delay)

    def _stored(self) -> dict[str, Any]:
        self._save_due = None
        return self.s

    async def async_flush(self) -> None:
        """Write state now (unload/reload)."""
        self._save_due = None
        await self._store.async_save(self.s)

    @callback
    def async_add_task_listener(self, listener: TaskListener) -> Callable[[], None]:
        self._task_listeners.append(listener)
        return lambda: self._task_listeners.remove(listener)

    # ------------------------------------------------------------ plant settings written by the integration
    @callback
    def _async_write_cfg(self, updates: dict[str, Any]) -> None:
        data = {**self.cfg, **updates}
        self.runtime.async_update_plant_data(self.subentry_id, data)
        self.cfg = data

    async def async_set_placement(self, placement: str) -> None:
        """Quick move on the same room (like off the radiator for the winter): no reload needed."""
        if placement != self.placement:
            self._async_write_cfg({CONF_PLACEMENT: placement})
            await self.async_refresh()

    # ------------------------------------------------------------ inputs
    def _plant_sensors(self) -> dict[str, str | None]:
        return {"temperature": self.cfg.get(CONF_TEMP), "humidity": self.cfg.get(CONF_HUMIDITY),
                "illuminance": self.cfg.get(CONF_ILLUMINANCE)}

    def _check_sources(self) -> None:
        """Repair issue for entities chosen for this plant that no longer exist."""
        if self.hass.state is not CoreState.running:
            return
        reg = er.async_get(self.hass)
        for key in PLANT_ENTITY_KEYS:
            ent = self.cfg.get(key)
            issue_id = f"missing_entity_{self.subentry_id}_{key}"
            if ent and self.hass.states.get(ent) is None and reg.async_get(ent) is None:
                ir.async_create_issue(
                    self.hass, DOMAIN, issue_id, config_entry_id=self.config_entry.entry_id,
                    config_subentry_id=self.subentry_id, is_fixable=False, severity=ir.IssueSeverity.WARNING,
                    translation_key="missing_entity",
                    translation_placeholders={"plant": self.plant_name, "entity": ent})
            else:
                ir.async_delete_issue(self.hass, DOMAIN, issue_id)

    def _check_location(self, area_id: str | None) -> None:
        """Plant was moved to another room: ask for the details of the new spot."""
        issue_id = f"confirm_location_{self.subentry_id}"
        if area_id and area_id != self.cfg.get(CONF_LOCATION_AREA):
            ir.async_create_issue(
                self.hass, DOMAIN, issue_id, config_entry_id=self.config_entry.entry_id,
                config_subentry_id=self.subentry_id, is_fixable=True, severity=ir.IssueSeverity.WARNING,
                translation_key="confirm_location",
                translation_placeholders={"plant": self.plant_name, "room": self.area_name(area_id) or area_id},
                data={"entry_id": self.config_entry.entry_id, "subentry_id": self.subentry_id})
        else:
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)

    def _dormant(self, now_local: datetime | None = None) -> bool:
        month = (now_local or dt_util.now()).month
        return month not in self.profile.get("growth_months") or self.s.get("health") == "resting"

    def _dli_avg(self) -> float | None:
        h = self.s["dli_hist"]
        return sum(h) / len(h) if len(h) >= 3 else None

    def _rate(self, vpd: float | None, dli: float | None, heat: float = 0.0) -> float:
        return model.drain_pct_per_hour(
            self.profile.get("watering_group"), self.s.get("k", 1.0), vpd, dli,
            float(self.cfg.get(CONF_POT_DIAMETER, 14)), self.cfg.get(CONF_POT_MATERIAL, "plastic"),
            self._dormant(), float(self.profile.get("drain_factor") or 1.0), drain_boost(self.placement, heat))

    # ------------------------------------------------------------ light at the plant
    def _cover_factor(self) -> float:
        ent = self.cfg.get(CONF_COVER)
        st = self.hass.states.get(ent) if ent else None
        if st is None or st.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return 1.0
        pos = st.attributes.get("current_position")
        if pos is not None:
            try:
                return max(0.1, float(pos) / 100)
            except (TypeError, ValueError):
                return 1.0
        return 0.1 if st.state == "closed" else 1.0

    def _grow_ppfd(self) -> float:
        ent = self.cfg.get(CONF_GROW_LIGHT)
        st = self.hass.states.get(ent) if ent else None
        return float(self.cfg.get(CONF_GROW_PPFD) or 0) if st is not None and st.state == STATE_ON else 0.0

    def _light(self, snap: OutdoorSnapshot, lux: float | None, lux_origin: str) -> tuple[float | None, float, str]:
        """(PPFD µmol/m²/s at the plant or None if unknown, transmitted direct sun W/m², light source)."""
        factor = float(self.cfg.get(CONF_LIGHT_FACTOR, 1.0))
        grow = self._grow_ppfd()
        if lux is not None and lux_origin == "plant":                 # a light sensor at the plant
            return model.ppfd_from_lux(lux) + grow, 0.0, "sensor_at_plant"
        if self.placement in OUTDOOR_PLACEMENTS:
            ppfd, _ = solar.plant_ppfd(ghi=snap.ghi, elevation=snap.elevation, azimuth=snap.azimuth, doy=snap.doy,
                                       window_direction=None, transmission=1.0, light_factor=factor, outdoor=True)
            return ppfd + grow, 0.0, "sun_outdoor"
        if self.placement in WINDOW_PLACEMENTS and self.window_direction != "none":
            transmission = float(self.runtime.options.get(CONF_TRANSMISSION, DEFAULT_TRANSMISSION)) / 100
            ppfd, beam = solar.plant_ppfd(ghi=snap.ghi, elevation=snap.elevation, azimuth=snap.azimuth,
                                          doy=snap.doy, window_direction=self.window_direction,
                                          transmission=transmission, light_factor=factor)
            cover = self._cover_factor()
            return ppfd * cover + grow, beam * cover, "sun_window"
        if lux is not None:
            return model.ppfd_from_lux(lux * factor) + grow, 0.0, "room_sensor"
        return (grow if grow else None), 0.0, ("grow_light" if grow else "unknown")

    # ------------------------------------------------------------ update
    async def _async_update_data(self) -> dict[str, Any]:
        now = dt_util.utcnow()
        snap = await self.runtime.outdoor.async_snapshot()
        marks = (self.s.get("location"), self.s["due"], self.s["env_prev"])
        area_id = self.area_id
        fingerprint = location_fingerprint(area_id, self.placement, self.window_direction,
                                           float(self.cfg.get(CONF_LIGHT_FACTOR, 1.0)))
        if self.s.get("location") != fingerprint:
            old_area = (self.s.get("location") or [None])[0]
            apply_move(self.s, now.isoformat(), fingerprint, self.area_name(old_area), self.area_name(area_id))

        auto = self.runtime.detect(area_id)
        self.room = room = self.reader.read(self.runtime.rooms.get(area_id), auto, self._plant_sensors())
        t_room, rh_room, lux = room.temperature.value, room.humidity.value, room.illuminance.value
        if room.window_open:
            self.s.setdefault("window_open_since", now.isoformat())
        else:
            self.s.pop("window_open_since", None)

        # heat load of the radiator below the plant: measured, else estimated from the outdoor temperature
        if room.heat is not None:
            heat_target, heat_origin = room.heat, "thermostat"
        else:
            heat_target, heat_origin = (snap.heating if snap.heating_period else 0.0), "estimated"

        last = _dt(self.s["last_update"]) or now
        gap_h = min(max((now - last).total_seconds() / 3600, 0.0), MAX_GAP_H)
        steps = max(1, int(gap_h / MAX_STEP_H + 0.999))
        dt_h = gap_h / steps

        ppfd, beam, light_src = self._light(snap, lux, room.illuminance.origin)
        offset = float(self.runtime.options.get(CONF_RADIATOR_OFFSET, DEFAULT_RADIATOR_OFFSET))
        dli = self._dli_avg()
        t_loc = rh_loc = vpd = None
        rate = 0.0
        for _ in range(steps):          # one step for a normal 10 minute update
            heat = smooth(self.s.get("heat"), heat_target, dt_h)
            self.s["heat"] = heat
            if self.placement in OUTDOOR_PLACEMENTS:
                t_loc, rh_loc = snap.temperature, snap.humidity
            else:
                t_loc, rh_loc = local_climate(self.placement, t_room, rh_room, snap.temperature, heat, offset, beam)
            vpd = model.vpd_kpa(t_loc, rh_loc) if t_loc is not None and rh_loc is not None else None
            rate = self._rate(vpd, dli, heat)
            self.s["moisture"] = max(0.0, self.s["moisture"] - rate * dt_h)
        if self.placement == "outdoor_exposed" and snap.rain_mm_h:
            self.s["moisture"] = min(100.0, self.s["moisture"] + rain_refill_pct(
                snap.rain_mm_h * gap_h, float(self.cfg.get(CONF_POT_DIAMETER, 14))))

        today = dt_util.now().date().isoformat()
        if today != self.s["dli_day"]:
            if self.s["dli_day"] is not None:
                self.s["dli_hist"] = (self.s["dli_hist"] + [round(self.s["dli_today"], 2)])[-7:]
            self.s["dli_today"], self.s["dli_day"] = 0.0, today
        if ppfd is not None:
            self.s["dli_today"] += ppfd * gap_h * 3600 / 1e6
        self.s["last_update"] = now.isoformat()

        self._check_sources()
        self._check_location(area_id)
        data = self._derive(now, snap, room, t_loc, rh_loc, vpd, self._dli_avg(), rate)
        data.update(room=self.area_name(area_id), area_id=area_id, light_source=light_src,
                    heat=round(self.s["heat"] or 0.0, 2), heat_source=heat_origin,
                    sun_beam_w=round(beam, 1), ppfd=round(ppfd, 1) if ppfd is not None else None)
        self._announce_new_tasks(data)
        changed = marks != (self.s.get("location"), self.s["due"], self.s["env_prev"])
        self._save(SAVE_DELAY_S if changed else ROUTINE_SAVE_S)
        return data

    def _snoozed(self, task: str, now: datetime) -> bool:
        until = _dt(self.s["snooze"].get(task))
        return bool(until and now < until)

    def _conditions(self, snap: OutdoorSnapshot, room: RoomReadings, t_loc: float | None,
                    rh_loc: float | None, dli: float | None) -> dict[str, tuple[bool, bool, str]]:
        """family -> (violated now, clearly fine now (hysteresis), label naming the cause)."""
        p, place = self.profile, self.placement
        heat = self.s.get("heat") or 0.0
        radiator = place == "windowsill_radiator" and heat >= RADIATOR_ACTIVE
        t_room, rh_room, t_out = room.temperature.value, room.humidity.value, snap.temperature
        tmin, tmax, hmin = p.get("temp_min_c"), p.get("temp_max_c"), p.get("humidity_min_pct")
        out: dict[str, tuple[bool, bool, str]] = {}
        # a limit set to null in the care guide means: no reminder for it (the plant tolerates it)
        if t_loc is not None and tmin is not None:
            window_cold = (place in WINDOW_PLACEMENTS and t_room is not None and t_room >= tmin
                           and t_out is not None and t_out < COLD_WINDOW_OUTDOOR_C)
            out["cold"] = (t_loc < tmin, t_loc >= tmin + HYST_TEMP_K, "cold_window" if window_cold else "too_cold")
        if t_loc is not None and tmax is not None:
            hot_by_radiator = radiator and (t_room is None or t_room <= tmax + HYST_TEMP_K)
            out["hot"] = (t_loc > tmax, t_loc <= tmax - HYST_TEMP_K, "radiator_heat" if hot_by_radiator else "too_hot")
        if rh_loc is not None and hmin is not None:
            dry_by_radiator = radiator and (rh_room is None or rh_room >= hmin - HYST_RH)
            out["dry"] = (rh_loc < hmin, rh_loc >= hmin + HYST_RH,
                          "radiator_dry_air" if dry_by_radiator else "air_too_dry")
        if dli is not None and p.get("dli_min"):
            out["dark"] = (dli < p.get("dli_min"), dli >= p.get("dli_min") * 1.1, "too_dark")
        if dli is not None and p.get("dli_max"):
            out["bright"] = (dli > p.get("dli_max"), dli <= p.get("dli_max") * 0.9, "too_much_light")
        since = _dt(self.s.get("window_open_since"))
        open_min = (dt_util.utcnow() - since).total_seconds() / 60 if since else 0.0
        draft = (place not in OUTDOOR_PLACEMENTS and room.window_open and t_out is not None
                 and t_out < COLD_DRAFT_OUTDOOR_C
                 and (open_min >= DRAFT_AFTER_MIN or (place in WINDOW_PLACEMENTS and t_out < FROST_AIRING_C)))
        out["draft"] = (draft, not draft, "cold_draft")
        sun = (place in WINDOW_PLACEMENTS and self.window_direction in SUN_RISK_DIRECTIONS
               and snap.forecast_max is not None and snap.forecast_max >= HEAT_FORECAST_C)
        out["sun"] = (sun, not sun, "heat_sun_risk")
        night = (place in OUTDOOR_PLACEMENTS and tmin is not None and snap.forecast_min is not None
                 and snap.forecast_min < tmin)
        out["night"] = (night, not night, "cold_night_ahead")
        return out

    def _environment(self, now: datetime, conditions: dict[str, tuple[bool, bool, str]]) -> list[str]:
        """Debounced problems: on after ENV_ON_MIN, off after ENV_OFF_MIN, with hysteresis."""
        states: dict[str, dict[str, Any]] = self.s.setdefault("env", {})
        for family in list(states):
            if family not in conditions:
                states.pop(family)
        for family, (violated, fine, label) in conditions.items():
            st = states.setdefault(family, {"active": False, "since": None, "ok_since": None, "label": label})
            if family in INSTANT_FAMILIES:
                st.update(active=violated, label=label, since=None, ok_since=None)
                continue
            if violated:
                st["ok_since"] = None
                st["since"] = st["since"] or now.isoformat()
                st["label"] = label
                if not st["active"] and now - _dt(st["since"]) >= timedelta(minutes=ENV_ON_MIN):
                    st["active"] = True
            elif fine:
                st["since"] = None
                st["ok_since"] = st["ok_since"] or now.isoformat()
                if st["active"] and now - _dt(st["ok_since"]) >= timedelta(minutes=ENV_OFF_MIN):
                    st["active"] = False
            else:                       # inside the hysteresis band: no change
                st["since"] = st["ok_since"] = None
        return [st["label"] for st in states.values() if st["active"]]

    def _derive(self, now: datetime, snap: OutdoorSnapshot, room: RoomReadings, t_loc: float | None,
                rh_loc: float | None, vpd: float | None, dli: float | None, rate: float) -> dict[str, Any]:
        p = self.profile
        group = model.GROUPS[p.get("watering_group")]
        month = dt_util.now().month
        health = self.s["health"]
        hrs = model.hours_until(self.s["moisture"], group.threshold_pct, rate)
        next_water = now + timedelta(hours=min(hrs, 24 * 365))

        # fertilizing (type: interval + season; state: health, repotting)
        in_season = month in p.get("growth_months")
        interval = p.get("fertilize_interval_days") if in_season else p.get("winter_fertilize_interval_days")
        pause: list[str] = []
        if interval is None:
            pause.append("winter_rest")
        if health in ("sick", "resting"):
            pause.append(f"health_{health}")
        lr = _dt(self.s.get("last_repotted"))
        pause_weeks = p.get("repot_fertilize_pause_weeks") or 0
        fert_pause_until = lr + timedelta(weeks=pause_weeks) if lr else None
        if fert_pause_until and now < fert_pause_until:
            pause.append("recently_repotted")
        lf = _dt(self.s.get("last_fertilized"))
        next_fert = lf + timedelta(days=interval) if (lf and interval) else None
        if interval is None:
            next_fert = self._next_season_start()
        if next_fert and fert_pause_until and next_fert < fert_pause_until:
            next_fert = fert_pause_until
        needs_fert = not pause and next_fert is not None and now >= next_fert

        # repotting: due after N years, only announced inside the repot window
        years = p.get("repot_interval_years")
        next_repot = lr + timedelta(days=round(365.25 * years)) if (lr and years) else None
        repot_due = (lr is None) or (next_repot is not None and now >= next_repot)
        needs_repot = repot_due and month in p.get("repot_months") and health != "sick"

        # rotating: only plants at a window
        rot = _dt(self.s.get("last_rotated")) or now
        rot_days = p.get("rotate_interval_days")
        at_window = self.placement in WINDOW_PLACEMENTS and self.window_direction != "none"
        needs_rotate = at_window and bool(rot_days) and now - rot >= timedelta(days=rot_days)

        env = self._environment(now, self._conditions(snap, room, t_loc, rh_loc, dli))
        # calibration safety net: until the first soil feedback, check the soil after 6 weeks at the latest
        lw = _dt(self.s.get("last_watered"))
        calibration_check = None
        if not self.s.get("feedback") and lw is not None:
            calibration_check = lw + timedelta(days=CALIBRATION_CHECK_DAYS)
            next_water = min(next_water, calibration_check)
        check_due = calibration_check is not None and now >= calibration_check
        tasks = {
            "water": self.s["moisture"] <= group.threshold_pct or check_due,
            "fertilize": needs_fert,
            "repot": needs_repot,
            "rotate": needs_rotate,
            "environment": bool(env),
        }
        tasks = {t: (v and not self._snoozed(t, now)) for t, v in tasks.items()}
        status = next((t for t in ["water", "environment", "fertilize", "repot", "rotate"] if tasks[t]), "ok")
        r = lambda v, n=1: round(v, n) if v is not None else None  # noqa: E731
        return {
            "moisture": round(self.s["moisture"], 1), "threshold": group.threshold_pct,
            "drain_pct_day": round(rate * 24, 2), "next_watering": next_water,
            "next_fertilizing": next_fert, "next_repot": next_repot,
            "repot_unknown": lr is None, "fertilize_pause": pause, "environment": env,
            "calibration_check": calibration_check,
            "check_soil": check_due and self.s["moisture"] > group.threshold_pct,
            "vpd": r(vpd, 2), "dli": r(dli, 2), "dli_today": round(self.s["dli_today"], 2),
            "temperature": r(t_loc), "humidity": r(rh_loc),
            "room_temperature": r(room.temperature.value), "room_humidity": r(room.humidity.value),
            "outdoor_temperature": r(snap.temperature), "forecast_max": snap.forecast_max,
            "forecast_min": snap.forecast_min, "k": round(self.s["k"], 3), "tasks": tasks, "status": status,
            "health": health, "dormant": self._dormant(), "data_quality": p.data_quality,
            "recalibrating": self.s.get("recalibrate", 0) > 0, "pot": self.pot_text, "placement": self.placement,
            "window_direction": self.window_direction,
            "last_watered": _dt(self.s["last_watered"]), "last_fertilized": lf, "last_repotted": lr,
        }

    def _next_season_start(self) -> datetime | None:
        """First day of the next growth month (local time)."""
        months = self.profile.get("growth_months") or []
        local = dt_util.now()
        for add in range(1, 13):
            m = (local.month - 1 + add) % 12 + 1
            if m in months:
                y = local.year + ((local.month - 1 + add) // 12)
                return dt_util.as_utc(local.replace(year=y, month=m, day=1, hour=0, minute=0, second=0, microsecond=0))
        return None

    def _announce_new_tasks(self, data: dict[str, Any]) -> None:
        """Fire the care task event for tasks that just became due and for new location problems."""
        if not self._task_listeners:
            # first refresh runs before the event entity exists: announce on the next one
            return
        now = dt_util.utcnow()
        due = {t for t, v in data["tasks"].items() if v and t != "environment"}
        before = set(self.s.get("due", []))   # persisted: no re-announce after restart
        base = {"device_id": self.device_id, "plant": self.plant_name, "room": data.get("room")}
        for task in sorted(due - before):
            self._fire(task, {**base, "details": ["check_soil"] if task == "water" and data["check_soil"] else [],
                              "last_repot_unknown": task == "repot" and data["repot_unknown"],
                              **({"watering_group": self.profile.get("watering_group")} if task == "water" else {})})
        self.s["due"] = sorted(due)
        # location problems: per problem, when it becomes active, at most every ENV_REPEAT_H hours
        active = ({f for f, st in self.s.get("env", {}).items() if st["active"]}
                  if data["tasks"]["environment"] else set())
        previous = set(self.s.get("env_prev", []))
        announced: dict[str, str] = self.s.setdefault("env_announced", {})
        new = [f for f in sorted(active - previous)
               if (last := _dt(announced.get(f))) is None or now - last >= timedelta(hours=ENV_REPEAT_H)]
        if new:
            for f in new:
                announced[f] = now.isoformat()
            self._fire("environment", {**base, "details": [self.s["env"][f]["label"] for f in new],
                                       "last_repot_unknown": False})
        self.s["env_prev"] = sorted(active)

    def _fire(self, task: str, attrs: dict[str, Any]) -> None:
        for listener in list(self._task_listeners):
            listener(task, attrs)

    # ------------------------------------------------------------ actions
    async def async_watered(self, soil_state: str | None = None) -> None:
        await self.async_refresh()
        now = dt_util.utcnow().isoformat()
        group = self.profile.get("watering_group")
        if soil_state:
            recal = self.s.get("recalibrate", 0) > 0
            obs = model.observed_level(group, soil_state)
            alpha = model.LEARN_ALPHA_RECALIBRATE if recal else model.LEARN_ALPHA
            self.s["k"] = model.learn_k(self.s["k"], self.s["moisture"], obs, alpha)
            if recal:
                self.s["recalibrate"] -= 1
            self.s["feedback"] = (self.s["feedback"] + [{
                "t": now, "soil": soil_state, "predicted": round(self.s["moisture"], 1),
                "k": round(self.s["k"], 3)}])[-20:]
        if soil_state in SOIL_NOT_WATERED:   # checked, not watered: the soil is where the user found it
            self.s["moisture"] = model.observed_level(group, soil_state)
            log_event(self.s, now, "checked", soil=soil_state)
        else:
            self.s["moisture"] = 100.0
            self.s["last_watered"] = now
            log_event(self.s, now, "watered", soil=soil_state)
        self.s["snooze"].pop("water", None)
        await self._async_commit()

    async def async_mark(self, what: str) -> None:
        """what: fertilized | rotated."""
        now = dt_util.utcnow().isoformat()
        self.s[f"last_{what}"] = now
        self.s["snooze"].pop({"fertilized": "fertilize", "rotated": "rotate"}[what], None)
        log_event(self.s, now, what)
        await self._async_commit()

    async def async_repotted(self, when: str | None = None, pot_diameter_cm: float | None = None,
                             pot_material: str | None = None, watered: bool = True) -> None:
        """Log repotting. A new pot size/material is stored in the plant settings (no reload)."""
        await self.async_refresh()
        now = dt_util.utcnow()
        when_dt = _dt(to_utc_iso(str(when))) if when else None
        when_dt = min(when_dt or now, now)        # a date in the future means today
        pot_from = self.pot_text
        updates: dict[str, Any] = {}
        if pot_diameter_cm is not None and float(pot_diameter_cm) != float(self.cfg.get(CONF_POT_DIAMETER, 14)):
            updates[CONF_POT_DIAMETER] = float(pot_diameter_cm)
        if pot_material and pot_material != self.cfg.get(CONF_POT_MATERIAL, "plastic"):
            updates[CONF_POT_MATERIAL] = pot_material
        if updates:
            self._async_write_cfg(updates)
        # a watering logged after the repot date is newer information: keep it
        last_w = _dt(self.s.get("last_watered"))
        newer = watered and last_w is not None and last_w > when_dt
        apply_repot(self.s, when_dt.isoformat(), watered=watered, newer_watering=newer,
                    threshold=model.GROUPS[self.profile.get("watering_group")].threshold_pct,
                    pot_from=pot_from, pot_to=self.pot_text)
        if watered and not newer:   # drain from the repot date until now with the new pot
            hours = (now - when_dt).total_seconds() / 3600
            vpd = self.data.get("vpd") if self.data else None
            self.s["moisture"] = max(0.0, 100.0 - self._rate(vpd, self._dli_avg(), self.s.get("heat") or 0.0) * hours)
        await self._async_commit()

    async def async_snooze(self, task: str, hours: float | None = None) -> None:
        h = hours if hours is not None else SNOOZE_DEFAULT_H[task]
        self.s["snooze"][task] = (dt_util.utcnow() + timedelta(hours=h)).isoformat()
        await self._async_commit()

    async def async_set_health(self, health: str) -> None:
        if health != self.s.get("health"):
            log_event(self.s, dt_util.utcnow().isoformat(), "health", health=health)
        self.s["health"] = health
        await self._async_commit()

    async def _async_commit(self) -> None:
        self._save()
        await self.async_refresh()

    def care_guide(self, language: str) -> dict[str, Any]:
        """The care guide of this plant in one language (keys: CARE_GUIDE_ATTRIBUTES)."""
        p = self.profile
        v, t = p.values, p.texts(language)

        def pair(low: str, high: str) -> list[Any] | None:
            return [v[low], v[high]] if v.get(low) is not None and v.get(high) is not None else None

        shown = (*CORE_KEYS, "winter_fertilize_interval_days", "repot_months", "temp_opt_min_c", "temp_opt_max_c",
                 "humidity_opt_min_pct", "humidity_opt_max_pct")
        return {
            "botanical_name": self.botanical or None, "entry": p.species_id,
            "entry_name": p.display_name(language), "match": self.match_level, "summary": t.get("summary"),
            "watering": t.get("watering"), "watering_group": v["watering_group"],
            "water_below_pct": model.GROUPS[v["watering_group"]].threshold_pct,
            "fertilizing": t.get("fertilizing"), "fertilize_months": v["growth_months"],
            "fertilize_interval_days": v["fertilize_interval_days"],
            "winter_fertilize_interval_days": v["winter_fertilize_interval_days"],
            "temperature": t.get("temperature"), "temperature_optimal_c": pair("temp_opt_min_c", "temp_opt_max_c"),
            "temperature_limits_c": [v["temp_min_c"], v["temp_max_c"]],
            "humidity": t.get("humidity"), "humidity_optimal_pct": pair("humidity_opt_min_pct", "humidity_opt_max_pct"),
            "humidity_alert_below_pct": v["humidity_min_pct"],
            "light": t.get("light"), "repotting": t.get("repotting"),
            "repot_interval_years": v["repot_interval_years"], "repot_months": v["repot_months"],
            "toxicity": t.get("toxicity"),
            "toxic_to": {g: p.toxicity.get(g, "unknown") for g in TOXICITY_GROUPS} if p.toxicity else None,
            "propagation": t.get("propagation"), "tips": list(t.get("tips") or []),
            "problems": [dict(x) for x in t.get("problems") or []],
            "value_quality": {k: p.quality.get(k, "default") for k in shown}, "notes": p.notes,
            "reviewed": p.reviewed, "approved_by": p.approved_by,
            "sources": [{"id": s.get("id"), "title": s.get("title"), "url": s.get("url")} for s in p.sources],
        }

    def diagnostics(self) -> dict[str, Any]:
        p, room = self.profile, self.room
        return {"config": self.cfg, "state": self.s, "area_id": self.area_id,
                "room_sources": {
                    "origin": room.origin if room else None,
                    "temperature": room.temperature.sources if room else [],
                    "humidity": room.humidity.sources if room else [],
                    "illuminance": room.illuminance.sources if room else [],
                    "window_contacts": room.windows if room else [],
                    "heating": room.heat_sources if room else []},
                "identity": {"botanical_name": self.botanical, "care_guide_entry": self.species_id,
                             "match_level": self.match_level},
                "profile": {"species_id": p.species_id, "values": p.values, "quality": p.quality,
                            "notes": p.notes, "agreeing_sources": p.agreeing, "data_quality": p.data_quality},
                "unavailable_sources": sorted(self.reader.unavailable)}


__all__ = ["PlantCoordinator", "to_utc_iso"]
