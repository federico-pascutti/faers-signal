"""Criterios de señal: cada uno se reporta por separado."""

from faers_signal.signals import analyze
from faers_signal.table import Table2x2


def test_senal_fuerte_cumple_los_tres_criterios():
    r = analyze(Table2x2(200, 800, 4_800, 94_200))  # O/E = 4, 200 reportes
    assert r.evans and r.ror_signal and r.ic_signal


def test_a_menor_que_3_no_es_senal_evans_ni_ror():
    # PRR altísimo pero con 2 reportes
    r = analyze(Table2x2(2, 10, 5, 1_000_000))
    assert r.prr.value > 2 and r.chi2.value > 4
    assert not r.evans
    assert not r.ror_signal


def test_criterios_pueden_discrepar():
    # 2 reportes con E = 0,5: Evans/ROR fallan por a < 3, e IC025 < 0.
    r = analyze(Table2x2(2, 98, 498, 99_402))
    assert (r.evans, r.ror_signal, r.ic_signal) == (False, False, False)
    # 3 reportes con E = 0,5 (O/E = 6): Evans y ROR la marcan, pero el IC025
    # del BCPNN, más conservador con conteos chicos, todavía no.
    r = analyze(Table2x2(3, 97, 497, 99_403))
    assert (r.evans, r.ror_signal, r.ic_signal) == (True, True, False)
    # 3 reportes con E = 0,8: el IC95 del ROR excluye 1 pero chi2 < 4,
    # así que ROR sí y Evans no.
    r = analyze(Table2x2(3, 97, 797, 99_103))
    assert (r.evans, r.ror_signal, r.ic_signal) == (False, True, False)


def test_sin_desproporcion_no_hay_senal():
    r = analyze(Table2x2(100, 900, 9_900, 89_100))  # O/E = 1
    assert not (r.evans or r.ror_signal or r.ic_signal)


def test_as_row_tiene_todas_las_columnas():
    row = analyze(Table2x2(10, 20, 30, 40), "X", "Y").as_row()
    for col in ("a", "b", "c", "d", "PRR", "ROR", "chi2_yates", "IC", "IC025",
                "signal_evans", "signal_ror", "signal_ic"):
        assert col in row
