"""Consensus engine: derive one care value from several independent sources.

Pure Python (no Home Assistant import) so it can be unit tested anywhere.

Rules
- A value is "verified" when at least MIN_AGREEING independent sources agree. Every kind of
  source counts, shop and magazine pages included; the "tier" in an entry is information only.
- Sources from the same web host count once (independence).
- Numbers agree when their ranges overlap (a single number n is read as
  n +/- REL_TOL). Lists of months agree per month. Categories agree when equal.
- Without agreement the value is "disputed": the conservative choice is used
  and flagged. Fewer than two sources: "insufficient" (integration default).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from statistics import median
from typing import Any

MIN_AGREEING = 2
REL_TOL = 0.25

# Which end of an agreeing range is the safe choice
STRATEGY: dict[str, str] = {
    "fertilize_interval_days": "max",          # rarer feeding is safer
    "winter_fertilize_interval_days": "max",
    "repot_interval_years": "median",
    "repot_fertilize_pause_weeks": "max",      # longer pause after repotting is safer
    "rotate_interval_days": "median",
    "temp_min_c": "max",                        # stricter lower limit
    "temp_max_c": "min",                        # stricter upper limit
    "temp_opt_min_c": "median",                 # optimal range: shown, never alarmed
    "temp_opt_max_c": "median",
    "humidity_opt_min_pct": "median",
    "humidity_opt_max_pct": "median",
    "humidity_min_pct": "max",
    "dli_min": "max",
    "dli_max": "min",
    "drain_factor": "median",
}
# Absolute tolerances where a relative one makes no sense
ABS_TOL: dict[str, float] = {"temp_min_c": 2.0, "temp_max_c": 2.0, "humidity_min_pct": 10.0,
                             "temp_opt_min_c": 2.0, "temp_opt_max_c": 2.0,
                             "humidity_opt_min_pct": 10.0, "humidity_opt_max_pct": 10.0}
CATEGORICAL = {"watering_group"}
MONTH_FIELDS = {"growth_months", "repot_months"}
# Tie-break for watering: the drier group is the conservative choice
DRYNESS = ["moist", "topdry", "mostlydry", "orchid_bark", "succulent"]


@dataclass
class Source:
    sid: int
    origin: str  # host or title, used for independence


@dataclass
class Verdict:
    status: str                  # verified | disputed | insufficient
    value: Any = None
    agreeing: list[int] = field(default_factory=list)
    note: str = ""


def _independent(ids: list[int], src: dict[int, Source]) -> list[int]:
    seen: set[str] = set()
    out = []
    for i in ids:
        o = src[i].origin
        if o not in seen:
            seen.add(o)
            out.append(i)
    return out


def _interval(v: Any, name: str = "") -> tuple[float, float]:
    """Matching interval: a stated range as is, a single number with tolerance."""
    if isinstance(v, (list, tuple)) and len(v) == 2:
        lo, hi = float(v[0]), float(v[1])
        return (min(lo, hi), max(lo, hi))
    x = float(v)
    d = ABS_TOL.get(name, abs(x) * REL_TOL)
    return (x - d, x + d)


def _stated(v: Any) -> list[float]:
    """Values a source literally states (a number, or both ends of a range)."""
    return [float(x) for x in v] if isinstance(v, (list, tuple)) else [float(v)]


def _pick(values: list[float], strategy: str) -> float:
    return {"max": max, "min": min}.get(strategy, median)(values)


def _round_like(x: float, raws: list[Any]) -> float | int:
    flat = [r for v in raws for r in (v if isinstance(v, (list, tuple)) else [v])]
    return int(round(x)) if all(isinstance(r, int) for r in flat) else round(x, 1)


def _numeric(name: str, ev: list[tuple[int, Any]], src: dict[int, Source]) -> Verdict:
    items = [(sid, _interval(v, name), v) for sid, v in ev]
    points = sorted({p for _, (a, b), _ in items for p in (a, b)})
    strat = STRATEGY.get(name, "median")
    best: list = []
    best_key: tuple[int, float] = (0, 0.0)
    for p in points:
        grp = [it for it in items if it[1][0] <= p <= it[1][1]]
        ids = _independent([g[0] for g in grp], src)
        # equally large agreeing groups: the conservative one (later point for "max", earlier otherwise)
        key = (len(ids), p if strat == "max" else 0.0)
        if key > best_key:
            best, best_key = grp, key
    ids = _independent([g[0] for g in best], src)
    if len(ids) >= MIN_AGREEING:
        group = [g for g in best if g[0] in ids]
        # only values a source states AND every agreeing source accepts
        cands = [x for g in group for x in _stated(g[2])
                 if all(o[1][0] <= x <= o[1][1] for o in group)]
        if not cands:
            lo = max(g[1][0] for g in group)
            hi = min(g[1][1] for g in group)
            cands = [(lo + hi) / 2]
        return Verdict("verified", _round_like(_pick(cands, strat), [g[2] for g in group]), ids)
    cands = [x for _, v in ev for x in _stated(v)]
    return Verdict("disputed", _round_like(_pick(cands, strat), [v for _, v in ev]),
                   [s for s, _ in ev], "no agreement, conservative value")


def _months(ev: list[tuple[int, Any]], src: dict[int, Source]) -> Verdict:
    per_month: dict[int, list[int]] = {}
    for sid, months in ev:
        for m in months:
            per_month.setdefault(int(m), []).append(sid)
    agreed = sorted(m for m, ids in per_month.items()
                    if len(_independent(ids, src)) >= MIN_AGREEING)
    if agreed:
        ids = sorted({i for m in agreed for i in per_month[m]})
        return Verdict("verified", agreed, ids)
    top = max((len(v) for v in per_month.values()), default=0)
    return Verdict("disputed", sorted(m for m, v in per_month.items() if len(v) == top),
                   [s for s, _ in ev], "no agreement, most frequent months")


def _categorical(ev: list[tuple[int, Any]], src: dict[int, Source]) -> Verdict:
    votes: dict[Any, list[int]] = {}
    for sid, v in ev:
        votes.setdefault(v, []).append(sid)
    ranked = sorted(votes.items(), key=lambda kv: (len(_independent(kv[1], src)),
                    DRYNESS.index(kv[0]) if kv[0] in DRYNESS else -1), reverse=True)
    val, ids = ranked[0]
    ids = _independent(ids, src)
    if len(ids) >= MIN_AGREEING:
        top_n = len(ids)
        rivals = [k for k, v in ranked[1:] if len(_independent(v, src)) == top_n]
        if not rivals:
            return Verdict("verified", val, ids)
    return Verdict("disputed", val, [s for s, _ in ev], "no clear majority, drier group chosen")


def decide(name: str, evidence: list[dict[str, Any]], sources: dict[int, Source]) -> Verdict:
    ev = [(int(e["source"]), e["value"]) for e in evidence
          if isinstance(e, dict) and e.get("source") in sources and e.get("value") is not None]
    if len(_independent([s for s, _ in ev], sources)) < MIN_AGREEING:
        return Verdict("insufficient", None, [s for s, _ in ev], "fewer than two independent sources")
    if name in CATEGORICAL:
        return _categorical(ev, sources)
    if name in MONTH_FIELDS:
        return _months(ev, sources)
    return _numeric(name, ev, sources)
