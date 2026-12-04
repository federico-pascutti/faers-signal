"""Tipo 1: RECUPERACIÓN DE VERDAD CONOCIDA.

Señales establecidas que el pipeline tiene que encontrar en FAERS, corriendo
contra las fixtures de openFDA guardadas en disco.

Tolerancias (explícitas):
  - anti-TNF + tuberculosis: rango cerrado dado en la consigna, 6,9 a 7,5.
  - AINEs (valores "~X" en la consigna): X ± 20 % relativo. El 20 % es una
    decisión mía (ver NOTAS.md): cubre cambios de versión de la base y de la
    lista exacta de AINEs, pero es lo bastante estrecho como para detectar
    un error de consulta (p. ej. usar el término MedDRA equivocado).

Si un valor real no cae en su rango el test se deja FALLANDO a propósito:
la discrepancia está documentada en NOTAS.md y no se ajusta el test.
"""

import pytest

from faers_signal.groups import DRUG_GROUPS
from faers_signal.signals import analyze

REL_TOL = 0.20


def _rango(centro, tol=REL_TOL):
    return (centro * (1 - tol), centro * (1 + tol))


# (clase, Preferred Term MedDRA, PRR mínimo, PRR máximo)
SENALES_CONOCIDAS = [
    pytest.param("tnf_inhibitors", "TUBERCULOSIS", 6.9, 7.5, id="anti-TNF+tuberculosis"),
    pytest.param("nsaids", "GASTROINTESTINAL HAEMORRHAGE", *_rango(2.5), id="AINEs+hemorragia GI"),
    pytest.param("nsaids", "GASTRIC ULCER", *_rango(6.3), id="AINEs+ulcera gastrica"),
    pytest.param("nsaids", "MELAENA", *_rango(4.2), id="AINEs+melena"),
]


@pytest.mark.known_truth
@pytest.mark.parametrize("group, event, lo, hi", SENALES_CONOCIDAS)
def test_prr_en_rango_de_literatura(openfda_client, group, event, lo, hi):
    t = openfda_client.table(DRUG_GROUPS[group], event, drug_role="any")
    r = analyze(t, group, event)
    assert lo <= r.prr.value <= hi, (
        f"{group} + {event}: PRR = {r.prr.value:.2f} "
        f"(IC95 {r.prr.lower:.2f}-{r.prr.upper:.2f}, a = {t.a}) "
        f"fuera del rango esperado [{lo:.2f}, {hi:.2f}]. Ver NOTAS.md."
    )


@pytest.mark.known_truth
@pytest.mark.parametrize("group, event, lo, hi", SENALES_CONOCIDAS)
def test_senal_conocida_cumple_los_tres_criterios(openfda_client, group, event, lo, hi):
    """Más allá del valor puntual: una señal establecida tiene que ser
    detectada por los tres criterios."""
    r = analyze(openfda_client.table(DRUG_GROUPS[group], event, drug_role="any"), group, event)
    assert r.evans, "no cumple Evans"
    assert r.ror_signal, "no cumple el criterio del ROR"
    assert r.ic_signal, "no cumple IC025 > 0"
