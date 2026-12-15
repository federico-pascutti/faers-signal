"""Preferred Terms que NO son eventos adversos clínicos.

Describen cómo se usó el producto, si funcionó, o una exposición sin evento.
Se filtran del ranking top-N por defecto, pero NUNCA en silencio: se marcan
con una bandera y se listan en las salidas. `--include-non-clinical` los
incluye en el análisis.

Lista explícita y revisable; cada término se vio en rankings reales de
openFDA o es una variante directa de uno que sí se vio. Ver README y docs/DECISIONS.md.
"""

NON_CLINICAL_TERMS: dict[str, tuple[str, ...]] = {
    # Uso, administración o error de medicación
    "uso_del_producto": (
        "OFF LABEL USE",
        "PRODUCT USE ISSUE",
        "PRODUCT USE IN UNAPPROVED INDICATION",
        "INTENTIONAL PRODUCT USE ISSUE",
        "INAPPROPRIATE SCHEDULE OF PRODUCT ADMINISTRATION",
        "CONTRAINDICATED PRODUCT ADMINISTERED",
        "INCORRECT DOSE ADMINISTERED",
        "PRODUCT DOSE OMISSION ISSUE",
        "PRODUCT DOSE OMISSION",
        "WRONG TECHNIQUE IN PRODUCT USAGE PROCESS",
        "PRODUCT ADMINISTERED TO PATIENT OF INAPPROPRIATE AGE",
        "MEDICATION ERROR",
    ),
    # Falta de eficacia (reportable en farmacovigilancia, pero no es toxicidad)
    "eficacia": (
        "DRUG INEFFECTIVE",
        "DRUG INEFFECTIVE FOR UNAPPROVED INDICATION",
        "TREATMENT FAILURE",
        "THERAPEUTIC PRODUCT EFFECT INCOMPLETE",
        "THERAPEUTIC RESPONSE DECREASED",
    ),
    # Calidad del producto o del dispositivo
    "producto_o_dispositivo": (
        "PRODUCT QUALITY ISSUE",
        "DEVICE ISSUE",
    ),
    # Exposición o reporte sin evento
    "exposicion_sin_evento": (
        "NO ADVERSE EVENT",
        "EXPOSURE DURING PREGNANCY",
        "MATERNAL EXPOSURE DURING PREGNANCY",
    ),
}

ALL_NON_CLINICAL: frozenset[str] = frozenset(
    t for terms in NON_CLINICAL_TERMS.values() for t in terms
)


def is_non_clinical(term: str) -> bool:
    return term.strip().upper() in ALL_NON_CLINICAL
