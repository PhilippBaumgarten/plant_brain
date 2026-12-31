"""Constants for PlantBrain."""
from __future__ import annotations

from typing import Final

from .microclimate import PLACEMENTS

DOMAIN: Final = "plant_brain"
STORAGE_VERSION: Final = 1
UPDATE_MINUTES: Final = 10
OUTDOOR_CACHE_MINUTES: Final = 5
FORECAST_CACHE_MINUTES: Final = 60
HEAT_FORECAST_C: Final = 30.0       # start value: hot day for a south/west window
COLD_DRAFT_OUTDOOR_C: Final = 10.0
COLD_WINDOW_OUTDOOR_C: Final = 5.0
RADIATOR_ACTIVE: Final = 0.3        # heat load from which the radiator counts as the cause
SPECIES_MAX_BYTES: Final = 262_144

SUBENTRY_PLANT: Final = "plant"
SUBENTRY_ROOM: Final = "room"

# ---------------------------------------------------------------- global settings (hub options)
CONF_WEATHER: Final = "weather_entity"
CONF_SUN: Final = "sun_entity"
CONF_OUT_TEMP: Final = "outdoor_temperature_sensor"
CONF_OUT_HUMIDITY: Final = "outdoor_humidity_sensor"
CONF_IRRADIANCE: Final = "irradiance_sensor"
CONF_CLOUD: Final = "cloud_coverage_sensor"
CONF_PRECIP: Final = "precipitation_sensor"
CONF_SOURCE_CLASSES: Final = "source_classes"
CONF_TRANSMISSION: Final = "window_transmission"     # %
CONF_HEATING_LIMIT: Final = "heating_limit"          # °C
CONF_RADIATOR_OFFSET: Final = "radiator_offset"      # °C above the room
CONF_CLEAR_STATISTICS: Final = "clear_statistics"    # delete the statistics of deleted plants
DEFAULT_CLEAR_STATISTICS: Final = True
SECTION_OUTDOOR: Final = "outdoor_sensors"
SECTION_DETECTION: Final = "room_detection"
SECTION_PHYSICS: Final = "physics"
OUTDOOR_SENSOR_KEYS: Final = (CONF_OUT_TEMP, CONF_OUT_HUMIDITY, CONF_IRRADIANCE, CONF_CLOUD, CONF_PRECIP)
HUB_ENTITY_KEYS: Final = (CONF_WEATHER, CONF_SUN, *OUTDOOR_SENSOR_KEYS)
DEFAULT_TRANSMISSION: Final = 70
DEFAULT_HEATING_LIMIT: Final = 15.0
# hub sensors renamed after a release: old key -> (new key, {old name: new name} as entity ID slugs of the
# English and the German name, so a generated entity ID can follow the new name)
RENAMED_HUB_SENSORS: Final = {
    "heating_demand": ("estimated_heating_power",
                       {"heating_demand": "estimated_heating_power", "heizbedarf": "geschatzte_heizleistung"}),
}
DEFAULT_RADIATOR_OFFSET: Final = 6.0

# ---------------------------------------------------------------- room (sub-entry, once per area)
CONF_AREA: Final = "area"
CONF_ROOM_TEMP: Final = "temperature_sources"
CONF_ROOM_HUMIDITY: Final = "humidity_sources"
CONF_ROOM_LUX: Final = "illuminance_sources"
CONF_ROOM_WINDOWS: Final = "window_contacts"
CONF_ROOM_HEATING: Final = "heating_sources"
ROOM_KEYS: Final = (CONF_ROOM_TEMP, CONF_ROOM_HUMIDITY, CONF_ROOM_LUX, CONF_ROOM_WINDOWS, CONF_ROOM_HEATING)

# ---------------------------------------------------------------- plant (sub-entry)
CONF_BOTANICAL: Final = "botanical_name"
CONF_DISPLAY_NAME: Final = "display_name"     # flow field only; stored as the sub-entry title
CONF_TAXON: Final = "taxon"                   # 0.1-0.4 online name check: dropped when a plant is changed
CONF_SPECIES: Final = "species"               # optional manual care guide entry
CONF_LOCATION_AREA: Final = "location_area"   # room for which the spot details were confirmed
CONF_PLACEMENT: Final = "placement"
CONF_WINDOW_DIRECTION: Final = "window_direction"
CONF_LIGHT_FACTOR: Final = "light_factor"
CONF_COVER: Final = "cover_entity"
CONF_GROW_LIGHT: Final = "grow_light"
CONF_GROW_PPFD: Final = "grow_light_ppfd"
CONF_TEMP: Final = "temperature_sensor"       # sensors standing AT the plant (optional)
CONF_HUMIDITY: Final = "humidity_sensor"
CONF_ILLUMINANCE: Final = "illuminance_sensor"
CONF_POT_DIAMETER: Final = "pot_diameter_cm"
CONF_POT_MATERIAL: Final = "pot_material"
CONF_WATERING_GROUP: Final = "watering_group"
CONF_STRICT: Final = "strict_verification"
CONF_LAST_WATERED: Final = "last_watered"
CONF_LAST_FERTILIZED: Final = "last_fertilized"
CONF_LAST_REPOTTED: Final = "last_repotted"
CONF_REPOT_DATE: Final = "date"
CONF_WATERED: Final = "watered"
SECTION_PLANT_SENSORS: Final = "plant_sensors"
SECTION_LIGHT: Final = "light_extras"
SECTION_ADVANCED: Final = "advanced"

DATE_KEYS: Final = (CONF_LAST_WATERED, CONF_LAST_FERTILIZED, CONF_LAST_REPOTTED)
PLANT_SENSOR_KEYS: Final = (CONF_TEMP, CONF_HUMIDITY, CONF_ILLUMINANCE)
LIGHT_KEYS: Final = (CONF_COVER, CONF_GROW_LIGHT, CONF_GROW_PPFD)
PLANT_ENTITY_KEYS: Final = (*PLANT_SENSOR_KEYS, CONF_COVER, CONF_GROW_LIGHT)
SPOT_KEYS: Final = (CONF_PLACEMENT, CONF_WINDOW_DIRECTION, CONF_LIGHT_FACTOR, *PLANT_SENSOR_KEYS, *LIGHT_KEYS)
CARE_KEYS: Final = (CONF_WATERING_GROUP, CONF_STRICT, CONF_SPECIES, CONF_POT_DIAMETER, CONF_POT_MATERIAL)


PLACEMENT_OPTIONS: Final = PLACEMENTS
POT_MATERIALS: Final = ["plastic", "glazed_ceramic", "terracotta", "glass", "self_watering"]
WINDOW_DIRECTIONS: Final = ["none", "north", "northeast", "east", "southeast", "south", "southwest", "west",
                            "northwest"]
SUN_RISK_DIRECTIONS: Final = frozenset({"south", "southwest", "west"})
# soil feedback: what the soil was like at the check depth of the watering group, from wet to dried out
SOIL_STATES: Final = ["wet", "still_moist", "dry", "bone_dry"]
SOIL_NOT_WATERED: Final = frozenset({"wet", "still_moist"})   # checked only, not watered
HEALTH_STATES: Final = ["healthy", "stressed", "sick", "resting"]
# care guide view (attributes of the care profile sensor and response of the get_care_guide action);
# none of it goes into the recorder
CARE_GUIDE_ATTRIBUTES: Final = (
    "botanical_name", "entry", "entry_name", "match", "summary",
    "watering", "watering_group", "water_below_pct",
    "fertilizing", "fertilize_months", "fertilize_interval_days", "winter_fertilize_interval_days",
    "temperature", "temperature_optimal_c", "temperature_limits_c",
    "humidity", "humidity_optimal_pct", "humidity_alert_below_pct",
    "light", "repotting", "repot_interval_years", "repot_months",
    "toxicity", "toxic_to", "propagation", "tips", "problems",
    "value_quality", "notes", "reviewed", "approved_by", "sources",
)
TASKS: Final = ["water", "fertilize", "repot", "rotate", "environment"]
SNOOZE_DEFAULT_H: Final = {"water": 12, "fertilize": 72, "repot": 24 * 14, "rotate": 72, "environment": 24}
