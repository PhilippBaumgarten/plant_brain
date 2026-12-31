"""Static consistency checks that run without Home Assistant (hassfest-like subset)."""
import ast
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
R = ROOT / "custom_components" / "plant_brain"
errors: list[str] = []
en = json.loads((R / "translations/en.json").read_text(encoding="utf-8"))
de = json.loads((R / "translations/de.json").read_text(encoding="utf-8"))
icons = json.loads((R / "icons.json").read_text())
man = json.loads((R / "manifest.json").read_text())
svcs = yaml.safe_load((R / "services.yaml").read_text())
flow_src = (R / "config_flow.py").read_text()
src = "\n".join(p.read_text() for p in R.glob("*.py"))
const = dict(re.findall(r'^([A-Z_]+): Final = "([a-z_]+)"', (R / "const.py").read_text(), re.M))


def keys(d, p=""):
    out = set()
    for k, v in d.items():
        out.add(p + k)
        if isinstance(v, dict):
            out |= keys(v, p + k + ".")
    return out


def strings(d, p=""):
    for k, v in d.items():
        if isinstance(v, dict):
            yield from strings(v, p + k + ".")
        else:
            yield p + k, v


# --- languages: same keys and placeholders, English file really English
if keys(en) != keys(de):
    errors.append(f"en/de differ: {sorted(keys(en) ^ keys(de))[:10]}")
de_strings = dict(strings(de))
for k, v in strings(en):
    if set(re.findall(r"\{(\w+)\}", v)) != set(re.findall(r"\{(\w+)\}", de_strings.get(k, ""))):
        errors.append(f"placeholders differ in {k}")
    if re.search(r"[äöüÄÖÜß]", v):
        errors.append(f"German text in en.json: {k}")
BLUEPRINT = "blueprints/automation/plant_brain/care_notifications.yaml"
for doc in ("README.md", "CHANGELOG.md", "quality_scale.yaml", "hacs.json", BLUEPRINT):
    text = (ROOT / doc).read_text(encoding="utf-8")
    if doc == BLUEPRINT:           # the blueprint carries German notification texts on purpose
        continue
    words = re.findall(r"\b(und|oder|nicht|Pflanze|Gießen|wird|eine?n?)\b", text)
    if re.search(r"[äöüÄÖÜß]", text.replace("Deutsch", "").replace("Gästezimmer", "")):
        errors.append(f"{doc} contains German characters")
    if len(words) > 3:
        errors.append(f"{doc} looks German: {words[:5]}")
for p in R.glob("*.py"):
    for i, line in enumerate(p.read_text().splitlines(), 1):
        if re.search(r"[äöüÄÖÜß]", line):
            errors.append(f"{p.name}:{i} German text in code")

# --- manifest
order = list(man)
if order[:2] != ["domain", "name"] or order[2:] != sorted(order[2:]):
    errors.append(f"manifest keys not sorted: {order}")
for k in ("version", "issue_tracker", "documentation", "codeowners", "integration_type", "iot_class",
          "single_config_entry"):
    if k not in man:
        errors.append(f"manifest missing {k}")
if (R / "strings.json").exists():
    errors.append("custom integrations ship translations/, not strings.json")

# --- exceptions and issues
for tk in set(re.findall(r'translation_key="([a-z_]+)"', src)) | {"missing_global_entity", "missing_room_entity"}:
    if tk not in en.get("exceptions", {}) and tk not in en.get("issues", {}):
        errors.append(f"translation_key {tk} missing in exceptions/issues")
if "confirm" not in en["issues"]["confirm_location"]["fix_flow"]["step"]:
    errors.append("repair flow step confirm untranslated")
repair_fields = set(re.findall(r'vol\.(?:Required|Optional)\((CONF_[A-Z_]+)', (R / "repairs.py").read_text()))
repair_labels = set(en["issues"]["confirm_location"]["fix_flow"]["step"]["confirm"]["data"])
for c in repair_fields:
    name = const.get(c) or {"CONF_KEEP_PLANT_SENSORS": "keep_plant_sensors"}.get(c)
    if name not in repair_labels:
        errors.append(f"repair field {c} has no label")

# --- actions
registered = set(re.findall(r'async_register\(\s*DOMAIN, "([a-z_]+)"', src))
registered |= {"mark_fertilized", "mark_rotated"}
for name, group in (("services.yaml", set(svcs)), ("translations", set(en["services"])), ("icons", set(icons["services"]))):
    if group != registered:
        errors.append(f"actions mismatch in {name}: {sorted(group ^ registered)}")
for s, spec in svcs.items():
    yf = set((spec or {}).get("fields", {}) or {})
    tf = set(en["services"][s].get("fields", {}))
    if yf != tf:
        errors.append(f"action {s} fields differ yaml={yf} translations={tf}")

# --- entities: translation + icon for every key
sensor_src = (R / "sensor.py").read_text()
ent_keys = {
    "sensor": set(re.findall(r'key="([a-z_]+)"', sensor_src)) | set(re.findall(r'super\(\).__init__\(coordinator, "([a-z_]+)"\)', sensor_src)),
    "binary_sensor": {f"needs_{t}" for t in ["water", "fertilize", "repot", "rotate", "environment"]},
    "button": {"mark_watered", "mark_fertilized", "mark_repotted", "mark_rotated", "snooze_water"},
    "select": set(re.findall(r'super\(\).__init__\(coordinator, "([a-z_]+)"\)', (R / "select.py").read_text())),
    "event": {"care_task"},
}
for plat, ks in ent_keys.items():
    for k in ks:
        if k not in en["entity"].get(plat, {}):
            errors.append(f"entity {plat}.{k} has no translation")
        if k not in icons["entity"].get(plat, {}):
            errors.append(f"entity {plat}.{k} has no icon")
    for k in en["entity"].get(plat, {}):
        if k not in ks:
            errors.append(f"translation for unknown entity {plat}.{k}")
if set(en["entity"]["select"]["placement"]["state"]) != set(re.findall(r'"([a-z_]+)"', (R / "microclimate.py").read_text().split("PLACEMENTS = [")[1].split("]")[0])):
    errors.append("placement states differ from microclimate.PLACEMENTS")

# --- flows (per class): steps, menus, fields, errors, aborts, sections
tree = ast.parse(flow_src)
classes = {c.name: c for c in tree.body if isinstance(c, ast.ClassDef)}
FLOWS = {"config": ("PlantBrainConfigFlow", en["config"]), "options": ("PlantBrainOptionsFlow", en["options"]),
         "plant": ("PlantSubentryFlow", en["config_subentries"]["plant"]),
         "room": ("RoomSubentryFlow", en["config_subentries"]["room"])}
labels: set[str] = set()
for flow, (cls_name, tr) in FLOWS.items():
    cls = classes[cls_name]
    body = ast.get_source_segment(flow_src, cls)
    methods = {f.name for f in cls.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))}
    for step_id, step in tr["step"].items():
        if f"async_step_{step_id}" not in methods:
            errors.append(f"{flow}: step {step_id} has no method")
        for option in step.get("menu_options", {}):
            if f"async_step_{option}" not in methods:
                errors.append(f"{flow}: menu option {option} has no step method")
        blocks = [(step_id, step)] + [(f"{step_id}.{n}", s) for n, s in step.get("sections", {}).items()]
        for name, block in blocks:
            labels |= set(block.get("data", {}))
            if set(block.get("data", {})) != set(block.get("data_description", {})):
                errors.append(f"{flow}.{name}: data and data_description differ")
        # hassfest accepts section icons only for the config and options flows (not for sub-entry flows)
        for sec in step.get("sections", {}) if flow in ("config", "options") else ():
            ic = icons.get(flow)
            if sec not in ((ic or {}).get("step", {}).get(step_id, {}).get("sections", {})):
                errors.append(f"{flow}.{step_id}: section {sec} has no icon")
    used = set(re.findall(r'step_id="([a-z_]+)"', body)) | set(re.findall(r'_menu\("([a-z_]+)"', body))
    for s in used - set(tr["step"]):
        errors.append(f"{flow}: step {s} has no translation")
    for e in set(re.findall(r'(?:errors\[[^\]]+\]|\] =) = "([a-z_]+)"', body)) | set(re.findall(r'errors\[[^\]]+\] = "([a-z_]+)"', body)):
        if e not in tr.get("error", {}):
            errors.append(f"{flow}: error {e} untranslated")
    aborts = set(re.findall(r'async_abort\(reason="([a-z_]+)"', body))
    if "async_update_and_abort" in body:
        aborts.add("reconfigure_successful")
    for a in aborts:
        if a not in tr.get("abort", {}):
            errors.append(f"{flow}: abort {a} untranslated")
    if flow in ("plant", "room"):
        if "entry_type" not in tr or "user" not in tr.get("initiate_flow", {}):
            errors.append(f"{flow}: entry_type/initiate_flow.user missing")
        if "async_step_reconfigure" in methods and "reconfigure" not in tr.get("initiate_flow", {}):
            errors.append(f"{flow}: initiate_flow.reconfigure missing")
if "config_subentries" in icons:
    errors.append("icons.json: hassfest does not allow 'config_subentries'")
if (R / "taxonomy.py").exists() or (R / "name_check.py").exists() or "gbif" in src.lower():
    errors.append("the online name check was removed in 0.5.0: no GBIF code")
field_consts = set(re.findall(r'vol\.(?:Required|Optional)\(((?:CONF_[A-Z_]+)|DATE_KEYS\[\d\])', flow_src))
field_consts |= {k for k in re.findall(r'(CONF_ROOM_[A-Z_]+):', flow_src)}
for c in field_consts:
    f = {"DATE_KEYS[0]": "last_watered", "DATE_KEYS[1]": "last_fertilized", "DATE_KEYS[2]": "last_repotted"}.get(c) or const.get(c)
    if f not in labels:
        errors.append(f"flow field {c} ({f}) has no label")

# selectors with translation_key exist
for tk in set(re.findall(r'_select\([^,]+, (CONF_[A-Z_]+)', flow_src + (R / "repairs.py").read_text())):
    if const[tk] not in en["selector"]:
        errors.append(f"selector {const[tk]} untranslated")
# device selectors: only the filter keys Home Assistant knows (hassfest rejects e.g. model_id)
for svc, spec in svcs.items():
    for fname, field in ((spec or {}).get("fields") or {}).items():
        dev = ((field or {}).get("selector") or {}).get("device")
        if isinstance(dev, dict):
            for key in set(dev) - {"integration", "manufacturer", "model", "entity", "multiple", "filter"}:
                errors.append(f"services.yaml: {svc}.{fname}: device selector key {key} is not allowed")
for tk in set(re.findall(r"translation_key: ([a-z_]+)", (R / "services.yaml").read_text())):
    if tk not in en["selector"]:
        errors.append(f"action selector {tk} untranslated")

# --- code conventions (Home Assistant, December 2026)
for plat in ("sensor", "binary_sensor", "button", "select", "event"):
    if "PARALLEL_UPDATES" not in (R / f"{plat}.py").read_text():
        errors.append(f"{plat}.py lacks PARALLEL_UPDATES")
if re.search(r"import voluptuous", src):
    errors.append("use probatio instead of voluptuous")
if "add_update_listener" in src and ("OptionsFlowWithReload" in src or "async_update_reload_and_abort" in src
                                     or re.search(r"async_schedule_reload", (R / "repairs.py").read_text())):
    errors.append("update listener combined with reloading flows (error since 2026.12)")
if "bus.async_fire" in src:
    errors.append("use an event entity instead of bus events")
if re.search(r"device_info\[|\*\*device_info|ATTR_SUGGESTED_AREA|\.async_get_device\(|via_device=", src):
    errors.append("dict-style DeviceInfo or deprecated device registry call")
if re.search(r"self\._listeners\s*[:=]", src):
    errors.append("self._listeners is used by DataUpdateCoordinator itself: do not overwrite it")
init_src = (R / "__init__.py").read_text()
for fn in ("async_setup_entry", "async_unload_entry"):
    if not re.search(rf"async def {fn}\([^)]*\) -> None:", init_src):
        errors.append(f"{fn} should return None (raise on failure)")
for plat in ("sensor", "binary_sensor", "button", "select", "event"):
    if "config_subentry_id=sid" not in (R / f"{plat}.py").read_text():
        errors.append(f"{plat}.py: plant entities must be added with config_subentry_id")
for p in R.glob("*.py"):
    t = ast.parse(p.read_text())
    for cls in [n for n in ast.walk(t) if isinstance(n, ast.ClassDef)]:
        methods = {f.name for f in cls.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))}
        if methods & {"async_added_to_hass", "async_will_remove_from_hass"} and "async_entity_id_changed" not in methods:
            errors.append(f"{p.name}:{cls.name} lacks async_entity_id_changed (in-place entity ID change)")

# renamed hub sensors: new key exists, old key is gone, new slugs match the translated names
def _slug(text: str) -> str:
    """Like homeassistant.util.slugify for the names used here."""
    import unicodedata
    text = unicodedata.normalize("NFKD", text.replace("\u00df", "ss")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


_renamed = next(ast.literal_eval(n.value) for n in ast.walk(ast.parse((R / "const.py").read_text()))
                if isinstance(n, ast.AnnAssign) and getattr(n.target, "id", "") == "RENAMED_HUB_SENSORS")
for old_key, (new_key, names) in _renamed.items():
    if new_key not in ent_keys["sensor"] or old_key in ent_keys["sensor"] | set(en["entity"]["sensor"]):
        errors.append(f"renamed sensor {old_key} -> {new_key}: keys out of date")
    elif set(names.values()) != {_slug(en["entity"]["sensor"][new_key]["name"]), _slug(de["entity"]["sensor"][new_key]["name"])}:
        errors.append(f"renamed sensor {new_key}: new entity ID slugs differ from the translated names")

# soil feedback: one list of states for the action, the translations, the model and the blueprint
_ct = ast.parse((R / "const.py").read_text())
_cv = {n.target.id: n.value for n in ast.walk(_ct) if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name)}
soil_states = ast.literal_eval(_cv["SOIL_STATES"])
not_watered = set(ast.literal_eval(_cv["SOIL_NOT_WATERED"].args[0]))
if svcs["watered"]["fields"]["soil_state"]["selector"]["select"]["options"] != soil_states:
    errors.append("services.yaml: soil_state options differ from SOIL_STATES")
if not not_watered < set(soil_states):
    errors.append("SOIL_NOT_WATERED is not a part of SOIL_STATES")
for lang, data, no in (("en", en, "not watered"), ("de", de, "nicht gegossen")):
    labels = data["selector"]["soil_state"]["options"]
    if set(labels) != set(soil_states):
        errors.append(f"{lang}.json: soil_state options differ from SOIL_STATES")
    for s, label in labels.items():
        if (no in label) != (s in not_watered):
            errors.append(f"{lang}.json: soil_state {s} label '{label}' does not say whether it was watered")
_obs = next(n for n in ast.walk(ast.parse((R / "model.py").read_text()))
            if isinstance(n, ast.FunctionDef) and n.name == "observed_level")
if {k.value for d in ast.walk(_obs) if isinstance(d, ast.Dict) for k in d.keys} != set(soil_states):
    errors.append("model.observed_level does not cover exactly SOIL_STATES")
bp_text = (ROOT / BLUEPRINT).read_text(encoding="utf-8")
for s in set(re.findall(r"PB\|watered\|([a-z_]+)\|", bp_text)):
    if s not in soil_states:
        errors.append(f"blueprint: button sends unknown soil state {s}")
    elif bp_text.count(f"'{s}':") != 2:
        errors.append(f"blueprint: soil state {s} needs an English and a German button text")
# every location problem the coordinator reports has an English and a German text in the blueprint
_cond = next(n for n in ast.walk(ast.parse((R / "coordinator.py").read_text()))
             if isinstance(n, ast.FunctionDef) and n.name == "_conditions")
for _t in [n.value for n in ast.walk(_cond) if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Subscript)]:
    for code in {c.value for c in ast.walk(_t.elts[2]) if isinstance(c, ast.Constant) and isinstance(c.value, str)}:
        if bp_text.count(f"'{code}':") != 2:
            errors.append(f"blueprint: location problem {code} needs an English and a German text")
for g in re.findall(r'WateringGroup\("([a-z_]+)"', (R / "model.py").read_text()):
    if bp_text.count(f"'check_{g}':") != 2:
        errors.append(f"blueprint: watering group {g} needs an English and a German check text")
    for lang, data in (("en", en), ("de", de)):
        if "–" not in data["selector"]["watering_group"]["options"].get(g, ""):
            errors.append(f"{lang}.json: watering group {g} does not say when to water")

# temperatures and temperature differences are shown in °C everywhere, never in K
for p in R.glob("*.py"):
    if re.search(r'_number\([^)]*"K"\)|unit_of_measurement="K"', p.read_text()):
        errors.append(f"{p.name}: use °C instead of K in forms")
for lang, data in (("en", en), ("de", de)):
    for key, text in strings(data):
        if isinstance(text, str) and re.search(r"\d\s?K\b|\bKelvin\b", text):
            errors.append(f"{lang}.json {key}: use °C instead of K")

# selector configs are validated strictly: optional string keys must be left out, never passed as None
for p in R.glob("*.py"):
    for call in [n for n in ast.walk(ast.parse(p.read_text())) if isinstance(n, ast.Call)]:
        fn = call.func.attr if isinstance(call.func, ast.Attribute) else getattr(call.func, "id", "")
        if fn.endswith("SelectorConfig"):
            for kw in call.keywords:
                if kw.arg in {"unit_of_measurement", "device_class"} and not isinstance(
                        kw.value, (ast.Constant, ast.List)):
                    errors.append(f"{p.name}:{call.lineno}: {fn}({kw.arg}=...) may pass None; add it only when set")

# code lines stay within 120 characters
for p in R.glob("*.py"):
    for i, line in enumerate(p.read_text().splitlines(), 1):
        if len(line) > 120:
            errors.append(f"{p.name}:{i} is longer than 120 characters")

# care guide: every bundled entry is complete in both languages and its values are backed by sources
sys.path.insert(0, str(ROOT))
from tests._pure import knowledge, names  # noqa: E402

_owner: dict[str, str] = {}

for f in sorted((R / "knowledge").glob("*.json")):
    raw = json.loads(f.read_text(encoding="utf-8"))
    try:
        knowledge.validate_species(raw)
    except knowledge.InvalidSpecies as err:
        errors.append(f"care guide {f.name}: {err}")
        continue
    if raw["id"] != f.stem:
        errors.append(f"care guide {f.name}: id {raw['id']} differs from the file name")
    for n in names.entry_names(raw):        # a name must lead to one entry only
        if _owner.setdefault(names.name_key(n), raw["id"]) != raw["id"]:
            errors.append(f"care guide {f.name}: the name '{n}' is also used by {_owner[names.name_key(n)]}")
    ids = {s["id"] for s in raw["sources"]}
    for name, fld in raw["care"].items():
        used = [e["source"] for e in fld.get("evidence", [])] + list(fld.get("sources", []))
        if not set(used) <= ids:
            errors.append(f"care guide {f.name}: {name} names an unknown source")
    guide = raw.get("guide", {})
    for lang in knowledge.GUIDE_LANGUAGES:
        texts = guide.get(lang, {})
        for key in (*knowledge.GUIDE_TEXTS, "tips", "problems"):
            if not texts.get(key):
                errors.append(f"care guide {f.name}: guide.{lang}.{key} missing")
        if lang == "en" and re.search(r"[\u00e4\u00f6\u00fc\u00c4\u00d6\u00dc\u00df]", json.dumps(texts, ensure_ascii=False)):
            errors.append(f"care guide {f.name}: German text in guide.en")
    if len(guide.get("de", {}).get("tips", [])) != len(guide.get("en", {}).get("tips", [])) or len(
            guide.get("de", {}).get("problems", [])) != len(guide.get("en", {}).get("problems", [])):
        errors.append(f"care guide {f.name}: German and English tips/problems differ in number")
    tox = raw.get("toxicity", {})
    if set(knowledge.TOXICITY_GROUPS) - set(tox) or not tox.get("sources"):
        errors.append(f"care guide {f.name}: toxicity needs cats, dogs, horses, humans and sources")
    profile = knowledge.build_profile(raw, "topdry", strict=True)
    for key in ("watering_group", "growth_months", "fertilize_interval_days", "temp_min_c"):
        if profile.quality[key] != "verified":
            errors.append(f"care guide {f.name}: {key} is not confirmed by 2 sources ({profile.notes.get(key)})")

# the care guide view returns exactly the attributes that are kept out of the recorder
_view = next(n for n in ast.walk(ast.parse((R / "coordinator.py").read_text()))
             if isinstance(n, ast.FunctionDef) and n.name == "care_guide")
_ret = next(n for n in ast.walk(_view) if isinstance(n, ast.Return) and isinstance(n.value, ast.Dict))
_attrs = next(ast.literal_eval(n.value) for n in ast.walk(ast.parse((R / "const.py").read_text()))
              if isinstance(n, ast.AnnAssign) and getattr(n.target, "id", "") == "CARE_GUIDE_ATTRIBUTES")
if [k.value for k in _ret.value.keys] != list(_attrs):
    errors.append("coordinator.care_guide keys differ from CARE_GUIDE_ATTRIBUTES")

print("\n".join(errors) if errors else "static checks: all passed")
sys.exit(1 if errors else 0)
