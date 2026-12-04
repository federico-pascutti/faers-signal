"""Information Component — tipo 5 (COMPARATIVO: shrinkage) y referencia."""

import math

import pytest

from faers_signal.stats import information_component, information_component_raw
from faers_signal.table import Table2x2


def test_ic_valor_a_mano():
    # a=10, b=20, c=30, d=40: E = 30*40/100 = 12
    # IC = log2((10 + 0.5)/(12 + 0.5)) = log2(10.5/12.5) = log2(0.84)
    assert information_component(Table2x2(10, 20, 30, 40)).value == pytest.approx(
        math.log2(0.84), rel=1e-12
    )


def test_ic_intervalo_contiene_al_valor():
    est = information_component(Table2x2(20, 80, 30, 870))
    assert est.lower < est.value < est.upper


@pytest.mark.parametrize("a", [5, 20, 100, 1000])
def test_ic025_coincide_con_aproximacion_analitica(a):
    """Norén et al. 2013 dan una aproximación cerrada para el límite inferior:
        IC025 ≈ IC - 3.3 (O+1/2)^(-1/2) - 2 (O+1/2)^(-3/2)
    Debe coincidir con el cuantil exacto de la Gamma dentro de ~0,15 log2."""
    t = Table2x2(a, 10 * a, 5 * a, 10_000 * a)
    est = information_component(t)
    o = a + 0.5
    aprox = est.value - 3.3 * o**-0.5 - 2 * o**-1.5
    assert est.lower == pytest.approx(aprox, abs=0.15)


def test_ic_con_a_cero_esta_definido():
    est = information_component(Table2x2(0, 50, 50, 10_000))
    assert est.value < 0
    assert math.isfinite(est.lower) and est.lower < est.value


# Dos tablas con la MISMA razón cruda O/E = 4 y N = 100 000:
#   pocos reportes:  a=2,   a+b=100,  a+c=500   -> E = 100*500/1e5   = 0,5
#   muchos reportes: a=200, a+b=1000, a+c=5000  -> E = 1000*5000/1e5 = 50
POCOS = Table2x2(2, 98, 498, 99_402)
MUCHOS = Table2x2(200, 800, 4_800, 94_200)


def test_las_dos_tablas_tienen_la_misma_razon_cruda():
    assert POCOS.n == MUCHOS.n == 100_000
    assert POCOS.a / POCOS.expected_a == pytest.approx(4)
    assert MUCHOS.a / MUCHOS.expected_a == pytest.approx(4)
    assert information_component_raw(POCOS) == pytest.approx(2)
    assert information_component_raw(MUCHOS) == pytest.approx(2)


def test_shrinkage_pocos_reportes_queda_mas_cerca_de_cero():
    """Tipo 5: misma O/E cruda, distinto volumen -> IC distintos, y el de
    pocos reportes encogido hacia 0.

    pocos:  log2(2.5/1)    = 1,32
    muchos: log2(200.5/50.5) = 1,99   (casi el crudo, 2)
    """
    ic_pocos = information_component(POCOS)
    ic_muchos = information_component(MUCHOS)

    assert ic_pocos.value == pytest.approx(math.log2(2.5 / 1.0), rel=1e-12)
    assert ic_muchos.value == pytest.approx(math.log2(200.5 / 50.5), rel=1e-12)

    assert ic_pocos.value != pytest.approx(ic_muchos.value, abs=0.1)
    assert abs(ic_pocos.value) < abs(ic_muchos.value)
    # y el de muchos reportes queda casi en el valor crudo
    assert ic_muchos.value == pytest.approx(2, abs=0.02)


def test_shrinkage_pocos_reportes_tiene_intervalo_mas_ancho():
    ic_pocos = information_component(POCOS)
    ic_muchos = information_component(MUCHOS)
    assert (ic_pocos.upper - ic_pocos.lower) > (ic_muchos.upper - ic_muchos.lower)
    # Con 2 reportes la señal no es "creíble"; con 200 sí.
    assert ic_pocos.lower < 0 < ic_muchos.lower
