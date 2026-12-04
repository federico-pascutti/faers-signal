"""Tests de la tabla 2x2 — tipo 3: VALIDACIÓN DE ENTRADA."""

import pytest

from faers_signal.table import InvalidTableError, Table2x2


def test_tabla_valida_se_construye():
    t = Table2x2(10, 20, 30, 40)
    assert t.n == 100
    assert t.expected_a == pytest.approx(30 * 40 / 100)


@pytest.mark.parametrize("cell", ["a", "b", "c", "d"])
def test_rechaza_conteos_negativos(cell):
    counts = dict(a=10, b=20, c=30, d=40)
    counts[cell] = -1
    with pytest.raises(InvalidTableError, match=f"celda {cell} es negativa"):
        Table2x2(**counts)


def test_rechaza_b_cero():
    with pytest.raises(InvalidTableError, match="celda b es 0.*división por cero"):
        Table2x2(10, 0, 30, 40)


def test_rechaza_c_cero():
    with pytest.raises(InvalidTableError, match="celda c es 0.*división por cero"):
        Table2x2(10, 20, 0, 40)


def test_rechaza_d_cero():
    with pytest.raises(InvalidTableError, match="celda d es 0"):
        Table2x2(10, 20, 30, 0)


def test_rechaza_a_mayor_que_a_mas_b():
    # Desde los marginales de la API: 50 reportes con droga+evento pero
    # solo 40 reportes con la droga es imposible.
    with pytest.raises(InvalidTableError, match=r"a \(50\) es mayor que a\+b \(40\)"):
        Table2x2.from_marginals(a=50, n_drug=40, n_event=100, n_total=10_000)


def test_rechaza_a_mayor_que_a_mas_c():
    with pytest.raises(InvalidTableError, match=r"a \(50\) es mayor que a\+c \(30\)"):
        Table2x2.from_marginals(a=50, n_drug=100, n_event=30, n_total=10_000)


def test_rechaza_marginales_que_superan_n():
    with pytest.raises(InvalidTableError, match="superan el total N"):
        Table2x2.from_marginals(a=1, n_drug=60, n_event=60, n_total=100)


def test_rechaza_no_enteros():
    with pytest.raises(InvalidTableError, match="entero"):
        Table2x2(1.5, 20, 30, 40)
    with pytest.raises(InvalidTableError, match="entero"):
        Table2x2(True, 20, 30, 40)


def test_from_marginals_reconstruye_celdas():
    t = Table2x2.from_marginals(a=10, n_drug=30, n_event=40, n_total=100)
    assert (t.a, t.b, t.c, t.d) == (10, 20, 30, 40)


def test_swap_rows():
    assert Table2x2(1, 2, 3, 4).swap_rows() == Table2x2(3, 4, 1, 2)
