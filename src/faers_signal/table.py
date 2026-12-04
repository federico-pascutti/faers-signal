"""Tabla de contingencia 2x2 droga-evento y sus validaciones.

                    evento     otro evento
    droga             a            b
    otra droga        c            d

N = a + b + c + d. Cada celda cuenta REPORTES (no pacientes ni exposiciones).
"""

from __future__ import annotations

from dataclasses import dataclass


class InvalidTableError(ValueError):
    """La tabla 2x2 es inconsistente o no permite calcular las estadísticas."""


@dataclass(frozen=True)
class Table2x2:
    a: int
    b: int
    c: int
    d: int

    def __post_init__(self) -> None:
        for name in ("a", "b", "c", "d"):
            value = getattr(self, name)
            # bool es subclase de int: lo excluimos explícitamente.
            if isinstance(value, bool) or not isinstance(value, int):
                raise InvalidTableError(
                    f"La celda {name} tiene que ser un entero, recibí {value!r}"
                )
            if value < 0:
                raise InvalidTableError(
                    f"La celda {name} es negativa ({value}): un conteo de reportes no puede serlo"
                )
        # b = 0 o c = 0 hacen dividir por cero en el ROR (b*c en el
        # denominador) y, con c = 0, también en el PRR (c/(c+d) = 0).
        if self.b == 0:
            raise InvalidTableError(
                "La celda b es 0 (ningún reporte de la droga con otro evento): "
                "el ROR = ad/bc no está definido (división por cero)"
            )
        if self.c == 0:
            raise InvalidTableError(
                "La celda c es 0 (ningún reporte del evento con otra droga): "
                "el PRR y el ROR no están definidos (división por cero)"
            )
        # d = 0 deja el ROR en 0 y su intervalo (1/d) indefinido. En FAERS
        # real d es del orden de millones; d = 0 delata un error de consulta.
        if self.d == 0:
            raise InvalidTableError(
                "La celda d es 0: el intervalo del ROR no está definido (1/d); "
                "probablemente la consulta de conteos está mal"
            )

    @classmethod
    def from_marginals(
        cls, a: int, n_drug: int, n_event: int, n_total: int
    ) -> "Table2x2":
        """Arma la tabla a partir de los conteos que devuelve la API.

        a        reportes con la droga y el evento
        n_drug   reportes con la droga          (= a + b)
        n_event  reportes con el evento         (= a + c)
        n_total  reportes totales en la base    (= N)
        """
        for name, value in (
            ("a", a), ("n_drug", n_drug), ("n_event", n_event), ("n_total", n_total)
        ):
            if isinstance(value, bool) or not isinstance(value, int):
                raise InvalidTableError(f"{name} tiene que ser un entero, recibí {value!r}")
            if value < 0:
                raise InvalidTableError(f"{name} es negativo ({value})")
        if a > n_drug:
            raise InvalidTableError(
                f"a ({a}) es mayor que a+b ({n_drug}): hay más reportes con droga y "
                "evento que reportes con la droga, la tabla es inconsistente"
            )
        if a > n_event:
            raise InvalidTableError(
                f"a ({a}) es mayor que a+c ({n_event}): hay más reportes con droga y "
                "evento que reportes con el evento, la tabla es inconsistente"
            )
        if n_drug + n_event - a > n_total:
            raise InvalidTableError(
                f"Los reportes con la droga o el evento ({n_drug + n_event - a}) "
                f"superan el total N ({n_total}): la tabla es inconsistente"
            )
        b = n_drug - a
        c = n_event - a
        d = n_total - a - b - c
        return cls(a, b, c, d)

    @property
    def n(self) -> int:
        return self.a + self.b + self.c + self.d

    @property
    def expected_a(self) -> float:
        """Conteo esperado de `a` bajo independencia: (a+b)(a+c)/N."""
        return (self.a + self.b) * (self.a + self.c) / self.n

    def swap_rows(self) -> "Table2x2":
        """Intercambia la fila droga con la fila 'otra droga'."""
        return Table2x2(self.c, self.d, self.a, self.b)
