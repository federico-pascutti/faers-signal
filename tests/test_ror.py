"""ROR — tipos 2 (simetría recíproca) y 4 (especificidad)."""

import math
from fractions import Fraction

import pytest

from faers_signal.stats import prr, ror, ror_exact
from faers_signal.table import Table2x2

TABLAS = [
    Table2x2(10, 20, 30, 40),
    Table2x2(3, 997, 500, 9_000_000),
    Table2x2(1_234, 56_789, 98_765, 17_000_000),
]


def test_ror_valor_a_mano():
    # (10*40)/(20*30) = 400/600 = 2/3
    assert ror(Table2x2(10, 20, 30, 40)).value == pytest.approx(2 / 3, rel=1e-12)
    assert ror_exact(Table2x2(10, 20, 30, 40)) == Fraction(2, 3)


def test_ror_intervalo_a_mano():
    se = math.sqrt(1 / 10 + 1 / 20 + 1 / 30 + 1 / 40)
    est = ror(Table2x2(10, 20, 30, 40))
    assert est.lower == pytest.approx(2 / 3 * math.exp(-1.959963984540054 * se), rel=1e-12)
    assert est.upper == pytest.approx(2 / 3 * math.exp(+1.959963984540054 * se), rel=1e-12)


@pytest.mark.parametrize("t", TABLAS)
def test_simetria_reciproca_ror_exacta(t):
    """Tipo 2: al intercambiar filas el ROR es el inverso; el producto es 1
    exactamente en aritmética racional."""
    assert ror_exact(t) * ror_exact(t.swap_rows()) == 1


@pytest.mark.parametrize("t", TABLAS)
def test_simetria_reciproca_ror_float(t):
    directo, invertido = ror(t), ror(t.swap_rows())
    assert directo.value * invertido.value == pytest.approx(1, rel=1e-12)
    # El intervalo también se invierte: [L, U] -> [1/U, 1/L].
    assert invertido.lower == pytest.approx(1 / directo.upper, rel=1e-12)
    assert invertido.upper == pytest.approx(1 / directo.lower, rel=1e-12)


def test_especificidad_aumentar_a_sube_ror():
    base = Table2x2(10, 200, 300, 100_000)
    assert ror(Table2x2(11, 200, 300, 100_000)).value > ror(base).value


def test_especificidad_aumentar_d_cambia_ror():
    """Tipo 4: aumentar d (reportes sin droga ni evento) cambia el ROR.

    NOTA: consideré afirmar también que aumentar d NO cambia el PRR, y lo
    descarté porque es algebraicamente falso: d aparece en el denominador
    c/(c+d) del PRR. Ver docs/DECISIONS.md. Lo que sí vale, y testeamos, es que:
      - el ROR cambia en proporción exacta a d (ROR = a*d/(b*c) es lineal en d);
      - el PRR cambia mucho menos que el ROR cuando d >> c, porque c/(c+d)
        apenas se mueve.
    """
    base = Table2x2(10, 200, 300, 100_000)
    mas_d = Table2x2(10, 200, 300, 110_000)  # d +10 %

    assert ror_exact(mas_d) / ror_exact(base) == Fraction(110_000, 100_000)

    cambio_ror = ror(mas_d).value / ror(base).value - 1
    cambio_prr = prr(mas_d).value / prr(base).value - 1
    assert cambio_ror == pytest.approx(0.10, rel=1e-12)
    assert 0 < cambio_prr < cambio_ror
