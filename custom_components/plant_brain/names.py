"""Plant names: free text in, care guide entry out. Pure Python, unit-testable.

The owner types the name as it is on the label ("Aglaonema Silver Bay", "Phalaenopsis hybrid",
"Sansevieria trifasciata 'Laurentii'"). Nothing is checked online and nothing is rejected. An entry
of the care guide fits when one of its names (botanical name, synonym, common name, alias) is the
entered name or its first words; the longest such name wins. So a cultivar finds its species, and
any plant of a genus finds an entry written for the whole genus, but one species never stands in
for another species of its genus.

Level of a match: manual (picked in the care settings) | genus (entry written for a genus) |
exact (the whole name) | species (the first words) | none.
"""
from __future__ import annotations

import re
from typing import Any

_QUOTES = re.compile(r"[\"'\u2018\u2019\u201a\u201b\u201c\u201d\u201e\u00b4`]")
_HYBRID_SIGN = "\u00d7"
# words that say nothing about which entry fits
_NOISE = {"x", "hybrid", "hybrids", "hybride", "hybriden", "cv", "cv.", "sp", "sp.", "spp", "spp."}


def clean(text: str | None) -> str:
    """The name as entered, with single spaces and plain quotes."""
    return " ".join(str(text or "").replace("\u2018", "'").replace("\u2019", "'").split())


def name_key(text: str | None) -> str:
    """Comparison key: case, quotes, hybrid signs and filler words do not matter."""
    s = _QUOTES.sub(" ", str(text or "")).replace(_HYBRID_SIGN, " ").casefold()
    return " ".join(w for w in s.split() if w not in _NOISE)


def entry_names(raw: dict[str, Any]) -> list[str]:
    """Every name an entry answers to: botanical name, synonyms, aliases, common names."""
    names = [raw.get("botanical_name"), *(raw.get("synonyms") or []), *(raw.get("aliases") or [])]
    names += list((raw.get("common_names") or {}).values())
    return [n for n in names if isinstance(n, str) and n.strip()]


def match_entry(kb: dict[str, dict], name: str | None, override: str | None = None) -> tuple[str | None, str]:
    """Find the care guide entry for a plant. Returns (entry id, level)."""
    if override and override in kb:
        return override, "manual"
    words = name_key(name).split()
    best: tuple[int, str | None, str] = (0, None, "none")
    for sid, raw in sorted(kb.items()):
        for entry_name in entry_names(raw):
            key = name_key(entry_name).split()
            if len(key) > best[0] and words[:len(key)] == key:
                level = "genus" if raw.get("rank", "species") == "genus" else (
                    "exact" if len(key) == len(words) else "species")
                best = (len(key), sid, level)
    return best[1], best[2]
