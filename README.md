# PlantBrain

*Integration domain: `plant_brain` (repository, folder and action names).*

Houseplant care for Home Assistant **without sensors in the pot**. PlantBrain estimates the soil moisture of each
plant from the climate **at the plant** (room sensors, radiator, window pane, sun through the window), the pot and
the season, learns from your feedback and reminds you to water, fertilize, repot and rotate. Care values per
species come from a knowledge base in which every value must be confirmed by at least two independent sources.

PlantBrain connects to no device and no cloud service for its calculations: it only uses entities you already have
(`iot_class: calculated`). The only online request is the check of a botanical name (see [Privacy](#privacy)).

## Languages
The user interface is available in **English and German** (`translations/en.json`, `translations/de.json`). Home
Assistant shows the language of each user's profile. The notification blueprint has a language setting
(English or German).

## Requirements
- Home Assistant **2026.12** or newer (repair issues per plant need it)
- Areas for your rooms, with multisensors, climate sensors or thermostats (like Tado) in them
- Recommended: a weather entity (Deutscher Wetterdienst is chosen first if installed) and the sun integration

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
PlantBrain follows the pattern of integrations like *Battery Notes* or *Philips Hue*: **one entry with global
settings, and the plants inside it.**

| Level | What it holds | Where |
|---|---|---|
| **PlantBrain** (one entry) | Weather, sun, outdoor sensors, which devices may tell a room's climate, physics start values | Settings → Devices & services → PlantBrain → **Configure** |
| **Plant** (sub-entry, one per plant) | Botanical name, friendly name, room, placement, window, pot, care history | PlantBrain page → **Add plant**; per plant ⋮ → **Change plant** |
| **Room** (sub-entry, optional) | The climate sources of one room, if the automatic detection is not right | PlantBrain page → **Pin room sensors** |

Each plant is a device (in its room) linked to the PlantBrain device. You never enter room sensors per plant.

## Setup
Settings → Devices & services → Add integration → **PlantBrain**. The first dialog shows the global settings;
the defaults are fine for most homes. Then *Add plant* opens right away:

1. **Identify the plant**: botanical name and friendly name (see [Identifying a plant](#identifying-a-plant)).
2. **Location**: room, placement, window direction, optional light factor, optional sensors at the plant, blinds
   and grow light.
3. **Pot and care history**: pot diameter and material, last watering, fertilizing and repotting (optional).

### Global settings
| Field | Meaning |
|---|---|
| Weather | Forecast for heat and frost warnings, outdoor temperature and humidity. Default: a DWD weather entity, else `weather.home` |
| Sun | Sun position for the light at each window. Empty: calculated from the home location |
| Outdoor sensors (collapsed) | Own outdoor temperature/humidity, sun irradiance (W/m²), cloud cover, precipitation. Empty: the matching sensors on the device of the weather entity (like the DWD *Sun irradiance* and *Cloud coverage* sensors) are found automatically |
| Room sensors (collapsed) | Device types that may tell a room's climate. Default: multisensors, thermostats, climate sensors |
| Physics (collapsed) | Light through the glass (70 %), heating limit temperature (15 °C), warm air above a radiator (6 K) |

## Room sensors: which devices count
Many devices report a temperature, but only some measure the room. PlantBrain classifies every device in the area
of the plant by the entities it has:

| Device type | Recognised by | Used for |
|---|---|---|
| Multisensor | Motion/occupancy/presence plus temperature, humidity or light | Temperature, humidity, light |
| Thermostat (like Tado) | A climate entity | Temperature (counts half: it sits at the radiator), humidity, **radiator heat** (heating power % or heating/idle) |
| Climate sensor | Only climate or air-quality readings | Temperature, humidity, light |
| Door or window contact | A door/window/opening sensor | **Never** for temperature (it measures the cold frame). The open state drives the draft warning |
| Plug, switch, light | Switches, lights, power metering | Never (chip temperature) |
| Other (NAS, router, phone) | Everything else | Never |

Diagnostic and disabled entities are ignored. Several sources are averaged; with three or more, a value far from
the others is dropped. If the detection is not right for a room, **Pin room sensors** once for that room: the form
is pre-filled with what the detection found and lists the devices of the room with their type. Pinned sensors apply
to all plants in the room. Devices without an area (like Tado valves) are not found: give them an area.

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
Light at a window is calculated from the sun position, the global radiation (measured, like the DWD *Sun
irradiance* sensor, or clear sky × cloud cover) and the direction of the window (8 directions): direct sun only
when the sun is in front of the window, diffuse light from the sky and the ground, minus the glass. The light factor
corrects for shade (curtain, tree, balcony above); leave it empty for the typical value of the placement. A blind
reduces the light, a grow light adds its strength while it is on. Plants in the room (no window) use the room's
light sensor. Plants with a light sensor of their own use it.

## Identifying a plant
A plant is identified by its **botanical name**, as precisely as possible. The friendly name is separate.

| You enter | Precision | Accepted |
|---|---|---|
| `Barkeria skinneri` | Species | Yes |
| `Phalaenopsis amabilis subsp. rosenstromii` | Subspecies, variety, form | Yes |
| `Monstera deliciosa 'Thai Constellation'` (or `cv. Thai Constellation`) | Cultivar | Yes |
| `Phalaenopsis hybrid`, `Phalaenopsis 'Golden Peoker'` | Hybrid or cultivar of a genus (species unknown) | Yes |
| `Phalaenopsis` | Genus only | No: add the species, or use *hybrid* |
| `Ficus sp.` | Unspecific | No |
| `Monstera Thai Constellation` | Ambiguous | No: put cultivars in single quotes |

Capitalisation, extra spaces, curly quotes, `x` for the hybrid sign `×` and author citations
(`Barkeria skinneri (Bateman ex Lindl.) Paxton`) are normalised.

**Online check.** PlantBrain checks the name in the [GBIF](https://www.gbif.org) plant name index:

| Result | What happens |
|---|---|
| Accepted name | Setup continues. Family and GBIF key are stored |
| Older name (synonym), like *Sansevieria trifasciata* | You choose: use the accepted name (*Dracaena trifasciata*) or keep yours. Care data is found under both |
| Spelling variant | You choose: use the suggestion, keep your name, or edit it |
| Not found | You choose: keep the name (like a new hybrid) or edit it |
| GBIF not reachable | Setup continues; the name is marked as not checked |

**Friendly name.** Leave it empty to use the common name from the species file in your language (like
*Orchidee* in German) or the botanical name. You can rename the plant any time under **Change plant → Name and
species**: the device name changes, **entity IDs stay the same**, so automations keep working. Renaming the device
in the Home Assistant UI works too; notifications use that name.

**Finding the care data.** The botanical name selects the species file, most precise match first:

| Match | Example |
|---|---|
| Exact | `Barkeria skinneri` → file *Barkeria skinneri* |
| Accepted name or synonym | `Sansevieria trifasciata` → file *Dracaena trifasciata* (synonym listed in the file) |
| Species of a cultivar or subspecies | `Monstera deliciosa 'Thai Constellation'` → file *Monstera deliciosa* |
| Genus file (rank `genus`) | `Phalaenopsis hybrid` → file *Phalaenopsis* |
| None | Defaults apply; the sensor *Data quality* shows *No species data* |

The sensor *Data quality* shows which file was used and how it matched.

## Moving a plant
The room of a plant is the **area of its device**. To move the orchid from the bedroom to the guest room, change
the area of the plant device (device page → edit → Area). Nothing else is needed:

| | After a move |
|---|---|
| Room climate | Switches to the sources of the new room at once (pinned or detected) |
| Estimated soil moisture | Continues: same pot, same soil |
| Learning factor | Kept: it describes the plant and its pot. The next 3 feedbacks learn faster, so the new room is calibrated quickly |
| Care dates (watering, fertilizing, repotting) | Kept |
| Light history (daily light integral) | Starts again: the light of the old spot is no longer valid |
| Rotate reminder | Starts again at the new window |
| Repair notification | *Orchid moved to Guest room*: **Fix** asks for placement, window direction and light factor of the new spot |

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
| Fertilizer pause | Starts (6 weeks by default, or the verified value of the species file) |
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

Climate problems count only when they last at least 60 minutes and clear after 120 minutes in the normal range
(with a small hysteresis), so a value close to a limit does not flicker. Each problem is announced again at most
every 3 days. An open window counts as a draft after 15 minutes; at the window pane below 0 °C at once.

## Knowledge base and source verification
Species files live in `/config/plant_brain/species/<id>.json` (templates: `species_template/_TEMPLATE.json`, and
`_TEMPLATE_genus.json` for a whole genus) or are imported over https with `plant_brain.import_species`. A file
holds the botanical name, synonyms, common names per language, and per care value the statement of every source
(`evidence`). PlantBrain checks the sources itself:
- **Verified** when at least **2 independent sources** agree and at least one of them is **tier 1 or 2**
  (botanical or scientific, or a specialist society). Sources on the same website count once.
- Numbers agree when their ranges overlap (a single value ±25 %, temperature ±2 °C, humidity ±10 points). The value
  used is one that a source states and that all agreeing sources accept, always the more cautious one (like
  fertilizing less often, or a higher minimum temperature).
- Months agree per month; watering groups when equal (on a tie, the drier one).
- Otherwise **disputed**: with *Verified values only* on, the default applies and the sensor *Data quality* shows why.

### Bundled care files
`knowledge/` ships two files researched for this version; every value states its sources:

| File | Verified | Not verified (defaults apply) |
|---|---|---|
| *Phalaenopsis* (genus, for hybrids) | watering group, fertilizing interval, repot interval and months, minimum and maximum temperature, minimum humidity | growing months (one source), winter fertilizing (sources disagree) |
| *Dracaena trifasciata* (synonym *Sansevieria trifasciata*) | watering group, fertilizing interval | minimum temperature (15 vs 10 °C), growing months, repot interval |

## Entities
**Per plant**

| Entity | Content |
|---|---|
| Estimated soil moisture | 100 % after watering, falls with the calculated drying |
| Next watering / fertilizing / repotting, Last watered | Timestamps |
| Care status | Most important open task. Attributes: all tasks, room and outdoor values, radiator heat, light source, pot, history |
| Temperature / Humidity at the plant | Microclimate at the placement. Attributes: room value and its sources |
| Light at the plant | PPFD now. Attributes: source, direct sun through the window |
| Daily light integral (7 days) | Light sum per day at the plant |
| Data quality | Verified / Disputed / Partly defaults / No species data. Attributes: botanical name, name check, species file and match, sources |
| Needs water / fertilizer / repotting / rotating, Location problem | Binary sensors for conditions in automations |
| Care task | Event entity: fires when a new task becomes due (trigger for automations) |
| Watered, Fertilized, Repotted (same pot), Rotated, Remind me later to water | Buttons |
| Health, Placement | Selects |
| Last repotted, Radiator heat, Vapour pressure deficit, Drying per day, Learning factor | Diagnostics |

**PlantBrain device:** *Plants to water* (with lists per task as attributes), *Outdoor light* (W/m² used by the
light model, with sun position and sources), *Heating demand* (estimate where no thermostat is known).

## Actions
Plants are chosen by their **device**.

| Action | Fields |
|---|---|
| `plant_brain.watered` | `device_id`, optional `soil_state`: `wet` (still wet, not watered), `moist`, `dry`, `bone_dry` |
| `plant_brain.mark_repotted` | `device_id`, optional `date`, `pot_diameter_cm`, `pot_material`, `watered` (default true) |
| `plant_brain.mark_fertilized` / `mark_rotated` | `device_id` |
| `plant_brain.snooze` | `device_id`, `task`, optional `hours` |
| `plant_brain.set_health` | `device_id`, `health` |
| `plant_brain.import_species` | `url` (https); response: `species_id` |
| `plant_brain.reload_knowledge` | – |

## Triggers and conditions
- **Trigger:** state change of the event entity *Care task*; `event_type` is `water`, `fertilize`, `repot`,
  `rotate` or `environment`. Attributes: `device_id`, `plant`, `room`, `details` (like `radiator_dry_air` or
  `check_soil`), `last_repot_unknown`.
- **Conditions:** the integration has no conditions of its own; use the binary sensors.

## Example
Blueprint `blueprints/automation/plant_brain/care_notifications.yaml`: a daily watering round (only when someone is
home) and phone notifications with buttons (*Watered (was dry)*, *Still wet*, *Fertilized*, *Later*), in English
or German.

## Use cases
Morning watering round; fertilizing only in the growing season; a repotting reminder in spring; warnings for dry
radiator air, a cold window pane, a cold draft or heat at a south window; vacation planning with *Next watering*.

## Data updates
Every 10 minutes and right after every action. Immediately when the device of a plant gets another area. Outdoor
values are read once for all plants; the weather forecast is requested at most once per hour.

## Privacy
During setup, and when you change the botanical name, the botanical name (nothing else) is sent to
`api.gbif.org` for the name check. `plant_brain.import_species` downloads the URL you give. Nothing else leaves
Home Assistant.

## Known limitations
- The soil moisture is an estimate. The start values of the model are assumptions and become accurate through feedback.
- The radiator and window models use start values (6 K above a fully heating radiator, glass coupling, 70 % light
  through the glass); feedback calibrates the drying, not the displayed temperature at the plant.
- The light model assumes a vertical window without overhang; use the light factor for balconies or trees.
- The daily light integral needs three full days of data before it is used, also after a move.
- The source check rates the statements in the species file; whether a source is quoted correctly is checked by a
  person when approving the file.
- Plants of a genus file (like *Phalaenopsis hybrid*) get the care values of the genus, not of a species.

## Troubleshooting
- **Repair *Sensor of … is missing*:** an entity chosen for a plant no longer exists → Change plant → Spot in the room.
- **Repair *… a sensor of … is missing*:** a pinned room sensor no longer exists → Change room sensors.
- **Repair *… moved to …*:** select **Fix** and set placement, window and light factor of the new spot.
- **Wrong room temperature:** the attributes of *Temperature at the plant* list the sources; pin the right ones
  with **Pin room sensors**. The room form lists every device of the room with its detected type.
- **Data quality *Partly defaults*:** the attribute *notes* shows which value is not verified and why.
- **Dates do not fit:** give soil feedback when watering; the learning factor adapts.
- **Diagnostics:** PlantBrain or plant device page → Download diagnostics (shows the detection per room).

## Removal
To remove one plant: PlantBrain page → plant ⋮ → Delete; its device, entities and stored state go with it. To
remove PlantBrain: Settings → Devices & services → PlantBrain → ⋮ → Delete, then uninstall in the Marketplace
(or delete the folder `custom_components/plant_brain`) and restart. Your species files in `/config/plant_brain/`
are kept.

## Bugs and ideas
[Open an issue](https://github.com/PhilippBaumgarten/plant_brain/issues) and attach the diagnostics.

## Development
- `python tests/check_static.py`: consistency of texts, icons, actions, flows and Home Assistant conventions.
- `pytest` with `pytest-homeassistant`, the official test package of Home Assistant.
- Both run in the GitHub workflow *Validate* on every push and every Monday, together with hassfest and the
  Marketplace check.
- **Release:** raise `version` in `manifest.json`, add a section `## <version>` to `CHANGELOG.md`, then run the
  workflow *Release* (Actions → Release → Run workflow). It checks the code and publishes `v<version>`.
