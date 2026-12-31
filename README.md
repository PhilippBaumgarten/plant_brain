# PlantBrain

*Integration domain: `plant_brain` (repository, folder and action names).*

Houseplant care for Home Assistant **without sensors in the pot**. PlantBrain estimates the soil moisture of each
plant from the climate **at the plant** (room sensors, radiator, window pane, sun through the window), the pot and
the season, learns from your feedback and reminds you to water, fertilize, repot and rotate. Care values per
plant come from a **care guide** (German: *Pflegebibel*) in which every value must be confirmed by at least two
websites that agree; each entry also explains watering, feeding, temperature, humidity, light, repotting,
toxicity, propagation and common problems in English and German.

PlantBrain connects to no device and no cloud service: it only uses entities you already have
(`iot_class: calculated`). Nothing is sent online (see [Privacy](#privacy)).

## Languages
The user interface is available in **English and German** (`translations/en.json`, `translations/de.json`). Home
Assistant shows the language of each user's profile. The notification blueprint has a language setting
(English or German).

## Requirements
- Home Assistant **2026.12** or newer
- Areas for your rooms, with multisensors, climate sensors or thermostats in them
- Recommended: a weather entity and the sun integration

<!-- ha-marketplace:exclude-start -->
## Installation
**Marketplace (recommended):** Settings → Marketplace → ⋮ → *Custom repositories*, add
`https://github.com/PhilippBaumgarten/plant_brain` with the type *Integration*, install **PlantBrain**, restart
Home Assistant. New versions then appear as updates.

**Manual:** download `plant_brain.zip` from the latest
[release](https://github.com/PhilippBaumgarten/plant_brain/releases), unpack it to
`/config/custom_components/plant_brain/` and restart.
<!-- ha-marketplace:exclude-end -->

## How it is organised
**One entry with global settings, and the plants inside it.**

| Level | What it holds | Where |
|---|---|---|
| **PlantBrain** (one entry) | Weather, sun, outdoor sensors, which devices may tell a room's climate, physics start values | Settings → Devices & services → PlantBrain → **Configure** |
| **Plant** (sub-entry, one per plant) | Botanical name, friendly name, room, placement, window, pot, care history | PlantBrain page → **Add plant**; per plant ⋮ → **Change plant** |
| **Room** (sub-entry, optional) | The climate sources of one room, if the automatic detection is not right | PlantBrain page → **Pin room sensors** |

Each plant is a device (in its room) linked to the PlantBrain device. You never enter room sensors per plant.

## Setup
Settings → Devices & services → Add integration → **PlantBrain**. The first dialog shows the global settings;
the defaults are fine for most homes. Then *Add plant* opens right away:

1. **Name the plant**: botanical name and friendly name (see [Naming a plant](#naming-a-plant)).
2. **Location**: room, placement, window direction, optional light factor, optional sensors at the plant, blinds
   and grow light.
3. **Pot and care history**: pot diameter and material, last watering, fertilizing and repotting (optional).

### Global settings
| Field | Meaning |
|---|---|
| Weather | Forecast for heat and frost warnings, outdoor temperature and humidity. Default: found automatically, else `weather.home` |
| Sun | Sun position for the light at each window. Empty: calculated from the home location |
| Outdoor sensors (collapsed) | Own outdoor temperature/humidity, sun irradiance (W/m²), cloud cover, precipitation. Empty: irradiance and cloud cover sensors on the device of the weather entity are found automatically |
| Room sensors (collapsed) | Device types that may tell a room's climate. Default: multisensors, thermostats, climate sensors |
| Delete statistics of deleted plants | On (default): deleting a plant also deletes its long-term statistics, and removing PlantBrain deletes all of its statistics. Off: Home Assistant keeps them (Settings → Tools → Statistics lists them as no longer provided) |
| Physics (collapsed) | Light through the glass (70 %), heating limit temperature (15 °C), warm air above a radiator (6 °C warmer than the room) |

## Room sensors: which devices count
Many devices report a temperature, but only some measure the room. PlantBrain classifies every device in the area
of the plant by the entities it has:

| Device type | Recognised by | Used for |
|---|---|---|
| Multisensor | Motion/occupancy/presence plus temperature, humidity or light | Temperature, humidity, light |
| Thermostat | A climate entity | Temperature (counts half: it sits at the radiator), humidity, **radiator heat** (heating power % or heating/idle) |
| Climate sensor | Only climate or air-quality readings | Temperature, humidity, light |
| Door or window contact | A door/window/opening sensor | **Never** for temperature (it measures the cold frame). The open state drives the draft warning |
| Plug, switch, light | Switches, lights, power metering | Never (chip temperature) |
| Other | Everything else | Never |

Diagnostic and disabled entities are ignored. Several sources are averaged; with three or more, a value far from
the others is dropped. If the detection is not right for a room, **Pin room sensors** once for that room: the form
is pre-filled with what the detection found and lists the devices of the room with their type. Pinned sensors apply
to all plants in the room. Devices without an area are not found: give them an area.

## Placement and microclimate
The room sensors measure the room. The plant may live in another climate:

| Placement | Climate at the plant |
|---|---|
| In the room | Room values |
| Near a window (1–2 m) | Slightly colder on cold days, some sun |
| Windowsill | Colder on cold nights (glass), warmer in direct sun |
| **Windowsill above a radiator** | While the radiator heats, warm air rises past the plant: warmer, and **much drier** (same water content, higher temperature), the pot dries faster |
| Outside, sheltered / in the rain | Outdoor temperature and humidity; rain refills the pot; frost warning from the forecast |

The radiator heat comes from the thermostat of the room (heating power in %, or heating/idle) and is smoothed,
because a radiator stays warm after the valve closes. Without a thermostat it is estimated from the outdoor
temperature during the heating season. The select entity **Placement** of each plant changes the placement on the
spot, like taking a plant off the radiator for the winter.

## Sun and light
Light at a window is calculated from the sun position, the global radiation (from an irradiance sensor,
or clear sky × cloud cover) and the direction of the window (8 directions): direct sun only
when the sun is in front of the window, diffuse light from the sky and the ground, minus the glass. The light factor
corrects for shade (curtain, tree, balcony above); leave it empty for the typical value of the placement. A blind
reduces the light, a grow light adds its strength while it is on. Plants in the room (no window) use the room's
light sensor. Plants with a light sensor of their own use it.

## Naming a plant
Enter the **botanical name** as it is on the label or as you identified the plant, like `Aglaonema Silver Bay`,
`Phalaenopsis hybrid` or `Dracaena trifasciata`. It is free text: nothing is checked online and nothing is
rejected. Quotes, capital letters, extra spaces and `x` or `×` do not matter. The **friendly name** (like *Silver
Bay*) is separate; leave it empty to use the common name from the care guide in your language or the botanical
name. You can rename the plant any time under **Change plant → Name and species**: the device name changes,
**entity IDs stay the same**, so automations keep working.

**Finding the care guide entry.** An entry fits when one of its names (botanical name, synonym, common name or
alias) is the name you entered or its first words; the longest name wins:

| You enter | Entry |
|---|---|
| `Dracaena trifasciata`, `Sansevieria trifasciata`, `Snake plant` | *Dracaena trifasciata* (the whole name) |
| `Sansevieria trifasciata 'Laurentii'`, `Snake plant Laurentii` | *Dracaena trifasciata* (a cultivar finds its species) |
| `Aglaonema Silver Bay`, `Phalaenopsis hybrid` | *Aglaonema*, *Phalaenopsis* (entries written for a whole genus) |
| `Dracaena marginata` | none: one species never stands in for another species of its genus |
| any name, with an entry chosen under care settings → *Care guide entry* | the chosen entry |

Without an entry, the values of the chosen watering group and the defaults apply, and *Care profile* shows *Not in
the care guide*.

The last form of **Add plant** shows the entry that was found. A plant without an entry works like any other
plant. When an entry for it arrives later (with an update, `import_species` or a file of your own), the plant
uses it after the next restart or `reload_knowledge`: there is no need to add the plant again.

## Moving a plant
The room of a plant is the **area of its device**. To move a plant to another room, change
the area of the plant device (device page → edit → Area). Nothing else is needed:

| | After a move |
|---|---|
| Room climate | Switches to the sources of the new room at once (pinned or detected) |
| Estimated soil moisture | Continues: same pot, same soil |
| Learning factor | Kept: it describes the plant and its pot. The next 3 feedbacks learn faster, so the new room is calibrated quickly |
| Care dates (watering, fertilizing, repotting) | Kept |
| Light history (daily light integral) | Starts again: the light of the old spot is no longer valid |
| Rotate reminder | Starts again at the new window |
| Repair notification | *Plant moved to room*: **Fix** asks for placement, window direction and light factor of the new spot |

Moving within the same room (from the radiator sill to a shelf): the select **Placement**, or **Change plant →
Spot in the room**. It counts as a move as well.

## Repotting
Repotting keeps the plant at its spot and changes pot and/or substrate. Three ways to log it:

| Way | Use it for |
|---|---|
| Button *Repotted (same pot)* | Fresh substrate, same pot size, watered today |
| **Change plant → Repot** | New pot size or material, another date, not watered |
| Action `plant_brain.mark_repotted` | Automations and scripts (same fields as the dialog) |

| | After repotting |
|---|---|
| Last repotted | Set to the date; the next repotting counts from it |
| Fertilizer pause | Starts (6 weeks by default, or the verified value of the care guide entry) |
| Pot size and material | Stored in the plant settings; the drying model uses them at once (no reload) |
| Learning factor | Partly reset (k → √k): the plant's share stays, the pot's share is re-learned. The next 3 feedbacks learn faster |
| Soil moisture | Watered: 100 %. Not watered: halfway between the watering threshold and 100 % |
| Repot reminder | Cleared |
| Location | Unchanged |

To correct a wrongly entered pot without logging a repotting, use **Change plant → Care settings and pot**.

## Reminders and warnings
| Task | When |
|---|---|
| Water | Estimated moisture at the threshold of the watering group. Until your first soil feedback, at the latest 6 weeks after watering (*please check the soil*) |
| Fertilize | Interval of the species in the growing season; paused in winter rest, when sick or resting, and after repotting |
| Repot | Interval in years, only in the repotting months |
| Rotate | Plants at a window, every few weeks |
| Location problem | Too cold, cold window pane, too hot, too warm above the radiator, dry air (in the room or from the radiator), too dark, too much light, cold draft from an open window, hot sunny day at a south or west window, cold night ahead (outside) |

### Soil feedback
When you water, tell PlantBrain what the soil was like at the check depth of the plant. This trains the learning
factor; without it the model keeps its start values.

| Watering group | Water when |
|---|---|
| Evenly moist (ferns, Calathea) | the top 1–2 cm are dry |
| Let the top soil dry (Monstera, Pothos) | the top 3 cm are dry |
| Let mostly dry | about two thirds of the pot are dry |
| Succulent or cactus | the whole pot is dry |
| Orchid in bark | the roots are silvery grey |

| Soil was | Meaning | Effect |
|---|---|---|
| *Still wet – not watered* (`wet`) | Dark and soggy, sticks to the finger, pot heavy | Checked only; the pot dries much slower than calculated |
| *Still moist – not watered* (`still_moist`) | Cool and moist at the check depth | Checked only; the next reminder comes about two days later |
| *Dry – watered* (`dry`) | Dry and crumbly at the check depth | The reminder was on time |
| *Dried out – watered* (`bone_dry`) | Light coloured, shrunk from the pot wall, pot very light | The pot dries faster than calculated |

Climate problems count only when they last at least 60 minutes and clear after 120 minutes in the normal range
(with a small hysteresis), so a value close to a limit does not flicker. Each problem is announced again at most
every 3 days. An open window counts as a draft after 15 minutes; at the window pane below 0 °C at once.

## Care guide and source check
Entries live in `/config/plant_brain/species/<id>.json` (yours) and in `knowledge/` (bundled); templates are in
`species_template/` (`_TEMPLATE.json` for a species, `_TEMPLATE_genus.json` for a whole genus). Entries can also be
imported over https with `plant_brain.import_species`. An entry holds:
- the botanical name, synonyms, common names per language and aliases (all of them find the entry);
- per care value the statement of every source (`evidence`): watering group, growing months, fertilizing interval
  (growing season and winter), repot interval and months, minimum and maximum temperature, minimum humidity, and the
  optimal temperature and humidity range (shown only);
- `toxicity` for cats, dogs, horses and people (`toxic`, `mildly_toxic`, `irritant`, `non_toxic`, `unknown`) with
  its sources;
- `guide` texts in German and English: summary, watering, fertilizing, temperature, humidity, light and location,
  repotting, toxicity, propagation, tips and a problem table (symptom, cause, fix);
- the sources with title, address and date.

PlantBrain checks the sources itself:
- **Confirmed** when at least **2 sources from different websites** agree. Shop and magazine pages count too; the
  tier of a source (1 botanical or academic, 2 specialist society, 3 shop or magazine) is kept as information.
- Numbers agree when their ranges overlap (a single value ±25 %, temperature ±2 °C, humidity ±10 points). The value
  used is one that a source states and that all agreeing sources accept, always the more cautious one (like
  fertilizing less often, or a higher minimum temperature).
- Months agree per month; watering groups when equal (on a tie, the drier one).
- Otherwise **disputed**: with *Verified values only* on, the default applies and the attribute `notes` says why.
- A limit set to `null` with at least two sources means *no reminder*: for example, no dry-air warning for plants
  that tolerate dry room air.

### Bundled entries
Researched on 2026-12-31; every value states its sources.

| Entry | Confirmed | Default used |
|---|---|---|
| *Aglaonema* (genus, also for its cultivars) | all reminder values; no dry-air warning | – |
| *Echeveria pulidonis* | all reminder values except the upper temperature; no dry-air warning | maximum temperature (no source gives one): 28 °C |
| *Phalaenopsis* (genus, for hybrids) | all reminder values | – |
| *Dracaena trifasciata* (synonym *Sansevieria trifasciata*) | all reminder values except the upper temperature; no dry-air warning | maximum temperature (no source gives one): 28 °C |

## Entities
**Per plant**

| Entity | Content |
|---|---|
| Estimated soil moisture | 100 % after watering, falls with the calculated drying |
| Next watering / fertilizing / repotting, Last watered | Timestamps |
| Care status | Most important open task. Attributes: all tasks, room and outdoor values, radiator heat, light source, pot, history (the values that change with every update and the history are not stored in the history of Home Assistant) |
| Temperature / Humidity at the plant | Microclimate at the placement. Attributes: room value and its sources |
| Light at the plant | PPFD now. Attributes: source, direct sun through the window |
| Daily light integral (7 days) | Light sum per day at the plant |
| Care profile | Confirmed / Disputed / Partly defaults / Not in the care guide. Attributes: the care guide of the plant in your language (see below); they are not stored in the history |
| Needs water / fertilizer / repotting / rotating, Location problem | Binary sensors for conditions in automations |
| Care task | Event entity: fires when a new task becomes due (trigger for automations) |
| Watered, Fertilized, Repotted (same pot), Rotated, Remind me later to water | Buttons |
| Health, Placement | Selects |
| Last repotted, Radiator heat, Vapour pressure deficit, Drying per day, Learning factor | Diagnostics |

**PlantBrain device:** *Plants to water* (with lists per task as attributes). Diagnostics: *Estimated heating power*
(how hard the radiators heat, estimated from the outdoor temperature: 0 % at the heating limit, 100 % at −12 °C;
used where no thermostat is known) and *Outdoor light* (off by default: the W/m² the light model uses, with
sun position, cloud cover and sources; with an irradiance sensor the value is a copy of it, the attribute
`sources` shows whether it was found).

## Actions
Plants are chosen by their **device**.

| Action | Fields |
|---|---|
| `plant_brain.watered` | `device_id`, optional `soil_state`: `wet`, `still_moist` (both: checked, not watered), `dry`, `bone_dry` (both: watered); see *Soil feedback* |
| `plant_brain.mark_repotted` | `device_id`, optional `date`, `pot_diameter_cm`, `pot_material`, `watered` (default true) |
| `plant_brain.mark_fertilized` / `mark_rotated` | `device_id` |
| `plant_brain.snooze` | `device_id`, `task`, optional `hours` |
| `plant_brain.set_health` | `device_id`, `health` |
| `plant_brain.get_care_guide` | `device_id`, optional `language` (`de`, `en`); response: the care guide of the plant |
| `plant_brain.import_species` | `url` (https); response: `species_id` |
| `plant_brain.reload_knowledge` | – |

## Care guide in Home Assistant
The diagnostic sensor *Care profile* of every plant carries the same attributes, so plants can be compared:
`entry`, `entry_name`, `match`, `summary`, `watering`, `watering_group`, `water_below_pct`, `fertilizing`,
`fertilize_months`, `fertilize_interval_days`, `winter_fertilize_interval_days`, `temperature`,
`temperature_optimal_c`, `temperature_limits_c`, `humidity`, `humidity_optimal_pct`, `humidity_alert_below_pct`,
`light`, `repotting`, `repot_interval_years`, `repot_months`, `toxicity`, `toxic_to`, `propagation`, `tips`,
`problems`, `value_quality`, `notes`, `reviewed`, `approved_by`, `sources`. Texts follow the language of Home
Assistant. The action `plant_brain.get_care_guide` returns the same data for scripts.

Dashboard card with all plants side by side (Markdown card):

```yaml
type: markdown
title: Care guide
content: |
  | Plant | Entry | Watering | Feed every | Temperature | Humidity | Cats |
  |---|---|---|---|---|---|---|
  {% for e in integration_entities('plant_brain') if e.startswith('sensor.') and state_attr(e, 'match') is not none -%}
  | {{ device_attr(device_id(e), 'name_by_user') or device_attr(device_id(e), 'name') }} | {{ state_attr(e, 'entry_name') or '-' }} | {{ state_attr(e, 'watering_group') }} | {{ state_attr(e, 'fertilize_interval_days') or '-' }} d | {{ (state_attr(e, 'temperature_limits_c') or []) | join(' to ') }} °C | {{ (state_attr(e, 'humidity_optimal_pct') or ['-']) | join(' to ') }} % | {{ (state_attr(e, 'toxic_to') or {}).get('cats', 'unknown') }} |
  {% endfor %}
```

## Triggers and conditions
- **Trigger:** state change of the event entity *Care task*; `event_type` is `water`, `fertilize`, `repot`,
  `rotate` or `environment`. Attributes: `device_id`, `plant`, `room`, `details` (like `radiator_dry_air` or
  `check_soil`), `last_repot_unknown`; for `water` also `watering_group` (how to check the soil).
- **Conditions:** the integration has no conditions of its own; use the binary sensors.

## Example
Blueprint `blueprints/automation/plant_brain/care_notifications.yaml`: a daily watering round (only when someone is
home) and phone notifications with buttons (*Dry – watered*, *Still moist – not watered*, *Dried out – watered*,
*Fertilized*, *Later*), in English or German. The watering notification says how to check the soil of the plant.
With a [Workday](https://www.home-assistant.io/integrations/workday/) sensor, the watering round comes at a second
time on days off (weekends and holidays); without one, or while it is unavailable, it uses the normal time.

## Use cases
Morning watering round; fertilizing only in the growing season; a repotting reminder in spring; warnings for dry
radiator air, a cold window pane, a cold draft or heat at a south window; vacation planning with *Next watering*.

## Data updates
Every 10 minutes and right after every action. Immediately when the device of a plant gets another area. Outdoor
values are read once for all plants; the weather forecast is requested at most once per hour. The state of a plant
is written to disk once per hour, within 30 seconds after every action or new task, and when Home Assistant stops;
after a power cut the time in between is calculated again.

## Privacy
PlantBrain sends nothing online. Only `plant_brain.import_species` downloads the URL you give.

## Known limitations
- The soil moisture is an estimate. The start values of the model are assumptions and become accurate through feedback.
- The radiator and window models use start values (6 °C warmer than the room above a fully heating radiator, glass coupling, 70 % light
  through the glass); feedback calibrates the drying, not the displayed temperature at the plant.
- The light model assumes a vertical window without overhang; use the light factor for balconies or trees.
- The daily light integral needs three full days of data before it is used, also after a move.
- The source check rates the statements in a care guide entry; whether a source is quoted correctly is checked by
  a person when approving the entry.
- Plants of a genus entry (like a *Phalaenopsis hybrid*) get the care values of the genus, not of a cultivar.
- The name is not checked: a typo simply finds no entry (*Care profile* shows *Not in the care guide*).

## Troubleshooting
- **Repair *Sensor of … is missing*:** an entity chosen for a plant no longer exists → Change plant → Spot in the room.
- **Repair *… a sensor of … is missing*:** a pinned room sensor no longer exists → Change room sensors.
- **Repair *… moved to …*:** select **Fix** and set placement, window and light factor of the new spot.
- **Wrong room temperature:** the attributes of *Temperature at the plant* list the sources; pin the right ones
  with **Pin room sensors**. The room form lists every device of the room with its detected type.
- **Care profile *Partly defaults*:** the attribute `value_quality` shows which value uses a default, `notes` why.
- **An entry of your own is not used:** a file that cannot be read is skipped; the Home Assistant log names the
  file and the reason.
- **Care profile *Not in the care guide*:** check the spelling under Change plant → Name and species, or choose an
  entry under Care settings and pot.
- **Dates do not fit:** give soil feedback when watering; the learning factor adapts.
- **Diagnostics:** PlantBrain or plant device page → Download diagnostics (shows the detection per room).

## Removal
To remove one plant: PlantBrain page → plant ⋮ → Delete; its device, entities and stored state go with it, and
its long-term statistics too while *Delete statistics of deleted plants* is on (otherwise Home Assistant keeps
them under Settings → Tools → Statistics). To remove PlantBrain: Settings → Devices & services → PlantBrain → ⋮ → Delete, then uninstall in the Marketplace
(or delete the folder `custom_components/plant_brain`) and restart. Your care guide entries in
`/config/plant_brain/` are kept.

## Bugs and ideas
[Open an issue](https://github.com/PhilippBaumgarten/plant_brain/issues) and attach the diagnostics.

## Development
- `python tests/check_static.py`: consistency of texts, icons, actions, flows and Home Assistant conventions.
- `pytest` with `pytest-homeassistant`, the official test package of Home Assistant.
- Both run in the GitHub workflow *Validate* on every push and every Monday, together with hassfest and the
  Marketplace check.
- **Release:** raise `version` in `manifest.json`, add a section `## <version>` to `CHANGELOG.md`, then run the
  workflow *Release* (Actions → Release → Run workflow). It checks the code and publishes `v<version>`.
