"""Care guide ("Pflegebibel"): loading, validation and consensus.

An entry holds care values with per-source evidence (checked by the consensus engine), and
the care guide texts in German and English: how to water and feed, temperature, humidity,
light, repotting, toxicity, propagation, tips and a problem table.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .consensus import MIN_AGREEING, MONTH_FIELDS, Source, decide
from .model import GROUPS

_LOGGER = logging.getLogger(__name__)
SPECIES_ID = re.compile(r"^[a-z0-9_]{2,64}$")
RANKS = {"species", "infraspecific", "cultivar", "genus"}

DEFAULTS: dict[str, Any] = {
    "watering_group": None,
    "drain_factor": 1.0,
    "growth_months": [3, 4, 5, 6, 7, 8, 9],
    "fertilize_interval_days": 14,
    "winter_fertilize_interval_days": None,
    "repot_interval_years": 2,
    "repot_months": [3, 4, 5],
    "repot_fertilize_pause_weeks": 6,
    "rotate_interval_days": 21,
    "temp_min_c": 15,
    "temp_max_c": 28,
    "humidity_min_pct": 40,
    "temp_opt_min_c": None,
    "temp_opt_max_c": None,
    "humidity_opt_min_pct": None,
    "humidity_opt_max_pct": None,
    "dli_min": None,
    "dli_max": None,
}


# the values every entry should have: watering, feeding, temperature and humidity limits, repotting
CORE_KEYS = ("watering_group", "growth_months", "fertilize_interval_days", "temp_min_c", "temp_max_c",
             "humidity_min_pct", "repot_interval_years")
GUIDE_TEXTS = ("summary", "watering", "fertilizing", "temperature", "humidity", "light", "repotting",
               "toxicity", "propagation")
GUIDE_LANGUAGES = ("de", "en")
PROBLEM_KEYS = ("symptom", "cause", "fix")
TOXICITY_GROUPS = ("cats", "dogs", "horses", "humans")
TOXICITY_LEVELS = {"toxic", "mildly_toxic", "irritant", "non_toxic", "unknown"}


class InvalidSpecies(ValueError):
    """Species file does not match the schema."""


@dataclass
class CareProfile:
    species_id: str | None
    botanical_name: str | None
    values: dict[str, Any]
    quality: dict[str, str] = field(default_factory=dict)
    notes: dict[str, str] = field(default_factory=dict)
    agreeing: dict[str, list[int]] = field(default_factory=dict)
    sources: list[dict[str, Any]] = field(default_factory=list)
    reviewed: str | None = None
    approved_by: str | None = None
    common_names: dict[str, str] = field(default_factory=dict)
    guide: dict[str, dict[str, Any]] = field(default_factory=dict)
    toxicity: dict[str, Any] = field(default_factory=dict)

    def get(self, key: str) -> Any:
        return self.values.get(key)

    def texts(self, language: str) -> dict[str, Any]:
        """Care guide texts in the language, else English, else German."""
        return self.guide.get(language) or self.guide.get("en") or self.guide.get("de") or {}

    def display_name(self, language: str) -> str | None:
        common = self.common_names.get(language) or self.common_names.get("en")
        if self.botanical_name and common:
            return f"{self.botanical_name} ({common})"
        return self.botanical_name

    @property
    def data_quality(self) -> str:
        """Summary over the values the reminders rely on (optional extras like DLI do not count)."""
        q = {self.quality.get(k, "default") for k in CORE_KEYS}
        if self.species_id is None:
            return "no_species_data"
        if "default" in q:
            return "partial"
        if "disputed" in q:
            return "disputed"
        return "verified"


def validate_species(data: Any) -> dict[str, Any]:
    """Check an entry so that nothing in it can fail later, at setup or at an update (raises InvalidSpecies)."""
    try:
        _check_entry(data)
    except InvalidSpecies:
        raise
    except (TypeError, ValueError, KeyError, AttributeError) as err:
        raise InvalidSpecies(f"malformed entry: {err}") from err
    return data


def _check_entry(data: Any) -> None:
    if not isinstance(data, dict):
        raise InvalidSpecies("not an object")
    if not isinstance(data.get("id"), str) or not SPECIES_ID.match(data["id"]):
        raise InvalidSpecies("id must match [a-z0-9_]{2,64}")
    if not isinstance(data.get("care"), dict):
        raise InvalidSpecies("care missing")
    if not isinstance(data.get("botanical_name"), str) or not data["botanical_name"].strip():
        raise InvalidSpecies("botanical_name missing")
    if data.get("rank", "species") not in RANKS:
        raise InvalidSpecies(f"rank must be one of {sorted(RANKS)}")
    for key in ("synonyms", "aliases"):
        names = data.get(key, [])
        if not isinstance(names, list) or not all(isinstance(x, str) for x in names):
            raise InvalidSpecies(f"{key} must be a list of names")
    common = data.get("common_names", {})
    if not isinstance(common, dict) or not all(isinstance(x, str) for x in common.values()):
        raise InvalidSpecies("common_names must map a language to a name")
    srcs = data.get("sources")
    if not isinstance(srcs, list) or not all(isinstance(s, dict) and isinstance(s.get("id"), int) for s in srcs):
        raise InvalidSpecies("sources must be a list with integer ids")
    _validate_guide(data.get("guide", {}))
    _validate_toxicity(data.get("toxicity", {}), {s["id"] for s in srcs})
    values = build_profile(data, "topdry", strict=False).values
    if bad := sorted(k for k, v in values.items() if not _valid_value(k, v)):
        raise InvalidSpecies(f"invalid care value for {', '.join(bad)}")


def _valid_value(name: str, value: Any) -> bool:
    if name == "watering_group":
        return isinstance(value, str) and value in GROUPS
    if name in MONTH_FIELDS:
        return isinstance(value, list) and all(type(m) is int and 1 <= m <= 12 for m in value)
    return value is None or (type(value) in (int, float) and (value >= 0 or name.startswith("temp_")))


def _validate_guide(guide: Any) -> None:
    if not isinstance(guide, dict):
        raise InvalidSpecies("guide must map a language to its texts")
    for lang, texts in guide.items():
        if not isinstance(texts, dict):
            raise InvalidSpecies(f"guide.{lang} must be an object")
        for key, value in texts.items():
            if key in GUIDE_TEXTS and not isinstance(value, str):
                raise InvalidSpecies(f"guide.{lang}.{key} must be a text")
            if key == "tips" and not (isinstance(value, list) and all(isinstance(x, str) for x in value)):
                raise InvalidSpecies(f"guide.{lang}.tips must be a list of texts")
            if key == "problems" and not (isinstance(value, list) and all(
                    isinstance(x, dict) and all(isinstance(x.get(k), str) for k in PROBLEM_KEYS) for x in value)):
                raise InvalidSpecies(f"guide.{lang}.problems needs symptom, cause and fix texts")


def _validate_toxicity(tox: Any, source_ids: set[int]) -> None:
    if not isinstance(tox, dict):
        raise InvalidSpecies("toxicity must be an object")
    if not all(isinstance(tox[g], str) and tox[g] in TOXICITY_LEVELS for g in TOXICITY_GROUPS if g in tox):
        raise InvalidSpecies(f"toxicity levels must be one of {sorted(TOXICITY_LEVELS)}")
    cited = tox.get("sources", [])
    if not isinstance(cited, list) or not all(type(i) is int and i in source_ids for i in cited):
        raise InvalidSpecies("toxicity.sources must name sources of the entry")


def _sources(raw: dict) -> dict[int, Source]:
    out = {}
    for s in raw.get("sources", []):
        host = urlparse(s.get("url") or "").netloc.lower().removeprefix("www.")
        out[s["id"]] = Source(s["id"], host or f"title:{s.get('title', s['id'])}")
    return out


def load_species_files(paths: list[Path]) -> dict[str, dict]:
    """Blocking: run in executor. Later paths override earlier ones."""
    out: dict[str, dict] = {}
    for base in paths:
        if not base.is_dir():
            continue
        for f in sorted(base.glob("*.json")):
            if f.name.startswith("_"):
                continue
            try:
                data = validate_species(json.loads(f.read_text(encoding="utf-8")))
            except (ValueError, OSError) as err:
                _LOGGER.error("Ignoring species file %s: %s", f, err)
                continue
            out[data["id"]] = data
    return out


def build_profile(raw: dict | None, fallback_group: str, strict: bool = True) -> CareProfile:
    """Build the care profile.

    strict=True (default): only verified values are used; disputed values are
    reported but the integration default applies. strict=False: disputed values
    are used with the conservative choice, flagged as disputed.
    """
    values = dict(DEFAULTS)
    values["watering_group"] = fallback_group
    quality = {k: "default" for k in DEFAULTS}
    if raw is None:
        return CareProfile(None, None, values, quality)
    src = _sources(raw)
    notes: dict[str, str] = {}
    agreeing: dict[str, list[int]] = {}
    for name, fld in raw.get("care", {}).items():
        if name not in DEFAULTS or not isinstance(fld, dict):
            continue
        if isinstance(fld.get("evidence"), list):
            v = decide(name, fld["evidence"], src)
            if v.status == "verified" or (v.status == "disputed" and not strict):
                values[name], quality[name] = v.value, v.status
                agreeing[name] = v.agreeing
            elif v.status == "disputed":
                notes[name] = f"disputed (sources disagree), default used; conservative value would be {v.value}"
                continue
            if v.note:
                notes[name] = v.note
            continue
        # declared status without per-source evidence: still enforce the rule
        ids = [i for i in fld.get("sources", []) if i in src]
        origins = {src[i].origin for i in ids}
        if fld.get("status") == "verified" and len(origins) >= MIN_AGREEING:
            values[name], quality[name] = fld.get("value"), "verified"
            agreeing[name] = ids
        elif fld.get("status") == "verified":
            notes[name] = "declared verified but fails the source rule, default used"
        elif fld.get("status") == "disputed" and ids:
            if strict:
                notes[name] = "disputed, default used"
            else:
                values[name], quality[name] = fld.get("value"), "disputed"
                notes[name] = fld.get("note", "disputed")
    if values["watering_group"] not in GROUPS:
        values["watering_group"], quality["watering_group"] = fallback_group, "default"
    return CareProfile(raw["id"], raw.get("botanical_name"), values, quality, notes, agreeing,
                       raw.get("sources", []), raw.get("reviewed"), raw.get("approved_by"),
                       raw.get("common_names") or {}, raw.get("guide") or {}, raw.get("toxicity") or {})
