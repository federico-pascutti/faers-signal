"""Grupos de términos de evento (tercer eje de sensibilidad)."""

import pytest
from conftest import FIXTURES

from faers_signal.cli import main
from faers_signal.event_groups import load_event_groups, resolve_event
from faers_signal.groups import DRUG_GROUPS


def test_grupos_minimos_existen():
    groups = load_event_groups()
    for name in ("tuberculosis", "gi_haemorrhage", "gastric_ulcer"):
        assert name in groups and len(groups[name].terms) > 1


def test_datos_de_grupos_son_validos():
    for g in load_event_groups().values():
        assert all(t == t.upper() for t in g.terms)
        assert len(set(g.terms)) == len(g.terms)
        assert not set(g.terms) & set(g.excluded)
        assert g.description


def test_resolve_event_grupo_y_termino_suelto():
    label, terms = resolve_event("Tuberculosis")
    assert label == "tuberculosis" and "PULMONARY TUBERCULOSIS" in terms
    assert resolve_event("melaena") == ("MELAENA", ("MELAENA",))


@pytest.mark.parametrize(
    "drug_group, term, group",
    [
        ("tnf_inhibitors", "TUBERCULOSIS", "tuberculosis"),
        ("nsaids", "GASTROINTESTINAL HAEMORRHAGE", "gi_haemorrhage"),
        ("nsaids", "GASTRIC ULCER", "gastric_ulcer"),
    ],
)
def test_grupo_es_superconjunto_del_termino(openfda_client, drug_group, term, group):
    drugs = DRUG_GROUPS[drug_group]
    t_term = openfda_client.table(drugs, term)
    t_group = openfda_client.table(drugs, resolve_event(group)[1])
    assert t_group.a > t_term.a
    assert t_group.a + t_group.c > t_term.a + t_term.c
    assert t_group.n == t_term.n


def test_cli_acepta_nombre_de_grupo(tmp_path, capsys):
    code = main([
        "--drug", "nsaids", "--event", "gastric_ulcer",
        "--offline", "--cache-dir", str(FIXTURES), "--out-dir", str(tmp_path),
    ])
    assert code == 0
    out = capsys.readouterr().out
    assert "gastric_ulcer" in out and "Grupo de eventos (5 PT)" in out
    csv_text = (tmp_path / "faers_nsaids.csv").read_text()
    assert "GASTRIC ULCER PERFORATION" in csv_text  # event_terms
