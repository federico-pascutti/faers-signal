"""Reglas de deduplicación, sobre tablas DEMO mínimas armadas a mano."""

import duckdb
import pytest

from faers_signal.quarterly.dedup import deduplicate, remove_deleted

COLS = "quarter, qidx, source, primaryid, caseid, caseversion, fda_dt"


def _con(rows):
    con = duckdb.connect()
    con.execute(f"CREATE TEMP TABLE demo ({', '.join(c + (' INTEGER' if c == 'qidx' else ' VARCHAR') for c in COLS.split(', '))})")
    if rows:
        con.executemany(f"INSERT INTO demo VALUES ({', '.join('?' * 7)})", rows)
    return con


def _q(quarter):
    y, q = quarter.split("Q")
    return int(y) * 4 + int(q) - 1


def R(quarter, pid, cid, ver, fda):
    source = "laers" if quarter <= "2012Q3" else "faers"
    return (quarter, _q(quarter), source, pid, cid, ver, fda)


def _kept(con):
    return sorted(con.execute("SELECT case_key, quarter, primaryid FROM units").fetchall())


def test_tres_versiones_en_trimestres_distintos_gana_la_ultima():
    con = _con([R("2013Q1", "11", "1", "1", "20130101"),
                R("2015Q2", "12", "1", "2", "20150401"),
                R("2020Q3", "13", "1", "3", "20200701")])
    info = deduplicate(con, "fda")
    assert _kept(con) == [("1", "2020Q3", "13")]
    assert info["rows_in"] == 3 and info["units"] == 1


def test_caseversion_manda_sobre_fda_dt_y_primaryid():
    # La versión 3 tiene FDA_DT y PRIMARYID menores (caso raro, pero la regla es explícita)
    con = _con([R("2015Q1", "99", "1", "2", "20150101"), R("2014Q1", "10", "1", "3", "20140101")])
    deduplicate(con, "fda")
    assert _kept(con) == [("1", "2014Q1", "10")]


def test_desempate_por_fda_dt_y_luego_por_primaryid():
    con = _con([R("2015Q1", "21", "2", "2", "20150101"), R("2015Q2", "20", "2", "2", "20150301"),
                R("2016Q1", "31", "3", "2", "20160101"), R("2016Q2", "39", "3", "2", "20160101")])
    deduplicate(con, "fda")
    assert _kept(con) == [("2", "2015Q2", "20"), ("3", "2016Q2", "39")]


def test_primaryid_se_compara_como_numero_no_como_texto():
    con = _con([R("2015Q1", "9", "4", "1", "20150101"), R("2015Q1", "10", "4", "1", "20150101")])
    deduplicate(con, "fda")
    assert _kept(con) == [("4", "2015Q1", "10")]


def test_misma_version_en_dos_extractos_gana_el_trimestre_mas_reciente():
    con = _con([R("2012Q4", "50001", "5000", "1", "20121201"), R("2013Q1", "50001", "5000", "1", "20121201")])
    info = deduplicate(con, "fda")
    assert _kept(con) == [("5000", "2013Q1", "50001")]
    assert info["ties_resolved_by_quarter"] == 1


def test_laers_mayor_fda_dt_y_luego_mayor_isr():
    con = _con([R("2012Q2", "8000001", "800", None, "20120501"),
                R("2012Q3", "8000002", "800", None, "20120401"),
                R("2012Q3", "8000003", "801", None, "20120801"),
                R("2012Q3", "8000004", "801", None, "20120801")])
    deduplicate(con, "fda")
    assert _kept(con) == [("L800", "2012Q2", "8000001"), ("L801", "2012Q3", "8000004")]


def test_laers_y_faers_separados_por_defecto_y_fusionados_si_se_pide():
    rows = [R("2012Q3", "7000009", "3000", None, "20120801"), R("2012Q4", "30001", "3000", "1", "20121001")]
    con = _con(rows)
    deduplicate(con, "fda")
    assert len(_kept(con)) == 2
    con = _con(rows)
    deduplicate(con, "fda", merge_laers_faers=True)
    assert _kept(con) == [("3000", "2012Q4", "30001")]
    # Con latest_primaryid también gana FAERS, aunque el ISR sea un número mayor
    con = _con(rows)
    deduplicate(con, "latest_primaryid", merge_laers_faers=True)
    assert _kept(con) == [("3000", "2012Q4", "30001")]


def test_latest_primaryid_puede_diferir_de_la_regla_fda():
    rows = [R("2015Q1", "99", "1", "2", "20150101"), R("2014Q1", "10", "1", "3", "20140101")]
    con = _con(rows)
    deduplicate(con, "latest_primaryid")
    assert _kept(con) == [("1", "2015Q1", "99")]


def test_none_no_deduplica():
    con = _con([R("2013Q1", "11", "1", "1", "20130101"), R("2015Q2", "12", "1", "2", "20150401")])
    info = deduplicate(con, "none")
    assert info["units"] == 2


def test_sin_caseid_cada_fila_es_su_propio_caso_y_se_cuenta():
    con = _con([R("2015Q1", "1", None, "1", "20150101"), R("2015Q1", "2", "", "1", "20150101")])
    info = deduplicate(con, "fda")
    assert info["units"] == 2 and info["without_caseid"] == 2


def test_regla_desconocida():
    with pytest.raises(ValueError, match="Opciones"):
        deduplicate(_con([]), "demografica")


def test_eliminados_solo_tocan_faers_salvo_fusion():
    rows = [R("2012Q3", "7000001", "5001", None, "20120801"), R("2019Q1", "50011", "5001", "1", "20190101"),
            R("2019Q1", "60011", "6001", "1", "20190101")]
    con = _con(rows)
    con.execute("CREATE TEMP TABLE deleted AS SELECT '5001' AS caseid")
    deduplicate(con, "fda")
    assert remove_deleted(con) == 1
    assert _kept(con) == [("6001", "2019Q1", "60011"), ("L5001", "2012Q3", "7000001")]

    con = _con(rows)
    con.execute("CREATE TEMP TABLE deleted AS SELECT '5001' AS caseid")
    deduplicate(con, "fda", merge_laers_faers=True)
    assert remove_deleted(con) == 1
    assert _kept(con) == [("6001", "2019Q1", "60011")]
