# Changelog

## 0.5.0
**Breaking:** the online name check is gone, and the soil feedback value `moist` is now `still_moist` (see below).

- Adding a plant: the botanical name is free text, as on the label (like `Aglaonema Crete Flame`, no quotes
  needed). Nothing is checked online any more and no name is rejected; the GBIF name check, its questions about
  synonyms and spelling and the name format errors are removed. The last form shows the care guide entry that was
  found (or `-` when there is none).
- Care guide (German: *Pflegebibel*): an entry now also holds texts in German and English on watering,
  fertilizing, temperature, humidity, light and location, repotting, toxicity, propagation, tips and a problem
  table (symptom, cause, fix), the toxicity for cats, dogs, horses and people, aliases (like *Bogenhanf*) and the
  optimal temperature and humidity range. A limit set to `null` with two sources means no reminder, for example no
  dry-air warning for plants that tolerate dry room air.
- New bundled entries *Aglaonema* (genus, also for cultivars like *Crete Flame*) and *Echeveria pulidonis*;
  *Phalaenopsis* and *Dracaena trifasciata* researched again with more sources and full texts.
- Source rule: a value is confirmed when 2 sources from different websites agree; shop and magazine pages count
  too (a specialist source is no longer required). When two equally large groups of sources agree, the more
  cautious value is used.
- Matching: an entry fits when one of its names (botanical name, synonym, common name, alias) is the entered name
  or its first words; the longest name wins. A plant
  without an entry works like any other plant; when an entry arrives later, the plant uses it after a restart or
  `reload_knowledge`.
- The diagnostic sensor *Data quality* is now called *Care profile* (*Pflegeprofil*): *Confirmed*, *Disputed*,
  *Partly defaults* or *Not in the care guide*. Its attributes hold the care guide of the plant in the language of
  Home Assistant, the same for every plant, and are not stored in the history. The entity keeps its ID.
- New action `plant_brain.get_care_guide` returns the care guide of a plant; the README has a dashboard card that
  compares all plants.
- Deleting a plant also deletes its long-term statistics, and removing PlantBrain deletes all of its statistics,
  so no orphaned statistics stay behind and a new plant with the same name starts a fresh history. New global
  setting *Delete statistics of deleted plants* (on by default). Statistics of plants deleted earlier stay;
  delete them under Settings → Tools → Statistics.
- Fixed: *Plants to water* on the PlantBrain device followed a plant one update late, so it could show a plant
  as thirsty for up to 10 minutes after it was watered.
- Fixed: a plant moved outside into the rain with the placement select uses the rain at once, not after a restart.
- A care guide entry that cannot be read (a file of your own or an import) is skipped with a log message instead
  of stopping PlantBrain; entries are checked completely when they are loaded.
- Less load on the storage: the state of a plant is written once per hour instead of every 10 minutes (actions,
  new tasks and moves within 30 seconds, everything when Home Assistant stops), and attributes that change with
  every update stay out of the recorder.
- `plant_brain.import_species` reads the whole download: files larger than one network chunk (like the bundled
  entries of about 18 KB) were cut off and rejected as invalid.
- The repair *a sensor of … is missing* goes away once the sensor is removed from the room (one repair per room
  and sensor type, listing the missing entities).
- A name also finds its entry by a common name followed by a cultivar, like `Snake plant Laurentii`.
- Notification blueprint: optional Workday sensor; on days off the watering round comes at a second time
  (default 09:30). Re-import the blueprint to get it.
- Plants set up with an earlier version keep their name; the stored name check result is dropped the next time
  the name is changed.
- Global settings: *Warm air above the radiator* is shown in °C (how much warmer than the room), like every
  other temperature in PlantBrain, instead of K. The value stays the same (default 6).
- *Outdoor light* on the PlantBrain device is a diagnostic entity and off by default: with an irradiance sensor
  (like DWD "Sun irradiance") it only repeated that value. Existing installations keep it; turn it off in the
  entity settings if you do not need it. Its sources are also in the diagnostics download.
- *Heating demand* on the PlantBrain device is now called *Estimated heating power* (also in German), like the
  heating power a thermostat reports. The entity keeps its history; its entity ID follows
  the new name unless you changed it yourself.
- Soil feedback follows the finger test of gardening guides and other plant apps: *Still wet – not watered*,
  *Still moist – not watered* (new: checked, the next reminder comes about two days later), *Dry – watered*,
  *Dried out – watered* (was *Bone dry*). *Moist, watered anyway* is gone; the action value `moist` is replaced by
  `still_moist`, so automations that sent `moist` need the new value.
- The check depth of each watering group is shown where you choose the group and in the watering notification
  (for example *water when the top 3 cm are dry*, for orchids *when the roots are silvery grey*); the care task
  event has a new attribute `watering_group`. The notification buttons are *Dry*, *Still moist* and *Dried out*.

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
