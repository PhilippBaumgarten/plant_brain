"""Plant names are free text: they are only matched to the care guide (no Home Assistant needed)."""
import pytest

from tests._pure import names

KB = {
    "aglaonema": {"id": "aglaonema", "botanical_name": "Aglaonema", "rank": "genus",
                  "common_names": {"de": "Kolbenfaden", "en": "Chinese evergreen"}},
    "dracaena_trifasciata": {"id": "dracaena_trifasciata", "botanical_name": "Dracaena trifasciata",
                             "synonyms": ["Sansevieria trifasciata"], "common_names": {"de": "Bogenhanf"}},
    "echeveria_pulidonis": {"id": "echeveria_pulidonis", "botanical_name": "Echeveria pulidonis"},
    "phalaenopsis": {"id": "phalaenopsis", "botanical_name": "Phalaenopsis", "rank": "genus",
                     "aliases": ["Moth orchid"]},
    "ficus_lyrata": {"id": "ficus_lyrata", "botanical_name": "Ficus lyrata"},
}


@pytest.mark.parametrize(("entered", "expected"), [
    ("Aglaonema Crete Flame", ("aglaonema", "genus")),          # cultivar without quotes
    ("Aglaonema 'Crete Flame'", ("aglaonema", "genus")),
    ("Kolbenfaden", ("aglaonema", "genus")),                    # common name
    ("Echeveria Pulidonis", ("echeveria_pulidonis", "exact")),   # capital letters do not matter
    ("Bogenhanf", ("dracaena_trifasciata", "exact")),
    ("Sansevieria trifasciata 'Laurentii'", ("dracaena_trifasciata", "species")),   # synonym + cultivar
    ("Phalaenopsis hybrid", ("phalaenopsis", "genus")),
    ("x Phalaenopsis", ("phalaenopsis", "genus")),
    ("moth orchid", ("phalaenopsis", "genus")),                 # alias
    ("Bogenhanf Laurentii", ("dracaena_trifasciata", "species")),   # common name + cultivar
    ("Ficus lyrata", ("ficus_lyrata", "exact")),
    ("Ficus lyrata 'Bambino'", ("ficus_lyrata", "species")),
    ("Ficus elastica", (None, "none")),                        # one species never stands in for another
    ("Ficus", (None, "none")),
    ("Echeveria elegans", (None, "none")),
    ("Monstera deliciosa", (None, "none")),
    ("", (None, "none")),
])
def test_match_entry(entered, expected):
    assert names.match_entry(KB, entered) == expected


def test_longest_name_wins():
    kb = {**KB, "phalaenopsis_amabilis": {"id": "phalaenopsis_amabilis", "botanical_name": "Phalaenopsis amabilis"}}
    assert names.match_entry(kb, "Phalaenopsis amabilis 'Alba'") == ("phalaenopsis_amabilis", "species")
    assert names.match_entry(kb, "Phalaenopsis hybrid") == ("phalaenopsis", "genus")


def test_manual_entry_wins():
    assert names.match_entry(KB, "Ficus elastica", "ficus_lyrata") == ("ficus_lyrata", "manual")
    assert names.match_entry(KB, "Ficus elastica", "gone") == (None, "none")


def test_clean_keeps_the_name_as_entered():
    assert names.clean("  Aglaonema   \u2018Crete Flame\u2019 ") == "Aglaonema 'Crete Flame'"
    assert names.name_key("Aglaonema 'Crete Flame'") == names.name_key("aglaonema crete flame")


def test_bundled_care_guide_names():
    """The German name of the genus is no name of one Echeveria species."""
    from pathlib import Path

    from tests._pure import knowledge

    kb = knowledge.load_species_files([Path(names.__file__).parent / "knowledge"])
    assert names.match_entry(kb, "Echeverie") == (None, "none")
    assert names.match_entry(kb, "Pulidonis-Echeverie") == ("echeveria_pulidonis", "exact")
    assert names.match_entry(kb, "Echeveria pulidonis") == ("echeveria_pulidonis", "exact")
    assert names.match_entry(kb, "Bogenhanf") == ("dracaena_trifasciata", "exact")
