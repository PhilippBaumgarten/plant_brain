# Changelog

## 0.4.1
- Published on GitHub: owner, documentation and issue tracker point to
  `https://github.com/PhilippBaumgarten/plant_brain`.
- Release workflow (run by hand): version from `manifest.json`, notes from this file, zip for manual installation.
- Bug report form for issues; `.gitignore`.
- Tests use a neutral reference location.
- The name is written PlantBrain everywhere users see it (Home Assistant, Marketplace, README); the domain stays
  `plant_brain`. The hub device of a new setup is called PlantBrain, so its entity IDs start with `plantbrain_`.
- Fixed for hassfest: the plant picker of the actions filters by integration only (the device filter has no
  model ID); choosing the PlantBrain hub instead of a plant gives a clear error. Section icons only in the
  setup and options dialogs (Home Assistant has none for sub-entry dialogs).
- Tests use `pytest-homeassistant`, the official test package of Home Assistant (the former
  `pytest-homeassistant-custom-component` stopped at Home Assistant 2026.10 and no longer works).
- Fixed in the plant dialog: the light factor field had an empty unit, which Home Assistant 2026.12 rejects, so the
  dialog stopped after the name. Selector settings are now only passed when they have a value.
- The room dialog no longer fails while PlantBrain is still starting. A single word like "Orchid" now gets the hint
  to add the species.
- Tests find entities by their unique ID instead of a fixed entity ID and report what failed during setup.
- Fixed: changing the placement select (or repotting) reloaded PlantBrain. Home Assistant runs the update
  listener right inside the settings update, so the internal check value is now set before the write.

## 0.4.0
- One PlantBrain entry (like Battery Notes or Hue): global settings for weather, sun, outdoor sensors, the rules for
  room sensors and physics start values. Plants are config sub-entries (Add plant), each with its own device.
  Rooms can optionally be pinned once as sub-entries (Pin room sensors), pre-filled from the automatic detection.
- Room sensors by device type: multisensors, thermostats (like Tado) and climate sensors are used. Door and window
  contacts, plugs, switches, lights and other devices are excluded from the climate; contacts still drive the draft
  warning. Several sources are averaged, a thermostat counts half, outliers are dropped.
- Placement in the room: in the room, near a window, windowsill, windowsill above a radiator, outside sheltered or
  in the rain. Microclimate at the plant: warm, dry air above an active radiator (heating power or heating/idle of
  the thermostat, else estimated from the outdoor temperature), cold window pane, sun on the sill. A placement select
  entity moves a plant on the spot without a reload.
- Sun and weather: sun position (sun integration or computed), global radiation (DWD sensor or clear sky x cloud
  cover), light through the window by direction (8 directions), glass transmission, blinds and grow lights.
- Location problems are debounced (60 min on, 120 min off, hysteresis) and announced per problem at most every
  3 days; new codes `cold_window`, `radiator_heat`, `radiator_dry_air`, `cold_night_ahead`.
- Until the first soil feedback, PlantBrain asks to check the soil at the latest 6 weeks after watering.
- New entities: temperature, humidity and light at the plant, radiator heat, placement; hub: plants to water,
  outdoor light, heating demand. Actions address plants by device.
- Fix: the task listeners no longer overwrite the listener table of the update coordinator (would have broken
  entity updates in 0.3.0).
- Bundled care files (sources checked, see `knowledge/`): Phalaenopsis (genus), Dracaena trifasciata.
- Breaking: config entry version 3. Versions 0.1 to 0.3 were never released; remove old entries before installing.

## 0.3.0
- All texts in English; user interface in English and German. Notification blueprint with a language setting.
- Precise plant identification: required botanical name (species, subspecies, cultivar or genus hybrid; genus only
  and "sp." are rejected), online check against the GBIF plant name index (synonyms, spelling, family), separate
  friendly name that can be changed without changing entity IDs.
- Species files are matched by botanical name: exact, synonym or accepted name, species of a cultivar, genus file.
  New fields `rank`, `synonyms`, `repot_fertilize_pause_weeks`.
- Moving: the room is the area of the plant device. Room sensors are found automatically (median of several);
  soil moisture, learning factor and care dates are kept, light history and rotation restart, faster re-learning.
  Fixable repair issue asks for window direction and light factor of the new spot.
- Repotting: dialog and action with date, new pot size and material, watered or not. Fertilizer pause, partial reset
  of the learning factor, care history.
- Options as a menu: name and species, location details, repot, care settings and pot.
- Home Assistant conventions of December 2026: setup, unload and migration return None
  (`async_unload_platforms_or_raise`), device registered with `async_get_or_create_from_info`, in-place entity ID
  changes (`async_entity_id_changed`), config entry version 2 with migration from 0.1/0.2.

## 0.2.0
- Alignment with the Home Assistant guidelines (December 2026): probatio instead of voluptuous, OptionsFlowWithReload,
  translations only in translations/, data_description for all fields, icons.json, translated errors,
  PARALLEL_UPDATES, diagnostics, repair issues with config_entry_id, event entity instead of bus events, brand images.
- Source verification inside the integration, species import over https, heat warning from the forecast.

## 0.1.0
- First version.
