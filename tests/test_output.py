"""Tipo 7: SALIDA. El CSV y el Markdown se escriben y no están vacíos."""

import csv

import pytest
from conftest import FIXTURES

from faers_signal.cli import main
from faers_signal.report import DISCLAIMER, write_csv, write_markdown
from faers_signal.signals import analyze
from faers_signal.table import Table2x2

RESULTADOS = [
    analyze(Table2x2(200, 800, 4_800, 94_200), "drogaX", "EVENTO A"),
    analyze(Table2x2(2, 98, 498, 99_402), "drogaX", "EVENTO B"),
]


def test_csv_se_escribe_con_una_fila_por_par(tmp_path):
    path = write_csv(RESULTADOS, tmp_path / "out.csv")
    assert path.stat().st_size > 0
    with path.open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 2
    assert rows[0]["event"] == "EVENTO A"
    assert rows[0]["signal_evans"] == "True"
    assert float(rows[0]["PRR"]) == pytest.approx(RESULTADOS[0].prr.value)


def test_markdown_se_escribe_y_lleva_la_advertencia(tmp_path):
    path = write_markdown(RESULTADOS, tmp_path / "out.md")
    text = path.read_text(encoding="utf-8")
    assert text.strip()
    assert DISCLAIMER in text
    assert "EVENTO A" in text and "EVENTO B" in text
    assert "a = 200" in text


def test_salida_vacia_se_rechaza(tmp_path):
    with pytest.raises(ValueError):
        write_csv([], tmp_path / "x.csv")
    with pytest.raises(ValueError):
        write_markdown([], tmp_path / "x.md")


def test_cli_de_punta_a_punta_offline(tmp_path, capsys):
    """El CLI con las fixtures en disco: sin red, escribe CSV y Markdown."""
    code = main([
        "--drug", "nsaids", "--event", "melaena",
        "--offline", "--cache-dir", str(FIXTURES), "--out-dir", str(tmp_path),
    ])
    assert code == 0
    csv_file = tmp_path / "faers_nsaids.csv"
    md_file = tmp_path / "faers_nsaids.md"
    assert csv_file.stat().st_size > 0
    assert md_file.stat().st_size > 0
    out = capsys.readouterr().out
    assert "MELAENA" in out and "PRR" in out


def test_cli_par_no_calculable_sale_con_error(tmp_path, monkeypatch, capsys):
    from faers_signal import cli

    def tabla_invalida(self, drugs, event, **kwargs):
        raise cli.InvalidTableError("La celda c es 0")

    monkeypatch.setattr(cli.OpenFDAClient, "table", tabla_invalida)
    code = main(["--drug", "x", "--event", "y", "--offline",
                 "--cache-dir", str(tmp_path), "--out-dir", str(tmp_path)])
    assert code == 1
    assert "no calculable" in capsys.readouterr().err
