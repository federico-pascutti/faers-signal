"""Sensibilidad del PRR a la composición de una clase de drogas.

Pregunta que responde: ¿la "señal de la clase" es de la clase, o la arrastra
uno de sus miembros? Calcula el PRR de la clase completa y el de cada droga
por separado, con el mismo evento y el mismo rol, y resume el rango.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from .signals import SignalResult, analyze
from .table import InvalidTableError


@dataclass(frozen=True)
class ClassSensitivity:
    class_result: SignalResult
    members: tuple[SignalResult, ...]
    # Miembros que no entran en el rango, con el motivo. Nunca se descartan
    # en silencio: aparecen en todas las salidas.
    excluded: tuple[tuple[str, str], ...] = field(default=())

    @property
    def _in_range(self) -> list[SignalResult]:
        return [m for m in self.members if m.table.a > 0]

    @property
    def prr_min(self) -> SignalResult:
        return min(self._in_range, key=lambda m: m.prr.value)

    @property
    def prr_max(self) -> SignalResult:
        return max(self._in_range, key=lambda m: m.prr.value)

    @property
    def ratio(self) -> float:
        """Cociente PRR máximo / PRR mínimo entre los miembros."""
        return self.prr_max.prr.value / self.prr_min.prr.value


def summarize(
    class_result: SignalResult,
    members: Iterable[SignalResult],
    excluded: Iterable[tuple[str, str]] = (),
) -> ClassSensitivity:
    """Arma el resumen a partir de resultados ya calculados (sin red)."""
    members = tuple(members)
    excluded = list(excluded)
    # Con a = 0 el PRR vale 0 y el cociente máx/mín sería infinito: el miembro
    # se reporta, pero queda fuera del rango, con el motivo explícito.
    for m in members:
        if m.table.a == 0:
            excluded.append((m.drug, "a = 0: ningún reporte con este evento; PRR = 0, fuera del rango"))
    if sum(m.table.a > 0 for m in members) < 2:
        raise ValueError("Hacen falta al menos dos miembros con a > 0 para medir un rango")
    return ClassSensitivity(class_result, members, tuple(excluded))


def class_sensitivity(
    client,
    drugs: Iterable[str],
    event_terms: Iterable[str],
    *,
    class_label: str = "clase",
    event_label: str | None = None,
    drug_role: str = "any",
) -> ClassSensitivity:
    """PRR de la clase completa y de cada droga, con el mismo evento y rol.

    `client` es un OpenFDAClient (o cualquier objeto con
    `.table(drugs, terms, drug_role=...)`).
    """
    drugs = list(drugs)
    terms = tuple(t.upper() for t in event_terms)
    label = event_label or (terms[0] if len(terms) == 1 else "+".join(terms))
    if len(drugs) < 2:
        raise ValueError("Una clase necesita al menos dos drogas")

    def run(d, name):
        return analyze(client.table(d, terms, drug_role=drug_role), name, label, drug_role, terms)

    class_result = run(drugs, class_label)
    members, excluded = [], []
    for d in drugs:
        try:
            members.append(run(d, d))
        except InvalidTableError as exc:
            excluded.append((d, f"tabla no calculable: {exc}"))
    return summarize(class_result, members, excluded)
