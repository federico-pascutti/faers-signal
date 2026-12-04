"""Grupos de términos de evento, cargados desde data/event_groups.toml.

La lógica no sabe nada de tuberculosis ni de hemorragias: los grupos son
datos. Para agregar uno, editar el TOML.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from functools import cache
from importlib.resources import files


@dataclass(frozen=True)
class EventGroup:
    name: str
    description: str
    terms: tuple[str, ...]
    excluded: tuple[str, ...] = ()


@cache
def load_event_groups() -> dict[str, EventGroup]:
    raw = tomllib.loads(files("faers_signal").joinpath("data/event_groups.toml").read_text("utf-8"))
    groups = {}
    for name, spec in raw.items():
        terms = tuple(t.upper() for t in spec["terms"])
        if len(set(terms)) != len(terms):
            raise ValueError(f"El grupo {name} tiene términos repetidos")
        excluded = tuple(t.upper() for t in spec.get("excluded", []))
        if set(terms) & set(excluded):
            raise ValueError(f"El grupo {name} incluye y excluye el mismo término")
        groups[name] = EventGroup(name, spec.get("description", ""), terms, excluded)
    return groups


def resolve_event(name: str) -> tuple[str, tuple[str, ...]]:
    """'tuberculosis' -> ('tuberculosis', (15 PTs)); un PT suelto -> (PT, (PT,))."""
    key = name.strip().lower()
    groups = load_event_groups()
    if key in groups:
        return key, groups[key].terms
    term = name.strip().upper()
    return term, (term,)
