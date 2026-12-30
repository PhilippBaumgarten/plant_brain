"""Plant identification: botanical names, species-file matching, online check (no Home Assistant needed)."""
import pytest

from tests._pure import taxonomy as tx


@pytest.mark.parametrize(("text", "canonical", "precision"), [
    ("Barkeria skinneri", "Barkeria skinneri", "species"),
    ("barkeria  SKINNERI", "Barkeria skinneri", "species"),
    ("Barkeria skinneri (Bateman ex Lindl.) Paxton", "Barkeria skinneri", "species"),
    ("Monstera deliciosa ‘Thai Constellation’", "Monstera deliciosa 'Thai Constellation'", "cultivar"),
    ("Monstera deliciosa cv. Thai Constellation", "Monstera deliciosa 'Thai Constellation'", "cultivar"),
    ("Phalaenopsis amabilis subsp. rosenstromii", "Phalaenopsis amabilis subsp. rosenstromii", "infraspecific"),
    ("Phalaenopsis hybrid", "Phalaenopsis hybrid", "hybrid"),
    ("Phalaenopsis 'Golden Peoker'", "Phalaenopsis 'Golden Peoker'", "hybrid"),
    ("x Brassolaeliocattleya 'Hawaiian Wedding'", "× Brassolaeliocattleya 'Hawaiian Wedding'", "hybrid"),
])
def test_parse_valid(text, canonical, precision):
    name = tx.parse(text)
    assert name.canonical == canonical
    assert name.precision == precision


@pytest.mark.parametrize(("text", "reason"), [
    ("Phalaenopsis", "genus_only"),
    ("Ficus sp.", "unspecific"),
    ("Monstera Thai Constellation", "cultivar_quotes"),
    ("Barkeria Skinneri", "cultivar_quotes"),
    ("Monstera deliciosa Thai Constellation", "cultivar_quotes"),
    ("123", "format"),
    ("", "format"),
])
def test_parse_rejects_imprecise_names(text, reason):
    with pytest.raises(tx.InvalidName) as err:
        tx.parse(text)
    assert err.value.reason == reason


KB = {
    "barkeria_skinneri": {"id": "barkeria_skinneri", "botanical_name": "Barkeria skinneri"},
    "dracaena_trifasciata": {"id": "dracaena_trifasciata", "botanical_name": "Dracaena trifasciata",
                             "synonyms": ["Sansevieria trifasciata"]},
    "monstera_deliciosa": {"id": "monstera_deliciosa", "botanical_name": "Monstera deliciosa"},
    "phalaenopsis": {"id": "phalaenopsis", "botanical_name": "Phalaenopsis", "rank": "genus"},
    "ficus_lyrata": {"id": "ficus_lyrata", "botanical_name": "Ficus lyrata"},
}


def test_match_exact_synonym_cultivar_genus_override():
    assert tx.match_species(KB, tx.parse("Barkeria skinneri")) == ("barkeria_skinneri", "exact")
    assert tx.match_species(KB, tx.parse("Sansevieria trifasciata 'Laurentii'")) == ("dracaena_trifasciata", "species")
    assert tx.match_species(KB, tx.parse("Monstera deliciosa 'Thai Constellation'")) == ("monstera_deliciosa", "species")
    assert tx.match_species(KB, tx.parse("Phalaenopsis hybrid")) == ("phalaenopsis", "genus")
    assert tx.match_species(KB, tx.parse("Barkeria lindleyana")) == (None, "none")
    # accepted name from the online check is tried after the entered name
    assert tx.match_species(KB, tx.parse("Ficus pandurata"), accepted="Ficus lyrata") == ("ficus_lyrata", "exact")
    assert tx.match_species(KB, tx.parse("Barkeria lindleyana"), override="ficus_lyrata") == ("ficus_lyrata", "manual")


def test_genus_level_only_from_genus_files():
    kb = {"ficus_lyrata": KB["ficus_lyrata"]}
    assert tx.match_species(kb, tx.parse("Ficus elastica")) == (None, "none")


def _resp(match_type, canonical, rank="SPECIES", status="ACCEPTED", accepted=None, family="Orchidaceae"):
    out = {"usage": {"key": "123", "canonicalName": canonical, "rank": rank, "status": status},
           "classification": [{"name": family, "rank": "FAMILY"}],
           "diagnostics": {"matchType": match_type}}
    if accepted:
        out["acceptedUsage"] = {"key": "456", "canonicalName": accepted, "rank": rank}
        out["synonym"] = True
    return out


def test_gbif_interpretation():
    name = tx.parse("Barkeria skinneri")
    assert tx.interpret_gbif(_resp("EXACT", "Barkeria skinneri"), name).status == "accepted"
    assert tx.interpret_gbif(_resp("EXACT", "Barkeria skinneri"), name).family == "Orchidaceae"
    syn = tx.interpret_gbif(_resp("EXACT", "Sansevieria trifasciata", status="SYNONYM",
                                  accepted="Dracaena trifasciata", family="Asparagaceae"),
                            tx.parse("Sansevieria trifasciata 'Laurentii'"))
    assert (syn.status, syn.suggestion, syn.key) == ("synonym", "Dracaena trifasciata 'Laurentii'", "456")
    typo = tx.interpret_gbif(_resp("VARIANT", "Barkeria skinneri"), tx.parse("Barkeria skineri"))
    assert (typo.status, typo.suggestion) == ("corrected", "Barkeria skinneri")
    assert tx.interpret_gbif(_resp("HIGHERRANK", "Barkeria", rank="GENUS"), tx.parse("Barkeria foo")).status == "higher_rank"
    hybrid = tx.interpret_gbif(_resp("HIGHERRANK", "Phalaenopsis", rank="GENUS"), tx.parse("Phalaenopsis hybrid"))
    assert hybrid.status == "accepted"
    assert tx.interpret_gbif({"diagnostics": {"matchType": "NONE"}}, name).status == "not_found"
    assert tx.interpret_gbif({"diagnostics": {"matchType": "AMBIGUOUS"}, "usage": {"key": 1}}, name).status == "ambiguous"
    assert tx.interpret_gbif(None, name).status == "offline"


def test_taxon_dict_keeps_accepted_name_for_synonyms():
    check = tx.NameCheck("synonym", "Dracaena trifasciata", "456", "Asparagaceae", "SPECIES")
    assert check.as_dict("2026-12-28")["accepted_name"] == "Dracaena trifasciata"
    assert tx.NameCheck("accepted").as_dict("2026-12-28")["accepted_name"] is None
