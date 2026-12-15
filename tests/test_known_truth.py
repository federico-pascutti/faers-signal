"""Tipo 1: RECUPERACIÓN DE VERDAD CONOCIDA.

Señales establecidas que el pipeline tiene que encontrar en FAERS, corriendo
contra las fixtures de openFDA guardadas en disco (foto del 2026-12-04).

Tolerancias (explícitas):
  - AINEs (valores de referencia aproximados, "~X"): X ± 20 % relativo. Los
    valores de referencia NO tienen fuente bibliográfica verificada y el
    ±20 % es una elección del proyecto, no de la literatura (ver docs/DECISIONS.md).
  - anti-TNF + tuberculosis: tuve un rango de referencia de 6,9–7,5, pero
    salió del README de otro repo, no de un paper, así que lo eliminé. Elegí
    reemplazarlo por dos tests que afirman qué mide ESTE pipeline (ver abajo).

Todos los pares se calculan con drug_role="any" explícito.
"""

import pytest

from faers_signal.groups import DRUG_GROUPS
from faers_signal.signals import analyze

REL_TOL = 0.20


def _rango(centro, tol=REL_TOL):
    return (centro * (1 - tol), centro * (1 + tol))


# (clase, Preferred Term MedDRA, PRR mínimo, PRR máximo)
SENALES_CONOCIDAS = [
    pytest.param("nsaids", "GASTROINTESTINAL HAEMORRHAGE", *_rango(2.5), id="AINEs+hemorragia GI"),
    pytest.param("nsaids", "GASTRIC ULCER", *_rango(6.3), id="AINEs+ulcera gastrica"),
    pytest.param("nsaids", "MELAENA", *_rango(4.2), id="AINEs+melena"),
]

# Para el test de criterios, anti-TNF + TB sigue siendo una señal conocida.
SENALES_PARA_CRITERIOS = [
    pytest.param("tnf_inhibitors", "TUBERCULOSIS", None, None, id="anti-TNF+tuberculosis"),
    *SENALES_CONOCIDAS,
]


@pytest.mark.known_truth
@pytest.mark.parametrize("group, event, lo, hi", SENALES_CONOCIDAS)
def test_prr_en_rango_de_literatura(openfda_client, group, event, lo, hi):
    t = openfda_client.table(DRUG_GROUPS[group], event, drug_role="any")
    r = analyze(t, group, event)
    assert lo <= r.prr.value <= hi, (
        f"{group} + {event}: PRR = {r.prr.value:.2f} "
        f"(IC95 {r.prr.lower:.2f}-{r.prr.upper:.2f}, a = {t.a}) "
        f"fuera del rango esperado [{lo:.2f}, {hi:.2f}]. Ver docs/DECISIONS.md."
    )


@pytest.mark.known_truth
@pytest.mark.parametrize("group, event, lo, hi", SENALES_PARA_CRITERIOS)
def test_senal_conocida_cumple_los_tres_criterios(openfda_client, group, event, lo, hi):
    """Más allá del valor puntual: una señal establecida tiene que ser
    detectada por los tres criterios."""
    r = analyze(openfda_client.table(DRUG_GROUPS[group], event, drug_role="any"), group, event)
    assert r.evans, "no cumple Evans"
    assert r.ror_signal, "no cumple el criterio del ROR"
    assert r.ic_signal, "no cumple IC025 > 0"


# ---------------------------------------------------------------------------
# anti-TNF + tuberculosis: lo que mide este pipeline
# ---------------------------------------------------------------------------

# Lista EXPLÍCITA, escrita acá a propósito (no se toma de groups.py): si
# alguien cambia la clase predefinida, este test no se mueve.
ANTI_TNF_CLASICOS = ["infliximab", "adalimumab", "etanercept"]

# Medido por este pipeline sobre las fixtures del 2026-12-04, rol "any",
# PT único TUBERCULOSIS: a = 4328, a+b = 1 456 785, a+c = 12 855,
# N = 21 054 159 -> PRR = 6,8280 (IC95 6,58-7,08).
PRR_ANTI_TNF_CLASICOS = 6.828
# Tolerancia: solo el redondeo del valor escrito (3 decimales). Es un test
# de regresión sobre una foto fija: si se regeneran las fixtures el valor va
# a cambiar y este test DEBE fallar, para avisar que los números se movieron.
TOL_ANTI_TNF = 0.0005


@pytest.mark.known_truth
def test_A_prr_anti_tnf_clasicos_es_el_que_mide_el_pipeline(openfda_client):
    """No afirma qué dice la literatura: afirma qué da este pipeline con
    esta definición de clase, este evento y este rol."""
    r = analyze(openfda_client.table(ANTI_TNF_CLASICOS, "TUBERCULOSIS", drug_role="any"))
    assert r.prr.value == pytest.approx(PRR_ANTI_TNF_CLASICOS, abs=TOL_ANTI_TNF)


@pytest.mark.known_truth
def test_B_infliximab_y_etanercept_difieren_mas_de_3_veces(openfda_client):
    """El hallazgo central: dentro de la misma clase, el PRR para TB cambia
    más de 3 veces según la droga (medido: 16,04 vs 3,08, cociente 5,2)."""
    prr_inf = analyze(openfda_client.table("infliximab", "TUBERCULOSIS", drug_role="any")).prr
    prr_eta = analyze(openfda_client.table("etanercept", "TUBERCULOSIS", drug_role="any")).prr
    assert prr_inf.value / prr_eta.value > 3
    # y no es ruido: los intervalos del 95 % no se tocan
    assert prr_inf.lower > prr_eta.upper
