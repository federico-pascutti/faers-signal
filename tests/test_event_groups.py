"""Grupos de términos de evento (tercer eje de sensibilidad)."""

import pytest
from conftest import FIXTURES

from faers_signal.cli import main
from faers_signal.event_groups import load_event_groups, resolve_event
from faers_signal.groups import DRUG_GROUPS


def test_grupos_minimos_existen():
    groups = load_event_groups()
    for name in ("tuberculosis_all", "gi_haemorrhage", "gastric_ulcer"):
        assert name in groups and len(groups[name].terms) > 1


def test_datos_de_grupos_son_validos():
    for g in load_event_groups().values():
        assert all(t == t.upper() for t in g.terms)
        assert len(set(g.terms)) == len(g.terms)
        assert not set(g.terms) & set(g.excluded)
        assert g.description


def test_resolve_event_grupo_y_termino_suelto():
    label, terms = resolve_event("tuberculosis_all")
    assert label == "tuberculosis_all" and "PULMONARY TUBERCULOSIS" in terms
    # El PT "TUBERCULOSIS" sigue siendo un PT suelto, no el grupo
    assert resolve_event("TUBERCULOSIS") == ("TUBERCULOSIS", ("TUBERCULOSIS",))
    assert resolve_event("tuberculosis") == ("TUBERCULOSIS", ("TUBERCULOSIS",))
    assert resolve_event("melaena") == ("MELAENA", ("MELAENA",))


@pytest.mark.parametrize(
    "drug_group, term, group",
    [
        ("tnf_inhibitors", "TUBERCULOSIS", "tuberculosis_all"),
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


def test_nombre_de_grupo_no_puede_ser_un_pt(monkeypatch):
    import faers_signal.event_groups as eg

    toml = '[tuberculosis]\ndescription = "x"\nterms = ["TUBERCULOSIS"]\n'

    class Fake:
        def joinpath(self, _):
            return self

        def read_text(self, _):
            return toml

    monkeypatch.setattr(eg, "files", lambda _: Fake())
    eg.load_event_groups.cache_clear()
    try:
        with pytest.raises(ValueError, match="coincide con un Preferred Term"):
            eg.load_event_groups()
    finally:
        eg.load_event_groups.cache_clear()
