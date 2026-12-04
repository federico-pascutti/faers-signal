"""Las fixtures de openFDA en disco son coherentes y alcanzan para los tests."""

import json

from conftest import FIXTURES

from faers_signal.groups import DRUG_GROUPS, resolve_drugs
from faers_signal.openfda import drug_query


def test_resolve_drugs():
    assert resolve_drugs("NSAIDs") == DRUG_GROUPS["nsaids"]
    assert resolve_drugs("ibuprofen, naproxen") == ["ibuprofen", "naproxen"]
    assert resolve_drugs("infliximab") == ["infliximab"]


def test_todas_las_fixtures_tienen_metadatos():
    files = list(FIXTURES.glob("*.json"))
    assert files, "No hay fixtures: correr `pytest --refresh-fixtures`"
    for f in files:
        rec = json.loads(f.read_text(encoding="utf-8"))
        assert {"params", "retrieved_utc", "total"} <= rec.keys(), f.name
        # conteos agregados guardan `results`; desgloses de rol, `breakdown`
        assert ("results" in rec) != ("breakdown" in rec), f.name


def test_tabla_desde_fixtures_es_consistente(openfda_client):
    t = openfda_client.table(DRUG_GROUPS["nsaids"], "melaena")
    assert t.a > 0 and t.b > 0 and t.c > 0 and t.d > 0
    # N es el total de reportes de la base
    assert t.n == openfda_client.total(None)
    assert t.a + t.b == openfda_client.total(drug_query(DRUG_GROUPS["nsaids"]))


def test_ninguna_fixture_guarda_una_api_key_ni_reportes():
    """Lo versionado son solo conteos: ni la key, ni reportes, ni puntos de control."""
    assert not list(FIXTURES.glob("partial-*")), "punto de control a medio hacer en las fixtures"
    for f in FIXTURES.glob("*.json"):
        text = f.read_text(encoding="utf-8")
        assert "api_key" not in text, f.name
        assert "drugcharacterization\"" not in text, f.name  # un reporte crudo tendría este campo
