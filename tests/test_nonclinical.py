"""Términos no clínicos: filtrados del top-N por defecto, nunca en silencio."""

import csv

from conftest import FIXTURES

from faers_signal.cli import main
from faers_signal.nonclinical import ALL_NON_CLINICAL, NON_CLINICAL_TERMS, is_non_clinical


def test_lista_explicita_contiene_los_terminos_pedidos():
    for t in ("OFF LABEL USE", "DRUG INEFFECTIVE", "PRODUCT USE ISSUE"):
        assert t in ALL_NON_CLINICAL


def test_lista_sin_repetidos_y_en_mayusculas():
    todos = [t for terms in NON_CLINICAL_TERMS.values() for t in terms]
    assert len(todos) == len(set(todos))
    assert all(t == t.upper() for t in todos)


def test_is_non_clinical():
    assert is_non_clinical("off label use")
    assert not is_non_clinical("MELAENA")
    # Indicaciones y empeoramiento de la condición son clínicos (aunque
    # confundan): no se filtran. Ver docs/DECISIONS.md.
    assert not is_non_clinical("CONDITION AGGRAVATED")
    assert not is_non_clinical("RHEUMATOID ARTHRITIS")


def _run(tmp_path, *extra):
    return main([
        "pairs", "--drug", "infliximab", "--top", "3", *extra,
        "--offline", "--cache-dir", str(FIXTURES), "--out-dir", str(tmp_path),
    ])


def test_top_n_por_defecto_excluye_no_clinicos_y_lo_dice(tmp_path, capsys):
    assert _run(tmp_path) == 0
    err = capsys.readouterr().err
    # infliximab: OFF LABEL USE y DRUG INEFFECTIVE encabezan el ranking real
    assert "OFF LABEL USE" in err and "DRUG INEFFECTIVE" in err

    rows = list(csv.DictReader((tmp_path / "faers_infliximab.csv").open(encoding="utf-8")))
    assert len(rows) == 3
    assert all(r["non_clinical"] == "False" for r in rows)

    # El ranking completo se conserva, con la bandera: no se borra nada
    ranking = list(csv.DictReader((tmp_path / "faers_infliximab_ranking.csv").open(encoding="utf-8")))
    off = next(r for r in ranking if r["term"] == "OFF LABEL USE")
    assert off["non_clinical"] == "True" and off["included"] == "False"
    assert sum(r["included"] == "True" for r in ranking) == 3

    md = (tmp_path / "faers_infliximab.md").read_text(encoding="utf-8")
    assert "excluidos del ranking" in md and "OFF LABEL USE" in md


def test_include_non_clinical_los_analiza_y_los_marca(tmp_path):
    assert _run(tmp_path, "--include-non-clinical") == 0
    rows = list(csv.DictReader((tmp_path / "faers_infliximab.csv").open(encoding="utf-8")))
    flags = {r["event"]: r["non_clinical"] for r in rows}
    assert flags["OFF LABEL USE"] == "True"
    assert flags["DRUG INEFFECTIVE"] == "True"
    assert "False" in flags.values()


def test_evento_no_clinico_pedido_explicitamente_se_marca(tmp_path, capsys):
    assert main([
        "pairs", "--drug", "infliximab", "--event", "OFF LABEL USE",
        "--offline", "--cache-dir", str(FIXTURES), "--out-dir", str(tmp_path),
    ]) == 0
    assert "no es un evento adverso clínico" in capsys.readouterr().err
    rows = list(csv.DictReader((tmp_path / "faers_infliximab.csv").open(encoding="utf-8")))
    assert rows[0]["non_clinical"] == "True"
