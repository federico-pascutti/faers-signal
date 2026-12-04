"""Sensibilidad de clase como función reutilizable (segundo eje)."""

import math

import pytest

from faers_signal.sensitivity import class_sensitivity, summarize
from faers_signal.signals import analyze
from faers_signal.table import InvalidTableError, Table2x2


def _r(name, t):
    return analyze(t, name, "EV")


def test_summarize_rango_y_cociente_a_mano():
    # PRR de cada miembro con N = 100 000 y a+b = 1000:
    #   x: a=10, c=90   -> (10/1000)/(90/99000) = 11
    #   y: a=20, c=80   -> (20/1000)/(80/99000) = 24,75
    x = _r("x", Table2x2(10, 990, 90, 98_910))
    y = _r("y", Table2x2(20, 980, 80, 98_920))
    s = summarize(_r("clase", Table2x2(30, 1970, 70, 97_930)), [x, y], min_cases=10)
    assert s.prr_min.drug == "x" and s.prr_max.drug == "y"
    assert s.prr_min.prr.value == pytest.approx(11)
    assert s.prr_max.prr.value == pytest.approx(24.75)
    assert s.ratio == pytest.approx(24.75 / 11)
    assert s.ratio_all == s.ratio  # los dos llegan al piso


def test_piso_de_casos_saca_del_cociente_al_miembro_chico_pero_lo_muestra():
    # Con N = 100 000 y a+b = 1000:
    #   chico: a=5,  c=95   -> (5/1000)/(95/99000)   = 5,2105...
    #   x:     a=40, c=60   -> (40/1000)/(60/99000)  = 66
    #   y:     a=80, c=20   -> (80/1000)/(20/99000)  = 396
    chico = _r("chico", Table2x2(5, 995, 95, 98_905))
    x = _r("x", Table2x2(40, 960, 60, 98_940))
    y = _r("y", Table2x2(80, 920, 20, 98_980))
    s = summarize(_r("clase", Table2x2(125, 2875, 175, 96_825)), [chico, x, y])
    assert s.min_cases == 30
    assert s.prr_min_all.drug == "chico"
    assert s.ratio_all == pytest.approx(396 / (5 / 1000 / (95 / 99_000)))
    assert s.prr_min.drug == "x" and s.ratio == pytest.approx(396 / 66)
    assert s.below_floor == [chico] and chico in s.members


def test_sin_dos_miembros_sobre_el_piso_el_cociente_principal_es_none():
    x = _r("x", Table2x2(10, 990, 90, 98_910))
    y = _r("y", Table2x2(20, 980, 80, 98_920))
    s = summarize(_r("clase", Table2x2(30, 1970, 70, 97_930)), [x, y])
    assert s.ratio is None and not s.has_floor_range
    assert s.ratio_all == pytest.approx(24.75 / 11)


def test_miembro_con_a_cero_se_reporta_pero_no_entra_al_rango():
    cero = _r("cero", Table2x2(0, 1000, 100, 98_900))
    x = _r("x", Table2x2(10, 990, 90, 98_910))
    y = _r("y", Table2x2(20, 980, 80, 98_920))
    s = summarize(_r("clase", Table2x2(30, 2970, 70, 96_930)), [cero, x, y])
    assert math.isfinite(s.ratio_all)
    assert any(d == "cero" and "a = 0" in why for d, why in s.excluded)
    assert cero in s.members  # no se borró


def test_hace_falta_rango():
    x = _r("x", Table2x2(10, 990, 90, 98_910))
    with pytest.raises(ValueError):
        summarize(x, [x])


class FakeClient:
    def __init__(self, tables):
        self.tables = tables

    def table(self, drugs, terms, drug_role="any"):
        key = drugs if isinstance(drugs, str) else "+".join(drugs)
        t = self.tables[key]
        if isinstance(t, Exception):
            raise t
        return t


def test_class_sensitivity_con_cliente_falso_y_miembro_invalido():
    c = FakeClient({
        "x+y+z": Table2x2(30, 1970, 70, 97_930),
        "x": Table2x2(10, 990, 90, 98_910),
        "y": Table2x2(20, 980, 80, 98_920),
        "z": InvalidTableError("La celda c es 0"),
    })
    s = class_sensitivity(c, ["x", "y", "z"], ["ev"], class_label="xyz")
    assert s.class_result.drug == "xyz"
    assert [m.drug for m in s.members] == ["x", "y"]
    assert s.excluded == (("z", "tabla no calculable: La celda c es 0"),)


def test_class_sensitivity_sobre_fixtures_anti_tnf(openfda_client):
    from faers_signal.groups import DRUG_GROUPS

    s = class_sensitivity(
        openfda_client, DRUG_GROUPS["tnf_inhibitors"], ["TUBERCULOSIS"], class_label="tnf_inhibitors"
    )
    assert len(s.members) == 5 and not s.excluded
    # La clase queda dentro del rango de sus miembros
    assert s.prr_min_all.prr.value < s.class_result.prr.value < s.prr_max_all.prr.value
    # Todos los anti-TNF tienen >= 30 casos de TB: el piso no cambia nada
    assert not s.below_floor and s.ratio == s.ratio_all


def test_cli_class_sensitivity_escribe_csv_y_markdown(tmp_path, capsys):
    import csv

    from conftest import FIXTURES

    from faers_signal.cli import main

    code = main([
        "class-sensitivity", "--drug", "nsaids", "--event", "MELAENA",
        "--offline", "--cache-dir", str(FIXTURES), "--out-dir", str(tmp_path),
    ])
    assert code == 0
    csv_path = tmp_path / "class_nsaids_MELAENA.csv"
    md_path = tmp_path / "class_nsaids_MELAENA.md"
    rows = list(csv.DictReader(csv_path.open(encoding="utf-8")))
    assert [r["scope"] for r in rows].count("class") == 1
    assert [r["scope"] for r in rows].count("member") == 12
    md = md_path.read_text(encoding="utf-8")
    assert "cociente máx/mín" in md and "La desproporcionalidad NO es causalidad" in md
    out = capsys.readouterr().out
    assert "Rango entre miembros con al menos 30 casos" in out
    assert "Por debajo del piso de 30 casos" in out and "nabumetone" in out
    rows_by_drug = {r["drug"]: r for r in rows}
    assert "piso de 30" in rows_by_drug["nabumetone"]["range_note"]


def test_cli_sin_subcomando_sigue_siendo_pairs(tmp_path):
    from conftest import FIXTURES

    from faers_signal.cli import main

    assert main([
        "--drug", "nsaids", "--event", "melaena",
        "--offline", "--cache-dir", str(FIXTURES), "--out-dir", str(tmp_path),
    ]) == 0


def test_cli_suspect_sin_api_key_explica_como_obtenerla(tmp_path, capsys, monkeypatch):
    """Con los conteos de infliximab en caché pero sin el desglose por rol,
    el modo suspect tiene que cortar ANTES de usar la red y decir qué hacer."""
    import shutil

    import requests

    from conftest import FIXTURES

    from faers_signal.cli import main

    def no_network(*a, **k):
        raise AssertionError("no debería usar la red")

    monkeypatch.setattr(requests.Session, "get", no_network)
    cache = tmp_path / "cache"
    shutil.copytree(FIXTURES, cache)
    code = main([
        "pairs", "--drug", "infliximab", "--event", "TUBERCULOSIS", "--drug-role", "suspect",
        "--cache-dir", str(cache), "--out-dir", str(tmp_path / "out"),
    ])
    assert code == 2
    err = capsys.readouterr().err
    assert "OPENFDA_API_KEY" in err and "open.fda.gov/apis/authentication" in err
    assert not (tmp_path / "out").exists()


def test_hallazgo_en_aines_el_cociente_alto_lo_pone_el_ruido(openfda_client):
    """Medido (foto 2026-12-04): en AINEs + úlcera gástrica, sin piso el
    cociente supera 7 por nabumetona (6 casos); con piso de 30 queda < 2."""
    from faers_signal.groups import DRUG_GROUPS

    s = class_sensitivity(openfda_client, DRUG_GROUPS["nsaids"], ["GASTRIC ULCER"], class_label="nsaids")
    assert s.prr_min_all.drug == "nabumetone" and s.prr_min_all.table.a < 30
    assert s.ratio_all > 7
    assert s.ratio < 2
