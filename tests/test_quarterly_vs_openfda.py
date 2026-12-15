"""Test LENTO y opcional (fuera de CI): el mismo par con ASCII y con openFDA.

    pytest -m slow --run-slow tests/test_quarterly_vs_openfda.py

Baja e ingiere (si faltan) los cuatro trimestres de 2019 en FAERS_DATA_DIR,
unos 250 MB, y hace dos consultas de conteo a openFDA, sin API key.

Par: infliximab + TUBERCULOSIS, ya analizado en este repo, en cualquier rol.
Se compara lo mismo de los dos lados:

- **Droga, por principio activo.**
  - openFDA: `patient.drug.activesubstance.activesubstancename`, el
    principio activo que trae el propio reporte. NO `openfda.generic_name`,
    que solo existe si openFDA pudo armonizar el producto contra el SPL de
    EE. UU. En 2019 eso deja afuera ~47 de los 150 casos de este par (ver
    docs/DECISIONS.md).
  - ASCII: la subcadena INFLIXIMAB en PROD_AI o en DRUGNAME
    (`drug_fields = "both"`).
- **Período: 2019, por la fecha en que la FDA recibió la PRIMERA versión.**
  - openFDA: `receivedate` ("Date that the report was first received by
    FDA", open.fda.gov/fields/drugevent.yaml).
  - ASCII: INIT_FDA_DT (`date_field = "init_fda_dt"`), cargando los
    archivos 2019Q1–2019Q4. En los 150 casos revisados a mano coincidió al
    día con `receivedate` (docs/DECISIONS.md).
  Antes se comparaba la fecha de la versión más reciente (`receiptdate`
  contra FDA_DT). Fallaba porque openFDA tiene la última versión a HOY, y
  33 casos se actualizaron después de 2019 (docs/DECISIONS.md).

Lo que sigue sin ser igual (y la tolerancia tiene que absorber):

- openFDA mira la última versión de cada caso a HOY. Una actualización
  posterior a 2019 puede agregar o quitar la droga o el evento, y una lista
  de eliminados posterior puede sacar el caso. El ASCII de 2019 mira la
  última versión dentro de 2019, con las listas publicadas hasta 2019Q4.

TOLERANCIA: ±15 % relativo, sobre a y sobre a + b. Es una elección de este
proyecto, sin respaldo bibliográfico: busca errores groseros (un join roto,
un rol mal leído, un trimestre perdido), no validar que las dos fuentes
sean equivalentes.
"""

import pytest

from faers_signal.openfda import OpenFDAClient, event_query
from faers_signal.quarterly.download import download_quarters, resolve_data_dir
from faers_signal.quarterly.ingest import ingest_quarters
from faers_signal.quarterly.quarters import quarter_range
from faers_signal.quarterly.study import StudyConfig, compute_counts

REL_TOL = 0.15
PERIOD = "receivedate:[20190101 TO 20191231]"
ACTIVE_SUBSTANCE = 'patient.drug.activesubstance.activesubstancename:"infliximab"'


@pytest.mark.slow
def test_infliximab_tuberculosis_2019_ascii_vs_openfda_por_principio_activo():
    data_dir = resolve_data_dir()
    quarters = quarter_range("2019Q1", "2019Q4")
    download_quarters(data_dir, quarters)
    ingest_quarters(data_dir, quarters)

    ascii_ = compute_counts(data_dir, StudyConfig.from_dict({
        "quarters": ["2019Q1", "2019Q4"], "date_field": "init_fda_dt",
        "period": ["2019-01-01", "2019-12-31"], "dedup_rule": "fda",
        "roles": ["PS", "SS", "C", "I"], "drug_names": ["INFLIXIMAB"], "drug_match": "contains",
        "drug_fields": "both", "event_pts": ["TUBERCULOSIS"],
    }))

    client = OpenFDAClient(data_dir / "openfda-cache", mode="cache", api_key="")
    o_a = client.total(f"{ACTIVE_SUBSTANCE} AND {event_query('TUBERCULOSIS')} AND {PERIOD}")
    o_ab = client.total(f"{ACTIVE_SUBSTANCE} AND {PERIOD}")

    print(f"\nASCII:   a = {ascii_.a}, a+b = {ascii_.a + ascii_.b}, N = {ascii_.counts['N']}")
    print(f"openFDA: a = {o_a}, a+b = {o_ab}")
    assert ascii_.a == pytest.approx(o_a, rel=REL_TOL)
    assert ascii_.a + ascii_.b == pytest.approx(o_ab, rel=REL_TOL)
