"""Model, consensus and knowledge tests (run without Home Assistant)."""
import json

from tests._pure import ROOT, consensus, knowledge, model


def test_vpd():
    assert 0.9 < model.vpd_kpa(21, 40) < 1.6
    assert model.vpd_kpa(20, 100) == 0


def test_heating_terracotta_small_pot_dry_faster():
    base = model.drain_pct_per_hour("topdry", 1, model.vpd_kpa(22, 60), 6, 14, "plastic", False)
    assert model.drain_pct_per_hour("topdry", 1, model.vpd_kpa(23, 30), 6, 14, "plastic", False) > base
    ref = model.drain_pct_per_hour("topdry", 1, 0.8, 6, 14, "plastic", False)
    assert model.drain_pct_per_hour("topdry", 1, 0.8, 6, 14, "terracotta", False) > ref
    assert model.drain_pct_per_hour("topdry", 1, 0.8, 6, 9, "plastic", False) > ref
    assert model.drain_pct_per_hour("topdry", 1, 0.8, 6, 14, "plastic", True) < ref


def test_soil_states_follow_the_check_depth():
    for name, group in model.GROUPS.items():
        t = group.threshold_pct
        levels = [model.observed_level(name, s) for s in ("wet", "still_moist", "dry", "bone_dry")]
        assert levels == sorted(levels, reverse=True) and levels[2] == t
        # still moist: checked at the reminder, wait about two days (one to five, slow groups longer)
        assert 1 <= (levels[1] - t) / group.base_drain_pct_day <= 5.5
        assert model.learn_k(1.0, t, levels[1]) < 1.0 < model.learn_k(1.0, t, levels[3])


def test_learning():
    k = 1.0
    for _ in range(8):
        k = model.learn_k(k, predicted=40, observed=model.observed_level("topdry", "bone_dry"))
    assert k > 1.2
    assert model.learn_k(1.0, 40, model.observed_level("topdry", "wet")) < 1.0


SRC = {1: consensus.Source(1, "rhs.org.uk"), 2: consensus.Source(2, "aos.org"),
       3: consensus.Source(3, "magazin.de"), 4: consensus.Source(4, "magazin.de")}


def test_numeric_value_is_stated_and_accepted_by_all():
    ev = [{"source": 1, "value": 14}, {"source": 2, "value": [14, 21]}, {"source": 3, "value": 60}]
    v = consensus.decide("fertilize_interval_days", ev, SRC)
    assert v.status == "verified" and v.agreeing == [1, 2] and v.value == 14


def test_temperature_absolute_tolerance_and_conservative():
    v = consensus.decide("temp_min_c", [{"source": 1, "value": 16}, {"source": 3, "value": 18}], SRC)
    assert v.status == "verified" and v.value == 18
    v = consensus.decide("temp_min_c", [{"source": 1, "value": 12}, {"source": 2, "value": 18}], SRC)
    assert v.status == "disputed" and v.value == 18


def test_same_host_counts_once():
    v = consensus.decide("repot_interval_years", [{"source": 3, "value": 2}, {"source": 4, "value": 2}], SRC)
    assert v.status == "insufficient"


def test_two_websites_agree_shops_count():
    """Two agreeing pages from different websites suffice, whatever kind of site they are."""
    src = {3: consensus.Source(3, "a.de"), 5: consensus.Source(5, "b.de")}
    v = consensus.decide("repot_interval_years", [{"source": 3, "value": 2}, {"source": 5, "value": 2}], src)
    assert v.status == "verified" and v.value == 2


def test_categorical_and_months():
    v = consensus.decide("watering_group", [{"source": 1, "value": "topdry"}, {"source": 2, "value": "topdry"},
                                            {"source": 3, "value": "moist"}], SRC)
    assert (v.status, v.value) == ("verified", "topdry")
    v = consensus.decide("watering_group", [{"source": 1, "value": "topdry"}, {"source": 2, "value": "mostlydry"}], SRC)
    assert (v.status, v.value) == ("disputed", "mostlydry")
    v = consensus.decide("growth_months", [{"source": 1, "value": [3, 4, 5, 6, 7, 8, 9]},
                                           {"source": 2, "value": [4, 5, 6, 7, 8]},
                                           {"source": 3, "value": [3, 4, 5, 6, 7, 8, 9, 10]}], SRC)
    assert v.value == [3, 4, 5, 6, 7, 8, 9]


def test_profile_strict_vs_lenient():
    raw = {"id": "x", "sources": [{"id": 1, "tier": 1, "url": "https://rhs.org.uk/a"},
                                  {"id": 2, "tier": 2, "url": "https://aos.org/b"}],
           "care": {"watering_group": {"evidence": [{"source": 1, "value": "topdry"}, {"source": 2, "value": "mostlydry"}]},
                    "fertilize_interval_days": {"evidence": [{"source": 1, "value": 14}, {"source": 2, "value": 14}]},
                    "repot_interval_years": {"value": 5, "status": "verified", "sources": [1]}}}
    strict = knowledge.build_profile(raw, "moist", strict=True)
    assert strict.get("watering_group") == "moist" and strict.quality["watering_group"] == "default"
    assert strict.get("fertilize_interval_days") == 14 and strict.quality["fertilize_interval_days"] == "verified"
    assert strict.quality["repot_interval_years"] == "default"
    lenient = knowledge.build_profile(raw, "moist", strict=False)
    assert lenient.get("watering_group") == "mostlydry" and lenient.quality["watering_group"] == "disputed"


def test_bundled_care_guide_is_complete():
    kb = knowledge.load_species_files([ROOT / "knowledge"])
    assert {"aglaonema", "dracaena_trifasciata", "echeveria_pulidonis", "phalaenopsis"} <= set(kb)
    for sid, raw in kb.items():
        p = knowledge.build_profile(raw, "moist")
        assert p.quality["watering_group"] == "verified", sid
        assert p.texts("de")["watering"] and p.texts("en")["watering"], sid
        assert p.texts("fr") == p.texts("en")          # unknown language: English
        assert set(p.toxicity) >= set(knowledge.TOXICITY_GROUPS), sid


def test_null_limit_means_no_reminder():
    raw = {"id": "x", "botanical_name": "X", "sources": [{"id": 1, "url": "https://a.org"}, {"id": 2, "url": "https://b.org"}],
           "care": {"humidity_min_pct": {"value": None, "status": "verified", "sources": [1, 2]}}}
    p = knowledge.build_profile(raw, "topdry")
    assert p.get("humidity_min_pct") is None and p.quality["humidity_min_pct"] == "verified"


def test_guide_validation():
    base = {"id": "xx", "botanical_name": "X", "care": {}, "sources": [{"id": 1}]}
    knowledge.validate_species({**base, "guide": {"de": {"watering": "water it", "tips": ["a"]}},
                                "toxicity": {"cats": "toxic", "sources": [1]}})
    for bad in ({"guide": {"de": {"watering": 3}}}, {"guide": {"de": {"problems": [{"symptom": "a"}]}}},
                {"toxicity": {"cats": "deadly"}}, {"toxicity": {"sources": [9]}}):
        try:
            knowledge.validate_species({**base, **bad})
        except knowledge.InvalidSpecies:
            continue
        raise AssertionError(bad)


def test_ties_pick_the_cautious_value():
    """Two pairs of sources agree with each other: feed less often, keep the stricter upper temperature."""
    ev = [{"source": 1, "value": 14}, {"source": 2, "value": 14}, {"source": 3, "value": 30}, {"source": 5, "value": 30}]
    src = {**SRC, 5: consensus.Source(5, "b.de")}
    assert consensus.decide("fertilize_interval_days", ev, src).value == 30
    ev = [{"source": 1, "value": 24}, {"source": 2, "value": 24}, {"source": 3, "value": 32}, {"source": 5, "value": 32}]
    assert consensus.decide("temp_max_c", ev, src).value == 24


def test_broken_entries_are_rejected_not_crashing():
    base = {"id": "xx", "botanical_name": "X", "sources": [{"id": 1, "url": "https://a.org"}, {"id": 2, "url": "https://b.org"}]}
    two = [1, 2]
    for care in (
        {"temp_min_c": {"evidence": [{"source": 1, "value": "cold"}, {"source": 2, "value": "cold"}]}},
        {"growth_months": {"evidence": [{"source": 1, "value": 4}, {"source": 2, "value": 4}]}},
        {"growth_months": {"value": [0, 13], "status": "verified", "sources": two}},
        {"fertilize_interval_days": {"value": "monthly", "status": "verified", "sources": two}},
        {"fertilize_interval_days": {"value": -5, "status": "verified", "sources": two}},
        {"watering_group": {"evidence": [{"source": 1, "value": ["topdry"]}, {"source": 2, "value": ["topdry"]}]}},
        {"repot_interval_years": {"value": 2, "status": "verified", "sources": 7}},
    ):
        try:
            knowledge.validate_species({**base, "care": care})
        except knowledge.InvalidSpecies:
            continue
        raise AssertionError(care)
    for extra in ({"common_names": ["Fern"]}, {"aliases": "Fern"}, {"toxicity": {"cats": ["toxic"]}},
                  {"toxicity": {"sources": 1}}):
        try:
            knowledge.validate_species({**base, "care": {}, **extra})
        except knowledge.InvalidSpecies:
            continue
        raise AssertionError(extra)
    # a cold limit below zero is fine
    knowledge.validate_species({**base, "care": {"temp_min_c": {"value": -2, "status": "verified", "sources": two}}})


def test_template_is_valid():
    tpl = json.loads((ROOT.parents[1] / "species_template" / "_TEMPLATE.json").read_text(encoding="utf-8"))
    knowledge.validate_species(tpl)
    p = knowledge.build_profile(tpl, "moist")
    assert p.quality["watering_group"] == "verified"
