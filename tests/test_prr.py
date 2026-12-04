"""PRR — tipos 2 (verificación cruzada), 4 (especificidad) y referencia."""

import math
from fractions import Fraction

import pytest

from faers_signal.stats import prr, prr_exact
from faers_signal.table import Table2x2

TABLAS = [
    Table2x2(10, 20, 30, 40),
    Table2x2(3, 997, 500, 9_000_000),
    Table2x2(1_234, 56_789, 98_765, 17_000_000),
    Table2x2(0, 50, 50, 1000),
]


def test_prr_valor_a_mano():
    # (10/30) / (30/70) = 70/90 = 7/9
    assert prr(Table2x2(10, 20, 30, 40)).value == pytest.approx(7 / 9, rel=1e-12)


def test_prr_intervalo_a_mano():
    # SE = sqrt(1/10 - 1/30 + 1/30 - 1/70) = sqrt(1/10 - 1/70) = sqrt(6/70)
    se = math.sqrt(6 / 70)
    est = prr(Table2x2(10, 20, 30, 40))
    assert est.lower == pytest.approx(7 / 9 * math.exp(-1.959963984540054 * se), rel=1e-12)
    assert est.upper == pytest.approx(7 / 9 * math.exp(+1.959963984540054 * se), rel=1e-12)
    assert est.lower < est.value < est.upper


@pytest.mark.parametrize("t", TABLAS)
def test_verificacion_cruzada_prr_con_fractions(t):
    """Tipo 2: el PRR en float coincide con el PRR racional exacto."""
    exact = prr_exact(t)
    assert isinstance(exact, Fraction)
    assert prr(t).value == pytest.approx(float(exact), rel=1e-12, abs=0)


def test_prr_exacto_es_exacto():
    assert prr_exact(Table2x2(10, 20, 30, 40)) == Fraction(7, 9)


def test_prr_con_a_cero_vale_cero_sin_intervalo():
    est = prr(Table2x2(0, 50, 50, 1000))
    assert est.value == 0
    assert math.isnan(est.lower) and math.isnan(est.upper)


def test_especificidad_aumentar_a_sube_prr():
    """Tipo 4: más reportes droga+evento, a igualdad del resto, sube el PRR."""
    base = Table2x2(10, 200, 300, 100_000)
    mas_a = Table2x2(11, 200, 300, 100_000)
    assert prr(mas_a).value > prr(base).value


def test_especificidad_reescalar_fila_comparadora_no_cambia_prr():
    """Tipo 4: el PRR solo depende de la PROPORCIÓN c/(c+d) de la fila
    comparadora; multiplicar c y d por el mismo factor no lo cambia."""
    base = Table2x2(10, 200, 300, 100_000)
    x3 = Table2x2(10, 200, 900, 300_000)
    assert prr_exact(x3) == prr_exact(base)
