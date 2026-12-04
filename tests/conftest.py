"""Configuración común de pytest.

Por defecto los tests corren SIN red, contra las respuestas de openFDA
guardadas en tests/fixtures/openfda/. Para regenerarlas contra la API real:

    pytest --refresh-fixtures
"""

from pathlib import Path

import pytest

from faers_signal.openfda import OpenFDAClient

FIXTURES = Path(__file__).parent / "fixtures" / "openfda"


def pytest_addoption(parser):
    parser.addoption(
        "--refresh-fixtures",
        action="store_true",
        default=False,
        help="Volver a consultar la API real de openFDA y sobrescribir las fixtures.",
    )


@pytest.fixture(scope="session")
def openfda_client(request):
    mode = "refresh" if request.config.getoption("--refresh-fixtures") else "offline"
    return OpenFDAClient(FIXTURES, mode=mode)
