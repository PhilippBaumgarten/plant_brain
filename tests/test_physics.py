"""Sun, window light, microclimate above a radiator and sensor classification (no Home Assistant needed)."""
from datetime import datetime, timezone

import pytest

from tests._pure import classify as cl, microclimate as mc, model, solar

SITE = (50.0, 8.0)   # neutral reference point in Central Europe


def test_sun_position_central_europe():
    el, az = solar.sun_position(datetime(2026, 12, 21, 11, 26, tzinfo=timezone.utc), *SITE)
    assert 15.5 < el < 17.5 and 175 < az < 185          # winter solstice noon: low sun in the south
    el, _ = solar.sun_position(datetime(2026, 6, 21, 11, 30, tzinfo=timezone.utc), *SITE)
    assert 62 < el < 65
    el, _ = solar.sun_position(datetime(2026, 12, 21, 22, 0, tzinfo=timezone.utc), *SITE)
    assert el < 0


def test_clouds_reduce_light_and_night_is_dark():
    assert solar.ghi_from_cloud(30, 1.0) < solar.ghi_from_cloud(30, 0.5) < solar.ghi_from_cloud(30, 0.0)
    assert solar.ghi_from_cloud(-5, 0.0) == 0.0


@pytest.mark.parametrize("direction", ["north", "east", "west"])
def test_south_window_gets_most_winter_sun_at_noon(direction):
    el, az = solar.sun_position(datetime(2026, 12, 21, 11, 26, tzinfo=timezone.utc), *SITE)
    ghi = solar.ghi_from_cloud(el, 0.1)
    south, beam = solar.plant_ppfd(ghi=ghi, elevation=el, azimuth=az, doy=355, window_direction="south",
                                   transmission=0.7, light_factor=1.0)
    other, other_beam = solar.plant_ppfd(ghi=ghi, elevation=el, azimuth=az, doy=355, window_direction=direction,
                                         transmission=0.7, light_factor=1.0)
    assert south > other and beam > 0 and other_beam == 0


def test_overcast_light_is_diffuse_and_equal_for_all_directions():
    el, az = solar.sun_position(datetime(2026, 12, 21, 11, 26, tzinfo=timezone.utc), *SITE)
    ghi = solar.ghi_from_cloud(el, 1.0)
    vals = [solar.plant_ppfd(ghi=ghi, elevation=el, azimuth=az, doy=355, window_direction=d, transmission=0.7,
                             light_factor=1.0)[0] for d in ("south", "north")]
    assert abs(vals[0] - vals[1]) / vals[0] < 0.1


def test_radiator_makes_the_sill_warmer_and_drier():
    room_t, room_rh, out_t = 19.0, 50.0, 0.0
    t_sill, rh_sill = mc.local_climate("windowsill", room_t, room_rh, out_t, heat=0.6)
    t_rad, rh_rad = mc.local_climate("windowsill_radiator", room_t, room_rh, out_t, heat=0.6)
    t_room, rh_room = mc.local_climate("room", room_t, room_rh, out_t, heat=0.6)
    assert t_sill < t_room == 19.0 < t_rad                 # cold pane vs warm air from below
    assert rh_rad < rh_room < rh_sill                       # same water, warmer air: lower RH
    assert model.vpd_kpa(t_rad, rh_rad) > model.vpd_kpa(t_room, rh_room)
    assert mc.drain_boost("windowsill_radiator", 1.0) == pytest.approx(1.25)
    assert mc.drain_boost("windowsill", 1.0) == 1.0
    # radiator off: only the cold pane remains
    assert mc.local_climate("windowsill_radiator", room_t, room_rh, out_t, heat=0.0) == (t_sill, rh_sill)


def test_heat_load_from_outdoor_and_lag():
    assert mc.heating_from_outdoor(20) == 0.0 and mc.heating_from_outdoor(-12) == 1.0
    assert 0.4 < mc.heating_from_outdoor(0) < 0.6
    v = mc.smooth(0.0, 1.0, 0.5)
    assert 0.5 < v < 0.7 and mc.smooth(None, 0.3, 0.1) == 0.3


def test_rain_fills_small_pots_faster():
    assert mc.rain_refill_pct(5, 10) > mc.rain_refill_pct(5, 30) > 0


E = cl.EntityInfo


def test_device_classes():
    hue = [E("binary_sensor.m", "binary_sensor", "motion"), E("sensor.t", "sensor", "temperature"),
           E("sensor.l", "sensor", "illuminance"), E("sensor.b", "sensor", "battery", "diagnostic")]
    tado = [E("climate.r", "climate"), E("sensor.h", "sensor", "humidity"), E("sensor.p", "sensor", None)]
    window = [E("binary_sensor.w", "binary_sensor", "window"), E("sensor.t", "sensor", "temperature")]
    plug = [E("switch.p", "switch"), E("sensor.w", "sensor", "power"), E("sensor.t", "sensor", "temperature")]
    climate_only = [E("sensor.t", "sensor", "temperature"), E("sensor.h", "sensor", "humidity"),
                    E("sensor.b", "sensor", "battery")]
    nas = [E("sensor.t", "sensor", "temperature"), E("sensor.v", "sensor", None), E("binary_sensor.s", "binary_sensor", "safety")]
    assert cl.classify_device(hue) == "multisensor"
    assert cl.classify_device(tado) == "thermostat"
    assert cl.classify_device(window) == "contact"
    assert cl.classify_device(plug) == "actuator"
    assert cl.classify_device(climate_only) == "climate_sensor"
    assert cl.classify_device(nas) == "other"
    assert set(cl.DEFAULT_SOURCE_CLASSES) == {"multisensor", "thermostat", "climate_sensor"}


def test_combine_weights_and_outliers():
    assert cl.combine([(20.0, 1.0), (22.0, 0.5)], 3.0) == pytest.approx(20.6667, abs=1e-3)
    assert cl.combine([(20.0, 1.0), (20.4, 1.0), (31.0, 1.0)], 3.0) == pytest.approx(20.2)
    assert cl.combine([], 3.0) is None


def test_window_contact_detection():
    assert cl.is_window_contact("window", "x") and cl.is_window_contact("opening", "x")
    assert cl.is_window_contact("door", "binary_sensor.fenster_kueche")
    assert not cl.is_window_contact("door", "binary_sensor.front_door")
