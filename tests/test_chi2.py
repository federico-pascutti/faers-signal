"""Chi-cuadrado — tipo 6: VALORES DE REFERENCIA calculados a mano."""

from fractions import Fraction

import pytest
from scipy.stats import chi2_contingency

from faers_signal.stats import chi_square
from faers_signal.table import Table2x2


def test_chi2_sin_correccion_calculado_a_mano():
    """Tabla a=10, b=20, c=30, d=40; N = 100.

    ad - bc = 400 - 600 = -200
    marginales: a+b = 30, c+d = 70, a+c = 40, b+d = 60
    chi2 = 100 * 200^2 / (30 * 70 * 40 * 60)
         = 4 000 000 / 5 040 000
         = 50/63 = 0,793650...
    """
    esperado = Fraction(50, 63)
    assert chi_square(Table2x2(10, 20, 30, 40), yates=False).value == pytest.approx(
        float(esperado), rel=1e-12
    )


def test_chi2_yates_calculado_a_mano():
    """Misma tabla, con Yates: |ad - bc| - N/2 = 200 - 50 = 150

    chi2 = 100 * 150^2 / 5 040 000 = 2 250 000 / 5 040 000 = 25/56 = 0,446428...
    """
    esperado = Fraction(25, 56)
    assert chi_square(Table2x2(10, 20, 30, 40)).value == pytest.approx(
        float(esperado), rel=1e-12
    )


def test_chi2_por_frecuencias_esperadas_a_mano():
    """Segunda vía, sin la fórmula abreviada: sum (O - E)^2 / E.

    Tabla a=20, b=80, c=30, d=870; N = 1000.
    Esperados: E_a = 100*50/1000 = 5     E_b = 100*950/1000 = 95
               E_c = 900*50/1000 = 45    E_d = 900*950/1000 = 855
    (O - E) = ±15 en las cuatro celdas, así que
    chi2 = 225 * (1/5 + 1/95 + 1/45 + 1/855) = 225 * 0,23392... = 52,6315...
    En fracciones: 225 * (171 + 9 + 19 + 1)/855 = 225 * 200/855 = 1000/19.
    """
    esperado = Fraction(1000, 19)
    assert chi_square(Table2x2(20, 80, 30, 870), yates=False).value == pytest.approx(
        float(esperado), rel=1e-12
    )


@pytest.mark.parametrize(
    "t",
    [Table2x2(10, 20, 30, 40), Table2x2(20, 80, 30, 870), Table2x2(3, 997, 500, 900_000)],
)
@pytest.mark.parametrize("yates", [True, False])
def test_chi2_coincide_con_scipy(t, yates):
    ref, p, _, _ = chi2_contingency([[t.a, t.b], [t.c, t.d]], correction=yates)
    res = chi_square(t, yates=yates)
    assert res.value == pytest.approx(ref, rel=1e-10)
    assert res.p_value == pytest.approx(p, rel=1e-8)


def test_chi2_yates_es_menor_que_sin_correccion():
    t = Table2x2(20, 80, 30, 870)
    assert chi_square(t, yates=True).value < chi_square(t, yates=False).value
