"""Test LENTO y opcional (fuera de CI): el mismo par con ASCII y con openFDA.

    pytest -m slow --run-slow tests/test_quarterly_vs_openfda.py

Baja e ingiere (si faltan) los cuatro trimestres de 2019 en FAERS_DATA_DIR,
unos 250 MB, y hace cuatro consultas de conteo a openFDA, sin API key.

Par: infliximab + TUBERCULOSIS, ya analizado en este repo, en cualquier rol.
Período: 2019, según la fecha de la versión más reciente de cada caso:
  - ASCII: archivos 2019Q1-2019Q4, regla FDA, FDA_DT en 2019;
  - openFDA: `receiptdate` en 2019 ("Date that the most recent information
    in the report was received by FDA", open.fda.gov/fields/drugevent.yaml).

Las dos cifras NO tienen por qué coincidir:
  - openFDA trae la última versión de cada caso a HOY; un caso de 2019
    actualizado en 2021 tiene receiptdate 2021 y no entra en su conteo.
    El ASCII de 2019 sí trae su versión de 2019.
  - Nombre: openFDA busca la frase "infliximab" en el generic_name que ella
    misma armonizó; aquí se busca la subcadena INFLIXIMAB en PROD_AI.
  - La deduplicación y las listas de eliminados no son las mismas.

TOLERANCIA: ±15 % relativo, sobre a y sobre a + b. Es una elección de este
proyecto, sin respaldo bibliográfico: solo pretende detectar errores
groseros (un join roto, un rol mal leído, un trimestre perdido), no validar
que las dos fuentes sean equivalentes.
"""

import pytest

from faers_signal.openfda import OpenFDAClient, drug_query, event_query
from faers_signal.quarterly.download import download_quarters, resolve_data_dir
from faers_signal.quarterly.ingest import ingest_quarters
from faers_signal.quarterly.quarters import quarter_range
from faers_signal.quarterly.study import StudyConfig, compute_counts

REL_TOL = 0.15
PERIOD = "receiptdate:[20190101 TO 20191231]"


@pytest.mark.slow
def test_infliximab_tuberculosis_2019_ascii_vs_openfda():
    data_dir = resolve_data_dir()
    quarters = quarter_range("2019Q1", "2019Q4")
    download_quarters(data_dir, quarters)
    ingest_quarters(data_dir, quarters)

    ascii_ = compute_counts(data_dir, StudyConfig.from_dict({
        "quarters": ["2019Q1", "2019Q4"], "date_field": "fda_dt",
        "period": ["2019-01-01", "2019-12-31"], "dedup_rule": "fda",
        "roles": ["PS", "SS", "C", "I"], "drug_names": ["INFLIXIMAB"], "drug_match": "contains",
        "event_pts": ["TUBERCULOSIS"],
    }))

    client = OpenFDAClient(data_dir / "openfda-cache", mode="cache", api_key="")
    drug, event = drug_query("infliximab"), event_query("TUBERCULOSIS")
    o_a = client.total(f"{drug} AND {event} AND {PERIOD}")
    o_ab = client.total(f"{drug} AND {PERIOD}")

    print(f"\nASCII:   a = {ascii_.a}, a+b = {ascii_.a + ascii_.b}, N = {ascii_.counts['N']}")
    print(f"openFDA: a = {o_a}, a+b = {o_ab}")
    assert ascii_.a == pytest.approx(o_a, rel=REL_TOL)
    assert ascii_.a + ascii_.b == pytest.approx(o_ab, rel=REL_TOL)
