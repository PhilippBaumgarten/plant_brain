"""Botanical names: parsing, normalisation, species-file matching and the
interpretation of the online name check (GBIF). Pure Python, unit-testable.

A plant is identified by its botanical name, as precisely as the owner knows it:
    Barkeria skinneri                         species
    Phalaenopsis amabilis subsp. rosenstromii infraspecific taxon
    Monstera deliciosa 'Thai Constellation'   cultivar of a species
    Phalaenopsis hybrid, Phalaenopsis 'Golden Peoker'   hybrid / cultivar of a genus
A genus alone ("Phalaenopsis") or "sp." is rejected: it is not precise enough.
The friendly name ("Orchid") is separate and can change at any time.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Any

HYBRID_SIGN = "×"
_QUOTES = str.maketrans({c: "'" for c in "‘’‚‛´`“”„\""})
_RANKS = {"subsp.": "subsp.", "subsp": "subsp.", "ssp.": "subsp.", "ssp": "subsp.",
          "var.": "var.", "var": "var.", "f.": "f.", "fo.": "f.", "forma": "f."}
_HYBRID_WORDS = {"hybrid", "hybrids", "hybride", "hybriden"}
_UNSPECIFIC = {"sp.", "sp", "spp.", "spp", "cf.", "aff."}
_GENUS = re.compile(r"[A-Za-z][A-Za-z-]+")
_EPITHET = re.compile(r"[a-z][a-z-]+")


class InvalidName(ValueError):
    """The text is not a usable botanical name. `reason` is a translation key suffix."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class BotanicalName:
    genus: str
    epithet: str | None = None
    infra_rank: str | None = None
    infra: str | None = None
    cultivar: str | None = None
    hybrid_group: bool = False
    nothogenus: bool = False
    nothospecies: bool = False

    @property
    def genus_part(self) -> str:
        return f"{HYBRID_SIGN} {self.genus}" if self.nothogenus else self.genus

    @property
    def species(self) -> str | None:
        """Genus + species epithet, or None for hybrids/cultivars of a genus."""
        if self.epithet is None:
            return None
        sign = f"{HYBRID_SIGN} " if self.nothospecies else ""
        return f"{self.genus_part} {sign}{self.epithet}"

    @property
    def query_name(self) -> str:
        """Name used for the taxonomic check: no cultivar, no 'hybrid'."""
        base = self.species or self.genus_part
        if self.infra:
            base += f" {self.infra_rank} {self.infra}" if self.infra_rank else f" {self.infra}"
        return base

    @property
    def canonical(self) -> str:
        out = self.query_name
        if self.hybrid_group:
            out += " hybrid"
        if self.cultivar:
            out += f" '{self.cultivar}'"
        return out

    @property
    def precision(self) -> str:
        if self.epithet is None:
            return "hybrid"
        if self.cultivar:
            return "cultivar"
        if self.infra:
            return "infraspecific"
        return "species"

    def keys(self, level: str) -> list[str]:
        """Lookup keys for species-file matching, most precise first."""
        if level == "exact":
            return [name_key(self.canonical)]
        if level == "species":
            out = [k for k in (self.query_name if self.infra else None, self.species) if k]
            return [name_key(k) for k in out if name_key(k) != name_key(self.canonical)]
        if level == "genus":
            return [name_key(self.genus)]
        raise ValueError(level)

    def with_base(self, base: str) -> str:
        """Same cultivar/hybrid suffix on another base name (accepted or corrected name)."""
        try:
            other = parse(base)
        except InvalidName:
            suffix = (" hybrid" if self.hybrid_group else "") + (f" '{self.cultivar}'" if self.cultivar else "")
            return base.strip() + suffix
        return replace(other, cultivar=self.cultivar or other.cultivar,
                       hybrid_group=self.hybrid_group or other.hybrid_group).canonical


def _clean(text: str) -> str:
    return " ".join(str(text).translate(_QUOTES).split())


def _is_authorship(tokens: list[str]) -> bool:
    """Trailing author citation like "(Bateman ex Lindl.) Paxton" or "L.".

    Capitalised words without any abbreviation mark are not taken as authors:
    they are more likely an unquoted cultivar ("Thai Constellation").
    """
    first = tokens[0]
    if not (first[0].isupper() or first[0] == "(" or first in ("ex", "&", "et")):
        return False
    return any("." in t or "(" in t or ")" in t or t in ("ex", "&", "et") for t in tokens)


def parse(text: str) -> BotanicalName:
    """Parse and normalise a botanical name (authorship is dropped)."""
    s = _clean(text)
    cultivar = None
    if (m := re.search(r"'([^']+)'\s*$", s)) or (m := re.search(r"\bcv\.?\s+(.+)$", s, re.IGNORECASE)):
        cultivar = " ".join(m.group(1).split())
        s = s[: m.start()].strip()
    tokens = [HYBRID_SIGN if t in ("x", "X", HYBRID_SIGN) else t for t in s.split()]
    nothogenus = bool(tokens) and tokens[0] == HYBRID_SIGN
    if nothogenus:
        tokens = tokens[1:]
    if not tokens or not _GENUS.fullmatch(tokens[0]):
        raise InvalidName("format")
    genus = tokens[0][0].upper() + tokens[0][1:].lower()
    rest = tokens[1:]
    epithet = infra_rank = infra = None
    hybrid_group = nothospecies = False

    if rest and rest[0].lower() in _HYBRID_WORDS:
        hybrid_group, rest = True, rest[1:]
    elif rest and rest[0].lower() in _UNSPECIFIC:
        raise InvalidName("unspecific")
    elif rest:
        if rest[0] == HYBRID_SIGN:
            nothospecies, rest = True, rest[1:]
        if rest and len(rest[0]) > 2 and rest[0].isupper():
            rest = [rest[0].lower(), *rest[1:]]   # "SKINNERI" typed in capitals
        if rest and _EPITHET.fullmatch(rest[0]):
            epithet, rest = rest[0], rest[1:]
            if len(rest) >= 2 and rest[0].lower() in _RANKS and _EPITHET.fullmatch(rest[1]):
                infra_rank, infra, rest = _RANKS[rest[0].lower()], rest[1], rest[2:]
        elif rest and not cultivar:
            # "Monstera Thai Constellation" or "Barkeria Skinneri": ambiguous, ask for the proper form
            raise InvalidName("cultivar_quotes")
    if rest and not _is_authorship(rest):
        raise InvalidName("cultivar_quotes" if rest[0][0].isupper() else "format")
    if epithet is None and not hybrid_group and not cultivar:
        raise InvalidName("genus_only")
    return BotanicalName(genus, epithet, infra_rank, infra, cultivar, hybrid_group, nothogenus, nothospecies)


def try_parse(text: str | None) -> BotanicalName | None:
    if not text:
        return None
    try:
        return parse(text)
    except InvalidName:
        return None


def name_key(text: str) -> str:
    """Comparison key: case-, quote- and hybrid-sign-insensitive."""
    s = _clean(text).lower().replace(HYBRID_SIGN, "x")
    return " ".join(s.split())


def file_key(text: str) -> str:
    """Key of a name written in a species file (genus files hold a single word)."""
    parsed = try_parse(text)
    return name_key(parsed.canonical if parsed else text)


def slug(name: BotanicalName) -> str:
    """Suggested species-file id, like barkeria_skinneri."""
    return re.sub(r"[^a-z0-9]+", "_", name_key(name.canonical)).strip("_")[:64]


# ---------------------------------------------------------------- species files
def match_species(kb: dict[str, dict], name: BotanicalName | None, accepted: str | None = None,
                  override: str | None = None) -> tuple[str | None, str]:
    """Find the best species file. Returns (species_id, level).

    level: manual (override) | exact | species (cultivar/subspecies falls back to the
    species) | genus (a file with rank "genus", e.g. for hybrids) | none.
    The accepted name from the online check is tried after the entered name.
    """
    if override and override in kb:
        return override, "manual"
    index: dict[str, str] = {}
    for sid, raw in sorted(kb.items()):
        names = [raw.get("botanical_name"), *(raw.get("synonyms") or [])]
        for n in names:
            if isinstance(n, str) and n.strip():
                index.setdefault(file_key(n), sid)
    candidates = [n for n in (name, try_parse(accepted)) if n is not None]
    for level in ("exact", "species", "genus"):
        for cand in candidates:
            for key in cand.keys(level):
                if key in index:
                    sid = index[key]
                    if level == "genus" and kb[sid].get("rank", "species") != "genus":
                        continue
                    return sid, level
    return None, "none"


# ---------------------------------------------------------------- online check
@dataclass(frozen=True)
class NameCheck:
    """status: accepted | synonym | corrected | higher_rank | not_found | ambiguous | offline"""

    status: str
    suggestion: str | None = None
    key: str | None = None
    family: str | None = None
    rank: str | None = None

    def as_dict(self, checked: str) -> dict[str, Any]:
        return {"status": self.status, "accepted_name": self.suggestion if self.status == "synonym" else None,
                "gbif_key": self.key, "family": self.family, "rank": self.rank, "checked": checked}


_SYNONYM_STATUS = {"SYNONYM", "AMBIGUOUS_SYNONYM", "MISAPPLIED", "HETEROTYPIC_SYNONYM", "HOMOTYPIC_SYNONYM"}


def interpret_gbif(payload: Any, name: BotanicalName) -> NameCheck:
    """Interpret a GBIF species match response (v2, tolerant of v1 fields)."""
    if not isinstance(payload, dict):
        return NameCheck("offline")
    diag = payload.get("diagnostics") or {}
    match_type = str(diag.get("matchType") or payload.get("matchType") or "NONE").upper()
    usage = payload.get("usage") or ({"canonicalName": payload.get("canonicalName"), "key": payload.get("usageKey"),
                                      "rank": payload.get("rank"), "status": payload.get("status")}
                                     if payload.get("usageKey") else {})
    if match_type in ("NONE", "UNSUPPORTED") or not usage:
        return NameCheck("not_found")
    family = payload.get("family") or next(
        (c.get("name") for c in payload.get("classification") or [] if str(c.get("rank", "")).upper() == "FAMILY"),
        None)
    rank = str(usage.get("rank") or "").upper() or None
    key = str(usage["key"]) if usage.get("key") is not None else None
    matched = usage.get("canonicalName") or usage.get("name")
    if match_type == "AMBIGUOUS":
        return NameCheck("ambiguous", None, None, family, rank)
    if match_type == "HIGHERRANK":
        if name.epithet is None and matched and name_key(matched) == name_key(name.genus):
            return NameCheck("accepted", None, key, family, rank)
        return NameCheck("higher_rank", matched, key, family, rank)
    synonym = bool(payload.get("synonym")) or str(usage.get("status") or "").upper() in _SYNONYM_STATUS
    accepted = payload.get("acceptedUsage") or {}
    accepted_name = accepted.get("canonicalName") or accepted.get("name") or payload.get("accepted")
    if synonym and accepted_name:
        acc_key = accepted.get("key") if accepted.get("key") is not None else payload.get("acceptedUsageKey")
        return NameCheck("synonym", name.with_base(accepted_name), str(acc_key) if acc_key is not None else key,
                         family, str(accepted.get("rank") or rank or "").upper() or None)
    if matched and name_key(matched) != name_key(name.query_name):
        return NameCheck("corrected", name.with_base(matched), key, family, rank)
    return NameCheck("accepted", None, key, family, rank)
