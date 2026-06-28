"""Unit tests for `pipeline.extract.decp`."""

from __future__ import annotations

from datetime import date

from pipeline.extract.decp import parse_decp_record


class TestParseFullRecord:
    def test_typical_record(self) -> None:
        raw = {
            "id": "202343L03",
            "objet": "Collecte et evacuation des dechets dangereux",
            "montant": 234_024.21,
            "dateNotification": "2023-03-01",
            "datePublicationDonnees": "2026-06-16",
            "acheteur": {"id": "25430075900027"},
            "titulaires": [{"titulaire": {"typeIdentifiant": "SIRET", "id": "48523483500018"}}],
            "codeCPV": "90500000-2",
            "procedure": "Appel d'offres ouvert",
            "formePrix": "Unitaire",
            "lieuExecution": {"code": "43190", "typeCode": "Code postal"},
            "dureeMois": 36,
            "nature": "Marché",
            "source": "megalis",
            "idAccordCadre": None,
        }
        result = parse_decp_record(raw)
        assert result.contract_id == "202343L03"
        assert result.objet == "Collecte et evacuation des dechets dangereux"
        assert result.montant == 234_024.21
        assert result.date_notification == date(2023, 3, 1)
        assert result.date_publication == date(2026, 6, 16)
        assert result.acheteur_id == "25430075900027"
        assert result.titulaires == ["48523483500018"]
        assert result.code_cpv == "90500000-2"
        assert result.procedure_raw == "Appel d'offres ouvert"
        assert result.forme_prix == "Unitaire"
        assert result.lieu_code == "43190"
        assert result.lieu_type_code == "Code postal"
        assert result.duree_mois == 36
        assert result.nature == "Marché"
        assert result.source == "megalis"
        assert result.id_accord_cadre is None
        assert result.primary_supplier_id() == "48523483500018"

    def test_2026_record(self) -> None:
        raw = {
            "id": "2026F00018",
            "objet": "fourniture de vaccins",
            "montant": 200_000.0,
            "dateNotification": "2026-02-09",
            "datePublicationDonnees": "2026-03-15",
            "acheteur": {"id": "22130001500247"},
            "titulaires": [{"titulaire": {"id": "43362355000020"}}],
            "codeCPV": "33651600",
            "procedure": "Appel d'offres ouvert",
            "formePrix": "Unitaire",
            "lieuExecution": {"code": "13", "typeCode": "Code département"},
            "dureeMois": 48,
        }
        result = parse_decp_record(raw)
        assert result.date_notification == date(2026, 2, 9)
        assert result.code_cpv == "33651600"
        assert result.lieu_type_code == "Code département"


class TestMissingFields:
    def test_minimal_record(self) -> None:
        raw = {"id": "MIN-001"}
        result = parse_decp_record(raw)
        assert result.contract_id == "MIN-001"
        assert result.objet is None
        assert result.montant is None
        assert result.date_notification is None
        assert result.acheteur_id is None
        assert result.titulaires == []
        assert result.code_cpv is None
        assert result.primary_supplier_id() is None

    def test_no_id_defaults_to_empty_string(self) -> None:
        raw = {"objet": "test"}
        result = parse_decp_record(raw)
        assert result.contract_id == ""

    def test_empty_dict(self) -> None:
        result = parse_decp_record({})
        assert result.contract_id == ""
        assert result.titulaires == []


class TestTitulairesVariations:
    def test_nested_shape(self) -> None:
        raw = {"titulaires": [{"titulaire": {"id": "111", "typeIdentifiant": "SIRET"}}]}
        result = parse_decp_record(raw)
        assert result.titulaires == ["111"]

    def test_multiple_titulaires(self) -> None:
        raw = {
            "titulaires": [
                {"titulaire": {"id": "111"}},
                {"titulaire": {"id": "222"}},
                {"titulaire": {"id": "333"}},
            ]
        }
        result = parse_decp_record(raw)
        assert result.titulaires == ["111", "222", "333"]
        assert result.primary_supplier_id() == "111"

    def test_flat_shape_compatibility(self) -> None:
        raw = {"titulaires": [{"id": "111", "denominationSociale": "ACME"}]}
        result = parse_decp_record(raw)
        assert result.titulaires == ["111"]

    def test_non_dict_titulaire_entries_ignored(self) -> None:
        raw = {"titulaires": [None, "string", 42, {"titulaire": {"id": "111"}}]}
        result = parse_decp_record(raw)
        assert result.titulaires == ["111"]

    def test_titulaires_with_blank_id_skipped(self) -> None:
        raw = {"titulaires": [{"titulaire": {"id": ""}}, {"titulaire": {"id": "111"}}]}
        result = parse_decp_record(raw)
        assert result.titulaires == ["111"]

    def test_non_numeric_siret_captured_as_is(self) -> None:
        # The validator flags these as invalid; the parser just captures them.
        raw = {"titulaires": [{"titulaire": {"id": "FR079"}}]}
        result = parse_decp_record(raw)
        assert result.titulaires == ["FR079"]

    def test_whitespace_stripped(self) -> None:
        raw = {"titulaires": [{"titulaire": {"id": "  25430075900027  "}}]}
        result = parse_decp_record(raw)
        assert result.titulaires == ["25430075900027"]


class TestConcessionRecord:
    """Concession contracts use a different schema; the parser must not crash."""

    def test_concession_partial(self) -> None:
        raw = {
            "id": "CONC-001",
            "autoriteConcedante": {"id": "111"},
            "concessionnaires": [{"concessionnaire": {"id": "222"}}],
            "valeurGlobale": 1_000_000.0,
            "dateNotification": "2024-01-01",
        }
        result = parse_decp_record(raw)
        assert result.contract_id == "CONC-001"
        assert result.acheteur_id is None
        assert result.titulaires == []
        assert result.montant is None


class TestTypeCoercion:
    def test_montant_string_to_float(self) -> None:
        raw = {"id": "X", "montant": "12345.67"}
        result = parse_decp_record(raw)
        assert result.montant == 12_345.67

    def test_montant_unparseable_to_none(self) -> None:
        raw = {"id": "X", "montant": "not-a-number"}
        result = parse_decp_record(raw)
        assert result.montant is None

    def test_duree_mois_string_to_int(self) -> None:
        raw = {"id": "X", "dureeMois": "36"}
        result = parse_decp_record(raw)
        assert result.duree_mois == 36

    def test_invalid_date_to_none(self) -> None:
        raw = {"id": "X", "dateNotification": "not-a-date"}
        result = parse_decp_record(raw)
        assert result.date_notification is None

    def test_future_date_parsed(self) -> None:
        # Parser does not validate; that's the validator's job.
        raw = {"id": "X", "dateNotification": "2099-12-31"}
        result = parse_decp_record(raw)
        assert result.date_notification == date(2099, 12, 31)

    def test_garbage_date_parsed(self) -> None:
        # Parser should not crash on obviously-bad dates.
        raw = {"id": "X", "dateNotification": "0204-02-29"}
        result = parse_decp_record(raw)
        # The date format itself is valid (Python accepts year 0204), so it parses.
        assert result.date_notification == date(204, 2, 29)


class TestRealFixture:
    """End-to-end smoke test against the bundled fixture."""

    def test_fixture_parses_without_error(self, sample_decp_data: dict) -> None:
        marches = sample_decp_data["marches"]["marche"]
        assert len(marches) > 0
        for raw in marches:
            result = parse_decp_record(raw)
            assert isinstance(result.contract_id, str)
            assert isinstance(result.titulaires, list)

    def test_fixture_handles_varied_sources(self, sample_decp_data: dict) -> None:
        marches = sample_decp_data["marches"]["marche"]
        sources = {m.get("source") for m in marches}
        assert len(sources) >= 2, "Fixture should include multiple publishers"
        for raw in marches:
            parse_decp_record(raw)  # must not raise
