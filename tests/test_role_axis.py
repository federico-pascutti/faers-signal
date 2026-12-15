"""Primer eje de sensibilidad: rol de la droga (any vs suspect).

Corre contra fixtures. Las cifras que se afirman son las que mide ESTE
pipeline sobre la foto de openFDA del 2026-12-04; ver docs/DECISIONS.md.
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


# ---------------------------------------------------------------------------
# Eje de rol EXACTO en los cuatro pares conocidos (numerador y denominador).
# Valores medidos por este pipeline sobre la foto del 2026-12-04, recorriendo
# 1.604.337 reportes anti-TNF y 775.835 de AINEs. La tolerancia cubre solo el
# redondeo: son tests de regresión y TIENEN que fallar si cambian los datos.
# ---------------------------------------------------------------------------

PRR_SUSPECT_EXACTO = {
    ("tnf_inhibitors", "TUBERCULOSIS"): 8.177,
    ("nsaids", "GASTROINTESTINAL HAEMORRHAGE"): 3.781,
    ("nsaids", "GASTRIC ULCER"): 10.733,
    ("nsaids", "MELAENA"): 7.427,
}
TOL_REDONDEO = 0.0005


@pytest.mark.parametrize("group, event", PARES_CONOCIDOS)
def test_prr_suspect_exacto_de_los_pares_conocidos(openfda_client, group, event):
    r = analyze(openfda_client.table(DRUG_GROUPS[group], event, drug_role="suspect"))
    assert r.prr.value == pytest.approx(PRR_SUSPECT_EXACTO[(group, event)], abs=TOL_REDONDEO)


@pytest.mark.parametrize("group", ["tnf_inhibitors", "nsaids"])
def test_desglose_de_rol_del_denominador_suma_a_completo(openfda_client, group):
    drugs = DRUG_GROUPS[group]
    b = openfda_client.role_breakdown(drugs, drug_query(drugs))
    assert sum(b.values()) == openfda_client.total(drug_query(drugs))
    assert b["unmatched"] == 0


@pytest.mark.parametrize("event", EVENTOS_AINE)
def test_hallazgo_aines_el_rol_mueve_el_prr_y_los_ic_no_se_tocan(openfda_client, event):
    """AINEs: solo el 44 % de sus reportes los tienen como sospechosos. Contar
    solo como sospechosa sube el PRR entre 1,6 y 1,8 veces, y los IC95 de
    ambos modos no se superponen."""
    drugs = DRUG_GROUPS["nsaids"]
    any_ = analyze(openfda_client.table(drugs, event, drug_role="any")).prr
    sus = analyze(openfda_client.table(drugs, event, drug_role="suspect")).prr
    assert 1.5 < sus.value / any_.value < 1.9
    assert sus.lower > any_.upper


def test_hallazgo_anti_tnf_el_rol_casi_no_importa(openfda_client):
    """Anti-TNF: sospechosos en el 97 % de sus reportes; el PRR cambia < 2 %
    y los IC95 se superponen."""
    drugs = DRUG_GROUPS["tnf_inhibitors"]
    any_ = analyze(openfda_client.table(drugs, "TUBERCULOSIS", drug_role="any")).prr
    sus = analyze(openfda_client.table(drugs, "TUBERCULOSIS", drug_role="suspect")).prr
    assert abs(sus.value / any_.value - 1) < 0.02
    assert sus.lower < any_.upper
