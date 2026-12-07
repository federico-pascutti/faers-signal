"""Ingesta de los zips trimestrales: columnas variables, filas irregulares.

Contra los zips SINTÉTICOS de tests/quarterly_fixtures.py.
"""

import duckdb
import pytest

from faers_signal.quarterly.columns import canonical_columns, normalize_header
from faers_signal.quarterly.ingest import (
    IngestError,
    MissingDataError,
    TableStats,
    find_members,
    ingest_quarter,
    iter_records,
    load_report,
    table_path,
)
from faers_signal.quarterly.quarters import Quarter


def _q(data_dir, q, table, cols="*"):
    return duckdb.connect().execute(
        f"SELECT {cols} FROM read_parquet('{table_path(data_dir, Quarter.parse(q), table)}') ORDER BY ALL"
    ).fetchall()


# --- nombres de columnas ----------------------------------------------------

@pytest.mark.parametrize("raw, canon", [
    ("ISR", "primaryid"), ("CASE", "caseid"), ("﻿primaryid", "primaryid"),
    ("ï»¿primaryid", "primaryid"), (" rept_dt", "rept_dt"), ("GNDR_COD", "sex"), ("SEX", "sex"),
    ("I_F_COD", "i_f_code"), ("PROD_AI", "prod_ai"),
])
def test_encabezados_demo_drug_se_normalizan(raw, canon):
    table = "drug" if "prod" in raw.lower() else "demo"
    assert canonical_columns(table, [raw])[0] == [canon]


def test_secuencias_de_droga_de_ther_e_indi_se_llaman_igual():
    assert canonical_columns("ther", ["DSG_DRUG_SEQ"])[0] == ["drug_seq"]
    assert canonical_columns("indi", ["indi_drug_seq"])[0] == ["drug_seq"]
    assert canonical_columns("outc", ["outc_code"])[0] == ["outc_cod"]


def test_columna_desconocida_se_informa_y_se_conserva():
    names, _, unknown = canonical_columns("demo", ["primaryid", "columna_nueva"])
    assert names == ["primaryid", "columna_nueva"] and unknown == ["columna_nueva"]
    assert normalize_header("  Foo-Bar ") == "foobar"


def test_columnas_repetidas_tras_normalizar_es_error():
    with pytest.raises(ValueError, match="repetidas"):
        canonical_columns("demo", ["GNDR_COD", "sex"])


# --- lectura de filas -------------------------------------------------------

def test_filas_irregulares_se_reparan_o_se_rechazan_y_se_cuentan():
    lines = [
        b"A$B$C\n",
        b"1$2$3\n",            # normal
        b"4$5$6$\n",           # '$' final de más
        b"7$par\n", b"tido$9\n",  # partida en dos líneas
        b"\n",                 # en blanco
        b"x$y$z$w\n",          # columnas de más: rechazo
        b"10$11\n",            # corta y la siguiente empieza otra fila: rechazo
        b"12$13$14\n",
        b"\xc9$2$3\n",         # no es UTF-8
    ]
    s = TableStats(member="t")
    recs = list(iter_records(lines, s))
    assert recs[0] == ["A", "B", "C"]
    assert recs[1:] == [["1", "2", "3"], ["4", "5", "6"], ["7", "par tido", "9"], ["12", "13", "14"], ["É", "2", "3"]]
    assert (s.trailing_delimiter, s.repaired_multiline, s.rejected, s.blank_lines, s.latin1_lines) == (1, 1, 2, 1, 1)
    assert s.rejected_samples == ["x$y$z$w", "10$11"]


def test_zip_sin_tabla_obligatoria_es_error():
    with pytest.raises(IngestError, match="REAC"):
        find_members(["ascii/DEMO19Q1.txt", "ascii/DRUG19Q1.txt"], Quarter(2019, 1))


def test_dos_archivos_para_la_misma_tabla_es_error():
    with pytest.raises(IngestError, match="más de un archivo"):
        find_members(["a/DEMO19Q1.txt", "a/DEMO19Q1_new.txt", "a/DRUG19Q1.txt", "a/REAC19Q1.txt"],
                     Quarter(2019, 1))


def test_nombre_de_archivo_de_otro_trimestre_se_avisa():
    _, _, warnings = find_members(["DEMO19Q2.txt", "DRUG19Q1.txt", "REAC19Q1.txt"], Quarter(2019, 1))
    assert len(warnings) == 1 and "19Q2" in warnings[0]


# --- zips sintéticos completos ----------------------------------------------

def test_laers_y_faers_quedan_con_las_mismas_columnas(quarterly_dir):
    con = duckdb.connect()
    cols = {}
    for q in ("2012Q3", "2012Q4", "2014Q3", "2019Q1"):
        path = table_path(quarterly_dir, Quarter.parse(q), "demo")
        cols[q] = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM '{path}'").fetchall()}
    needed = {"quarter", "qidx", "source", "primaryid", "caseid", "caseversion", "fda_dt", "event_dt",
              "sex", "age", "age_cod", "occp_cod", "reporter_country", "occr_country"}
    for q, c in cols.items():
        assert needed <= c, (q, needed - c)
    assert "foll_seq" in cols["2012Q3"]  # columna solo de LAERS: se conserva


def test_laers_isr_y_case_pasan_a_primaryid_y_caseid(quarterly_dir):
    rows = _q(quarterly_dir, "2012Q3", "demo", "source, primaryid, caseid, caseversion, sex, occr_country")
    assert rows[0] == ("laers", "5000001", "5000", None, "F", None)
    rep = load_report(quarterly_dir, Quarter(2012, 3))
    assert rep["tables"]["demo"]["trailing_delimiter"] == 4
    assert rep["tables"]["demo"]["renamed"]["ISR"] == "primaryid"
    assert rep["tables"]["drug"]["missing_canonical"][:2] == ["caseid", "prod_ai"]


def test_2012q4_bom_espacio_y_gndr_cod(quarterly_dir):
    rows = _q(quarterly_dir, "2012Q4", "demo", "primaryid, sex, rept_dt")
    assert rows[0] == ("10011", "F", "20121015")
    drug = _q(quarterly_dir, "2012Q4", "drug", "primaryid, role_cod, drugname, prod_ai")
    assert ("10021", "C", "DRUGA", None) in drug
    assert _q(quarterly_dir, "2012Q4", "outc", "outc_cod")[0] == ("OT",)


def test_2014q3_mayusculas_latin1_y_fila_rechazada(quarterly_dir):
    rep = load_report(quarterly_dir, Quarter(2014, 3))
    assert rep["tables"]["drug"]["latin1_lines"] == 1
    assert rep["tables"]["reac"]["rejected"] == 1
    assert rep["tables"]["reac"]["rows"] == 6
    assert any("rechazadas" in w for w in rep["warnings"])
    drug = _q(quarterly_dir, "2014Q3", "drug", "drugname, prod_ai")
    assert ("ACETAMINOFÉN", "ACETAMINOPHEN") in drug
    assert ("COMBO", "DRUGA\\DRUGB") in drug


def test_2019q1_fila_partida_y_lista_de_eliminados(quarterly_dir):
    rep = load_report(quarterly_dir, Quarter(2019, 1))
    assert rep["tables"]["drug"]["repaired_multiline"] == 1
    assert rep["deleted"]["caseids"] == 2 and rep["deleted"]["unparsed_lines"] == 0
    drug = _q(quarterly_dir, "2019Q1", "drug", "primaryid, drugname")
    assert ("20051", "DRUGA  10MG") in drug
    deleted = duckdb.connect().execute(
        f"SELECT caseid FROM '{table_path(quarterly_dir, Quarter(2019, 1), 'deleted')}' ORDER BY 1").fetchall()
    assert deleted == [("2002",), ("5001",)]


def test_listas_de_eliminados_con_los_nombres_reales():
    names = ["ascii/DEMO19Q1.txt", "ascii/DRUG19Q1.txt", "ascii/REAC19Q1.txt",
             "deleted/ADR19Q1DeletedCases.txt", "deleted/AllDeletedCases.txt", "ascii/STAT19Q1.txt"]
    _, deleted, warnings = find_members(names, Quarter(2019, 1))
    assert deleted == ["deleted/ADR19Q1DeletedCases.txt", "deleted/AllDeletedCases.txt"]
    assert warnings == []
    _, deleted, _ = find_members(["Deleted/DELETE26Q3.txt", "ASCII/DEMO26Q3.txt", "ASCII/DRUG26Q3.txt",
                                  "ASCII/REAC26Q3.txt"], Quarter(2026, 3))
    assert deleted == ["Deleted/DELETE26Q3.txt"]


def test_txt_no_reconocido_se_avisa():
    _, _, warnings = find_members(["DEMO19Q1.txt", "DRUG19Q1.txt", "REAC19Q1.txt", "otros/NUEVO19Q1.txt"],
                                  Quarter(2019, 1))
    assert warnings == ["otros/NUEVO19Q1.txt: archivo .txt no reconocido (no se lee)"]


def test_2019q2_lista_con_nombre_de_2019(quarterly_dir):
    rep = load_report(quarterly_dir, Quarter(2019, 2))
    assert rep["deleted"]["files"][0]["member"] == "deleted/ADR19Q2DeletedCases.txt"
    assert rep["deleted"]["caseids"] == 1


def test_ingesta_idempotente(quarterly_dir):
    before = load_report(quarterly_dir, Quarter(2019, 2))
    again = ingest_quarter(quarterly_dir, Quarter(2019, 2))
    assert again["ingested_at"] == before["ingested_at"]  # no rehízo nada


def test_trimestre_no_bajado_es_error_explicito(quarterly_dir):
    with pytest.raises(MissingDataError, match="quarterly-download"):
        ingest_quarter(quarterly_dir, Quarter(2020, 1))
