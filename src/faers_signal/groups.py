"""Clases de drogas predefinidas (nombres genéricos tal como los indexa openFDA).

La composición de cada clase es una DECISIÓN analítica y cambia los
resultados: ver docs/DECISIONS.md.
"""

DRUG_GROUPS: dict[str, list[str]] = {
    # Los cinco anti-TNF aprobados por la FDA.
    "tnf_inhibitors": [
        "infliximab",
        "adalimumab",
        "etanercept",
        "certolizumab pegol",
        "golimumab",
    ],
    # AINEs sistémicos de uso frecuente, no selectivos y COX-2 selectivos.
    # Se EXCLUYE la aspirina: en FAERS domina su uso antiagregante a dosis
    # baja, con un perfil de sangrado propio.
    "nsaids": [
        "ibuprofen",
        "naproxen",
        "diclofenac",
        "ketoprofen",
        "indomethacin",
        "piroxicam",
        "meloxicam",
        "celecoxib",
        "ketorolac",
        "etodolac",
        "nabumetone",
        "sulindac",
    ],
}


def resolve_drugs(name: str) -> list[str]:
    """'nsaids' -> lista de la clase; cualquier otro nombre -> [nombre].
    Varias drogas separadas por coma también valen: 'ibuprofen,naproxen'."""
    key = name.strip().lower()
    if key in DRUG_GROUPS:
        return list(DRUG_GROUPS[key])
    return [d.strip() for d in name.split(",") if d.strip()]
