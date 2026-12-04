"""El hallazgo del repo, fijado como test: la consulta de rol de openFDA
`generic_name:"x" AND drugcharacterization:1` NO filtra por el rol de x.

Corre contra fixtures (foto 2026-12-04). Si openFDA cambiara la indexación
de `patient.drug` (por ejemplo, a objetos anidados), estos tests fallarían,
y eso sería una buena noticia que hay que ir a mirar.
"""

import pytest

from faers_signal.openfda import drug_query, event_query
from faers_signal.signals import analyze
from faers_signal.table import Table2x2

NAIVE = " AND patient.drug.drugcharacterization:1"


@pytest.mark.parametrize("drug", ["levothyroxine", "omeprazole", "infliximab", "ketoprofen", "piroxicam"])
def test_la_consulta_ingenua_devuelve_casi_todos_los_reportes(openfda_client, drug):
    total = openfda_client.total(drug_query(drug))
    naive = openfda_client.total(drug_query(drug) + NAIVE)
    assert naive / total > 0.99


@pytest.mark.parametrize("drug, exact_max", [("ketoprofen", 0.43), ("piroxicam", 0.27)])
def test_el_conteo_exacto_es_muy_distinto(openfda_client, drug, exact_max):
    """Ketoprofeno: 99,2 % según la consulta, 42,0 % exacto.
    Piroxicam: 99,5 % según la consulta, 26,5 % exacto."""
    dq = drug_query(drug)
    b = openfda_client.role_breakdown(drug, dq)
    total = openfda_client.total(dq)
    assert sum(b.values()) == total and b["unmatched"] == 0
    assert b["suspect"] / total < exact_max


def test_el_prr_ingenuo_es_el_de_cualquier_rol_no_el_de_sospechosa(openfda_client):
    """Piroxicam + melena: cualquier rol 3,29; consulta ingenua 3,30; exacto 10,16.
    Quien use la consulta cree haber restringido a sospechosas y obtiene el
    mismo número que sin restringir. Ningún error lo avisa."""
    dq, eq = drug_query("piroxicam"), event_query("MELAENA")
    naive = analyze(Table2x2.from_marginals(
        a=openfda_client.total(f"{dq} AND {eq}{NAIVE}"),
        n_drug=openfda_client.total(dq + NAIVE),
        n_event=openfda_client.total(eq),
        n_total=openfda_client.total(None),
    )).prr.value
    any_ = analyze(openfda_client.table("piroxicam", "MELAENA", drug_role="any")).prr.value
    exact = analyze(openfda_client.table("piroxicam", "MELAENA", drug_role="suspect")).prr.value
    assert naive == pytest.approx(any_, rel=0.01)
    assert exact / naive > 3


@pytest.mark.parametrize("drugs, event", [
    ("ketoprofen", "MELAENA"),
    ("piroxicam", "MELAENA"),
    ("nsaids", "GASTROINTESTINAL HAEMORRHAGE"),
    ("nsaids", "MELAENA"),
    ("tnf_inhibitors", "TUBERCULOSIS"),
])
def test_en_el_numerador_la_consulta_ingenua_siempre_cuenta_de_mas(openfda_client, drugs, event):
    """Celda a: la consulta ingenua nunca cuenta menos que el conteo exacto
    (todo reporte con x sospechosa tiene ALGUNA droga sospechosa) y, salvo
    cuando casi todo es sospechosa (anti-TNF + TB), cuenta bastante más."""
    from faers_signal.groups import resolve_drugs

    d = resolve_drugs(drugs)
    search = f"{drug_query(d)} AND {event_query(event)}"
    naive = openfda_client.total(search + NAIVE)
    exact = openfda_client.role_breakdown(d, search)["suspect"]
    assert naive >= exact
