"""Criterios de señal y análisis completo de un par droga-evento."""

from __future__ import annotations

import math
from dataclasses import dataclass

from .stats import ChiSquare, Estimate, chi_square, information_component, prr, ror
from .table import Table2x2


@dataclass(frozen=True)
class SignalResult:
    drug: str
    event: str
    table: Table2x2
    prr: Estimate
    ror: Estimate
    chi2: ChiSquare
    ic: Estimate
    drug_role: str = "any"
    event_terms: tuple[str, ...] = ()
    non_clinical: bool = False

    @property
    def evans(self) -> bool:
        """Evans et al. 2001: PRR >= 2 Y chi2 (Yates) >= 4 Y a >= 3."""
        return self.prr.value >= 2 and self.chi2.value >= 4 and self.table.a >= 3

    @property
    def ror_signal(self) -> bool:
        """a >= 3 Y límite inferior del IC95 del ROR > 1."""
        return self.table.a >= 3 and not math.isnan(self.ror.lower) and self.ror.lower > 1

    @property
    def ic_signal(self) -> bool:
        """IC025 > 0."""
        return self.ic.lower > 0

    def as_row(self) -> dict[str, object]:
        """Una fila plana para el CSV."""
        t = self.table
        return {
            "drug": self.drug,
            "event": self.event,
            "event_terms": ";".join(self.event_terms or (self.event,)),
            "drug_role": self.drug_role,
            "non_clinical": self.non_clinical,
            "a": t.a,
            "b": t.b,
            "c": t.c,
            "d": t.d,
            "N": t.n,
            "expected_a": round(t.expected_a, 4),
            "PRR": self.prr.value,
            "PRR_lower95": self.prr.lower,
            "PRR_upper95": self.prr.upper,
            "ROR": self.ror.value,
            "ROR_lower95": self.ror.lower,
            "ROR_upper95": self.ror.upper,
            "chi2_yates": self.chi2.value,
            "chi2_p": self.chi2.p_value,
            "IC": self.ic.value,
            "IC025": self.ic.lower,
            "IC975": self.ic.upper,
            "signal_evans": self.evans,
            "signal_ror": self.ror_signal,
            "signal_ic": self.ic_signal,
        }


def analyze(
    table: Table2x2,
    drug: str = "",
    event: str = "",
    drug_role: str = "any",
    event_terms: tuple[str, ...] = (),
    non_clinical: bool = False,
) -> SignalResult:
    return SignalResult(
        non_clinical=non_clinical,
        drug_role=drug_role,
        event_terms=tuple(event_terms),
        drug=drug,
        event=event,
        table=table,
        prr=prr(table),
        ror=ror(table),
        chi2=chi_square(table, yates=True),
        ic=information_component(table),
    )
