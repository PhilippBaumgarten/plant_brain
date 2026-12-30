"""Species knowledge base: loading, validation and consensus."""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .consensus import MAX_TRUSTED_TIER, MIN_AGREEING, Source, decide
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
    "dli_min": None,
    "dli_max": None,
}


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

    def get(self, key: str) -> Any:
        return self.values.get(key)

    @property
    def data_quality(self) -> str:
        q = set(self.quality.values())
        if self.species_id is None:
            return "no_species_data"
        if "default" in q:
            return "partial"
        if "disputed" in q:
            return "disputed"
        return "verified"


def validate_species(data: Any) -> dict[str, Any]:
    """Minimal structural validation (raises InvalidSpecies)."""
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
    syn = data.get("synonyms", [])
    if not isinstance(syn, list) or not all(isinstance(x, str) for x in syn):
        raise InvalidSpecies("synonyms must be a list of names")
    srcs = data.get("sources")
    if not isinstance(srcs, list) or not all(isinstance(s, dict) and isinstance(s.get("id"), int) for s in srcs):
        raise InvalidSpecies("sources must be a list with integer ids")
    return data


def _sources(raw: dict) -> dict[int, Source]:
    out = {}
    for s in raw.get("sources", []):
        host = urlparse(s.get("url") or "").netloc.lower().removeprefix("www.")
        out[s["id"]] = Source(s["id"], int(s.get("tier", 3)), host or f"title:{s.get('title', s['id'])}")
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
        trusted = any(src[i].tier <= MAX_TRUSTED_TIER for i in ids)
        if fld.get("status") == "verified" and len(origins) >= MIN_AGREEING and trusted:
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
                       raw.get("common_names") or {})
