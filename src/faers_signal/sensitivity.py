"""Sensibilidad del PRR a la composición de una clase de drogas.

Pregunta que responde: ¿la "señal de la clase" es de la clase, o la arrastra
uno de sus miembros? Calcula el PRR de la clase completa y el de cada droga
por separado, con el mismo evento y el mismo rol, y resume el rango.

El rango se informa dos veces:
  - con todos los miembros que tienen a > 0 (`ratio_all`), y
  - solo con los que tienen al menos `min_cases` casos (`ratio`, el titular).
Un miembro con 6 casos tiene un PRR con un intervalo enorme; si define el
mínimo, el cociente mide ruido más que composición. El piso por defecto (30)
es una elección del proyecto, sin respaldo bibliográfico: ver docs/DECISIONS.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from .signals import SignalResult, analyze
from .table import InvalidTableError

DEFAULT_MIN_CASES = 30


@dataclass(frozen=True)
class ClassSensitivity:
    class_result: SignalResult
    members: tuple[SignalResult, ...]
    # Miembros que no entran en el rango, con el motivo. Nunca se descartan
    # en silencio: aparecen en todas las salidas.
    excluded: tuple[tuple[str, str], ...] = field(default=())

    # Piso de casos (a) para entrar al rango "titular". Los de abajo se
    # reportan igual, en `below_floor` y en todas las salidas.
    min_cases: int = DEFAULT_MIN_CASES

    def _members_with(self, floor: int) -> list[SignalResult]:
        return [m for m in self.members if m.table.a >= max(1, floor)]

    def _extremes(self, floor: int) -> tuple[SignalResult, SignalResult] | None:
        ms = self._members_with(floor)
        if len(ms) < 2:
            return None
        key = lambda m: m.prr.value  # noqa: E731
        return min(ms, key=key), max(ms, key=key)

    # -- con todos los miembros con a > 0 ---------------------------------

    @property
    def prr_min_all(self) -> SignalResult:
        return self._extremes(1)[0]

    @property
    def prr_max_all(self) -> SignalResult:
        return self._extremes(1)[1]

    @property
    def ratio_all(self) -> float:
        """Cociente PRR máximo / mínimo entre todos los miembros con a > 0."""
        lo, hi = self._extremes(1)
        return hi.prr.value / lo.prr.value

    # -- solo con los miembros con a >= min_cases (titular) ----------------

    @property
    def below_floor(self) -> list[SignalResult]:
        return [m for m in self.members if 0 < m.table.a < self.min_cases]

    @property
    def has_floor_range(self) -> bool:
        return self._extremes(self.min_cases) is not None

    @property
    def prr_min(self) -> SignalResult | None:
        e = self._extremes(self.min_cases)
        return e and e[0]

    @property
    def prr_max(self) -> SignalResult | None:
        e = self._extremes(self.min_cases)
        return e and e[1]

    @property
    def ratio(self) -> float | None:
        """Cociente máx/mín solo entre miembros con a >= min_cases. None si
        menos de dos miembros llegan al piso."""
        e = self._extremes(self.min_cases)
        return e[1].prr.value / e[0].prr.value if e else None


def summarize(
    class_result: SignalResult,
    members: Iterable[SignalResult],
    excluded: Iterable[tuple[str, str]] = (),
    min_cases: int = DEFAULT_MIN_CASES,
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
    if min_cases < 1:
        raise ValueError("min_cases tiene que ser al menos 1")
    return ClassSensitivity(class_result, members, tuple(excluded), min_cases)


def class_sensitivity(
    client,
    drugs: Iterable[str],
    event_terms: Iterable[str],
    *,
    class_label: str = "clase",
    event_label: str | None = None,
    drug_role: str = "any",
    min_cases: int = DEFAULT_MIN_CASES,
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
    return summarize(class_result, members, excluded, min_cases)
