"""Primer eje de sensibilidad: rol de la droga (any vs suspect).

Corre contra fixtures. Las cifras que se afirman son las que mide ESTE
pipeline sobre la foto de openFDA del 2026-12-04; ver NOTAS.md.
"""

import pytest

from faers_signal.groups import DRUG_GROUPS
from faers_signal.openfda import drug_query, event_query
from faers_signal.signals import analyze

EVENTOS_AINE = ["GASTROINTESTINAL HAEMORRHAGE", "GASTRIC ULCER", "MELAENA"]
PARES_CONOCIDOS = [
    ("tnf_inhibitors", "TUBERCULOSIS"),
    *[("nsaids", e) for e in EVENTOS_AINE],
]


@pytest.mark.parametrize("group, event", PARES_CONOCIDOS)
def test_desglose_de_rol_de_a_suma_a_completo(openfda_client, group, event):
    """Cada reporte de `a` (modo any) queda clasificado: nada se pierde."""
    drugs = DRUG_GROUPS[group]
    search = f"{drug_query(drugs)} AND {event_query(event)}"
    b = openfda_client.role_breakdown(drugs, search)
    a_any = openfda_client.table(drugs, event, drug_role="any").a
    assert sum(b.values()) == a_any
    assert b["unmatched"] == 0  # el regex de nombres casa con todo lo que devolvió la API


@pytest.mark.parametrize("drug", ["ketoprofen", "piroxicam"])
@pytest.mark.parametrize("event", EVENTOS_AINE)
def test_suspect_es_subconjunto_de_any(openfda_client, drug, event):
    t_any = openfda_client.table(drug, event, drug_role="any")
    t_sus = openfda_client.table(drug, event, drug_role="suspect")
    assert t_sus.a <= t_any.a
    assert t_sus.a + t_sus.b <= t_any.a + t_any.b
    # Lo que no depende del rol de la droga no cambia
    assert t_sus.a + t_sus.c == t_any.a + t_any.c
    assert t_sus.n == t_any.n


@pytest.mark.parametrize("drug", ["ketoprofen", "piroxicam"])
@pytest.mark.parametrize("event", EVENTOS_AINE)
def test_hallazgo_contar_concomitantes_diluye_la_senal(openfda_client, drug, event):
    """Hallazgo medido: para estos AINEs, contar solo como sospechosa SUBE el
    PRR respecto de contar en cualquier rol."""
    prr_any = analyze(openfda_client.table(drug, event, drug_role="any")).prr.value
    prr_sus = analyze(openfda_client.table(drug, event, drug_role="suspect")).prr.value
    assert prr_sus > prr_any
