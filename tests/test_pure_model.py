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


def test_learning():
    k = 1.0
    for _ in range(8):
        k = model.learn_k(k, predicted=40, observed=model.observed_level("topdry", "bone_dry"))
    assert k > 1.2
    assert model.learn_k(1.0, 40, model.observed_level("topdry", "wet")) < 1.0


SRC = {1: consensus.Source(1, 1, "rhs.org.uk"), 2: consensus.Source(2, 2, "aos.org"),
       3: consensus.Source(3, 3, "magazin.de"), 4: consensus.Source(4, 3, "magazin.de")}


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


def test_needs_trusted_source():
    src = {3: consensus.Source(3, 3, "a.de"), 5: consensus.Source(5, 3, "b.de")}
    v = consensus.decide("repot_interval_years", [{"source": 3, "value": 2}, {"source": 5, "value": 2}], src)
    assert v.status == "disputed"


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


def test_template_is_valid():
    tpl = json.loads((ROOT.parents[1] / "species_template" / "_TEMPLATE.json").read_text(encoding="utf-8"))
    knowledge.validate_species(tpl)
    p = knowledge.build_profile(tpl, "moist")
    assert p.quality["watering_group"] == "verified"
