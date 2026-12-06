"""Trimestres de FAERS: '2012Q4', rangos y la transición LAERS/FAERS.

Hasta 2012Q3 los archivos vienen de Legacy AERS (LAERS, basado en ISR/CASE).
Desde 2012Q4, de FAERS (basado en PRIMARYID/CASEID/CASEVERSION). LAERS se
apagó el 2012-08-27; el primer extracto de FAERS (2012Q4) cubre del
2012-08-28 al 2012-12-31 (README.doc del zip de 2012Q4).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

FIRST_QUARTER = "2004Q1"  # primer extracto ASCII publicado
FIRST_FAERS = "2012Q4"
FIRST_DELETED_LIST = "2019Q1"  # FAQ 44: "As of 2019 Quarter one there is a new text file..."

_RE = re.compile(r"^\s*(\d{4})\s*[qQ]\s*([1-4])\s*$")


class QuarterError(ValueError):
    """Un trimestre o un rango de trimestres mal escrito."""


@dataclass(frozen=True, order=True)
class Quarter:
    year: int
    q: int

    @classmethod
    def parse(cls, text: "str | Quarter") -> "Quarter":
        if isinstance(text, Quarter):
            return text
        m = _RE.match(str(text))
        if not m:
            raise QuarterError(f"Trimestre inválido: {text!r}. Formato esperado: 2012Q4")
        return cls(int(m.group(1)), int(m.group(2)))

    def __str__(self) -> str:
        return f"{self.year}Q{self.q}"

    @classmethod
    def from_index(cls, index: int) -> "Quarter":
        """Inversa de `index`."""
        return cls(index // 4, index % 4 + 1)

    @property
    def index(self) -> int:
        """Entero creciente (año*4 + trimestre): sirve para ordenar en SQL."""
        return self.year * 4 + self.q - 1

    @property
    def source(self) -> str:
        """'laers' hasta 2012Q3, 'faers' desde 2012Q4."""
        return "faers" if self >= Quarter.parse(FIRST_FAERS) else "laers"

    @property
    def yyqq(self) -> str:
        """Sufijo de los nombres de archivo: DEMO12Q4 -> '12Q4'."""
        return f"{self.year % 100:02d}Q{self.q}"

    @property
    def first_day(self) -> date:
        return date(self.year, 3 * self.q - 2, 1)

    @property
    def last_day(self) -> date:
        month = 3 * self.q
        nxt = date(self.year + (month == 12), month % 12 + 1, 1)
        return date.fromordinal(nxt.toordinal() - 1)

    def next(self) -> "Quarter":
        return Quarter(self.year + (self.q == 4), self.q % 4 + 1)


def quarter_range(start: "str | Quarter", end: "str | Quarter") -> list[Quarter]:
    """Todos los trimestres entre start y end, ambos incluidos."""
    a, b = Quarter.parse(start), Quarter.parse(end)
    if a > b:
        raise QuarterError(f"Rango vacío: {a} es posterior a {b}")
    if a < Quarter.parse(FIRST_QUARTER):
        raise QuarterError(f"No hay extractos ASCII anteriores a {FIRST_QUARTER} (pediste {a})")
    out, q = [], a
    while q <= b:
        out.append(q)
        q = q.next()
    return out
