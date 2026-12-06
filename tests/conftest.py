"""Configuración común de pytest.

Por defecto los tests corren SIN red, contra las respuestas de openFDA
guardadas en tests/fixtures/openfda/. Para regenerarlas contra la API real:

    pytest --refresh-fixtures
"""

import os
from pathlib import Path

import pytest

from faers_signal.openfda import KEY_ENV, OpenFDAClient

# La key real (si la hay) solo se usa para --refresh-fixtures. Se lee una vez
# acá y se borra del entorno de cada test, para que ningún test la vea.
_REAL_KEY = os.environ.get(KEY_ENV)

FIXTURES = Path(__file__).parent / "fixtures" / "openfda"


def pytest_addoption(parser):
    parser.addoption(
        "--refresh-fixtures",
        action="store_true",
        default=False,
        help="Volver a consultar la API real de openFDA y sobrescribir las fixtures.",
    )


@pytest.fixture(autouse=True)
def _sin_api_key_en_el_entorno(monkeypatch):
    monkeypatch.delenv(KEY_ENV, raising=False)


@pytest.fixture(scope="session")
def openfda_client(request):
    if request.config.getoption("--refresh-fixtures"):
        return OpenFDAClient(FIXTURES, mode="refresh", api_key=_REAL_KEY or "")
    return OpenFDAClient(FIXTURES, mode="offline", api_key="")


# --------------------------------------------------------------------------
# Archivos trimestrales SINTÉTICOS (tests/quarterly_fixtures.py)
# --------------------------------------------------------------------------

@pytest.fixture(scope="session")
def quarterly_dir(tmp_path_factory):
    """Directorio de datos con los cinco zips sintéticos bajados e ingeridos."""
    from quarterly_fixtures import QUARTERS, build_data_dir

    from faers_signal.quarterly.ingest import ingest_quarter
    from faers_signal.quarterly.quarters import Quarter

    data_dir = build_data_dir(tmp_path_factory.mktemp("faers-data"))
    for q in QUARTERS:
        ingest_quarter(data_dir, Quarter.parse(q))
    return data_dir
