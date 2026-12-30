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
GBIF_MATCH_URL: Final = "https://api.gbif.org/v2/species/match"
GBIF_TIMEOUT_S: Final = 10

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
CONF_RADIATOR_OFFSET: Final = "radiator_offset"      # K
SECTION_OUTDOOR: Final = "outdoor_sensors"
SECTION_DETECTION: Final = "room_detection"
SECTION_PHYSICS: Final = "physics"
OUTDOOR_SENSOR_KEYS: Final = (CONF_OUT_TEMP, CONF_OUT_HUMIDITY, CONF_IRRADIANCE, CONF_CLOUD, CONF_PRECIP)
HUB_ENTITY_KEYS: Final = (CONF_WEATHER, CONF_SUN, *OUTDOOR_SENSOR_KEYS)
DEFAULT_TRANSMISSION: Final = 70
DEFAULT_HEATING_LIMIT: Final = 15.0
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
CONF_TAXON: Final = "taxon"                   # result of the online name check
CONF_SPECIES: Final = "species"               # optional manual species-file override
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

ATTR_PLANT: Final = "plant"

PLACEMENT_OPTIONS: Final = PLACEMENTS
POT_MATERIALS: Final = ["plastic", "glazed_ceramic", "terracotta", "glass", "self_watering"]
WINDOW_DIRECTIONS: Final = ["none", "north", "northeast", "east", "southeast", "south", "southwest", "west",
                            "northwest"]
SUN_RISK_DIRECTIONS: Final = frozenset({"south", "southwest", "west"})
SOIL_STATES: Final = ["wet", "moist", "dry", "bone_dry"]
HEALTH_STATES: Final = ["healthy", "stressed", "sick", "resting"]
TASKS: Final = ["water", "fertilize", "repot", "rotate", "environment"]
ENVIRONMENT_CODES: Final = ["too_cold", "cold_window", "too_hot", "radiator_heat", "air_too_dry",
                            "radiator_dry_air", "too_dark", "too_much_light", "cold_draft", "heat_sun_risk",
                            "cold_night_ahead"]
SNOOZE_DEFAULT_H: Final = {"water": 12, "fertilize": 72, "repot": 24 * 14, "rotate": 72, "environment": 24}
