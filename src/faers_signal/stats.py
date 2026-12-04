"""Estadísticas de desproporcionalidad sobre una tabla 2x2.

Cada función devuelve un `Estimate` con el valor puntual y su intervalo del
95 % (de confianza para PRR y ROR; de credibilidad para el IC).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction

from .table import Table2x2

Z_975 = 1.959963984540054  # cuantil 0,975 de la normal estándar


@dataclass(frozen=True)
class Estimate:
    value: float
    lower: float
    upper: float


# --------------------------------------------------------------------------
# PRR
# --------------------------------------------------------------------------

def prr(t: Table2x2) -> Estimate:
    """Proportional Reporting Ratio = (a/(a+b)) / (c/(c+d)).

    IC95 por la aproximación normal sobre log(PRR) (Evans et al. 2001):
        SE = sqrt(1/a - 1/(a+b) + 1/c - 1/(c+d))
    Con a = 0 el PRR vale 0 y el intervalo no está definido (NaN).
    """
    value = (t.a / (t.a + t.b)) / (t.c / (t.c + t.d))
    if t.a == 0:
        return Estimate(value, math.nan, math.nan)
    se = math.sqrt(1 / t.a - 1 / (t.a + t.b) + 1 / t.c - 1 / (t.c + t.d))
    log_v = math.log(value)
    return Estimate(value, math.exp(log_v - Z_975 * se), math.exp(log_v + Z_975 * se))


def prr_exact(t: Table2x2) -> Fraction:
    """PRR en aritmética racional exacta (para verificación cruzada)."""
    return Fraction(t.a, t.a + t.b) / Fraction(t.c, t.c + t.d)


# --------------------------------------------------------------------------
# ROR
# --------------------------------------------------------------------------

def ror(t: Table2x2) -> Estimate:
    """Reporting Odds Ratio = (a*d) / (b*c).

    IC95 de Woolf sobre log(ROR):  SE = sqrt(1/a + 1/b + 1/c + 1/d).
    Con a = 0 el ROR vale 0 y el intervalo no está definido (NaN).
    """
    value = (t.a * t.d) / (t.b * t.c)
    if t.a == 0:
        return Estimate(value, math.nan, math.nan)
    se = math.sqrt(1 / t.a + 1 / t.b + 1 / t.c + 1 / t.d)
    log_v = math.log(value)
    return Estimate(value, math.exp(log_v - Z_975 * se), math.exp(log_v + Z_975 * se))


def ror_exact(t: Table2x2) -> Fraction:
    """ROR en aritmética racional exacta."""
    return Fraction(t.a * t.d, t.b * t.c)


# --------------------------------------------------------------------------
# Chi-cuadrado
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class ChiSquare:
    """Chi-cuadrado de Pearson con 1 grado de libertad.

    No tiene intervalo de confianza (no es un estimador de un efecto, es un
    estadístico de contraste): se reporta junto a su valor p.
    """

    value: float
    p_value: float
    yates: bool


def chi_square(t: Table2x2, yates: bool = True) -> ChiSquare:
    """Chi-cuadrado de la tabla 2x2, por defecto con corrección de Yates.

        chi2 = N (|ad - bc| - N/2)^2 / ((a+b)(c+d)(a+c)(b+d))     (Yates)
        chi2 = N (ad - bc)^2       / ((a+b)(c+d)(a+c)(b+d))       (sin corrección)

    El criterio de Evans (chi2 >= 4) se definió con la corrección de Yates.
    Si |ad - bc| < N/2 la corrección se trunca en 0 (convención habitual,
    la misma que usa scipy.stats.chi2_contingency).
    """
    from scipy.stats import chi2 as chi2_dist

    n = t.n
    diff = abs(t.a * t.d - t.b * t.c)
    if yates:
        diff = max(diff - n / 2, 0.0)
    denom = (t.a + t.b) * (t.c + t.d) * (t.a + t.c) * (t.b + t.d)
    value = n * diff**2 / denom
    return ChiSquare(value=value, p_value=float(chi2_dist.sf(value, df=1)), yates=yates)


# --------------------------------------------------------------------------
# IC (Information Component, BCPNN)
# --------------------------------------------------------------------------

SHRINKAGE = 0.5  # pseudo-conteo sumado a observado y esperado (Norén et al. 2013)


def information_component(t: Table2x2) -> Estimate:
    """Information Component con shrinkage.

        IC = log2((O + 1/2) / (E + 1/2)),   O = a,   E = (a+b)(a+c)/N

    El 1/2 sumado arriba y abajo "encoge" el IC hacia 0 cuando hay pocos
    reportes: con O y E chicos domina el 1/2 y la razón tiende a 1.

    Intervalo de credibilidad del 95 %: la razón observado/esperado tiene
    posterior Gamma(forma = O + 1/2, tasa = E + 1/2); IC025 e IC975 son el
    log2 de sus cuantiles 0,025 y 0,975 (Norén et al. 2013, Stat Methods
    Med Res 22:57-69). El criterio de señal es IC025 > 0.
    """
    from scipy.stats import gamma

    o, e = t.a, t.expected_a
    shape, rate = o + SHRINKAGE, e + SHRINKAGE
    value = math.log2(shape / rate)
    lower = math.log2(gamma.ppf(0.025, shape, scale=1 / rate))
    upper = math.log2(gamma.ppf(0.975, shape, scale=1 / rate))
    return Estimate(value, lower, upper)


def information_component_raw(t: Table2x2) -> float:
    """IC sin shrinkage: log2(O/E). Solo como referencia (no definido con a=0)."""
    return math.log2(t.a / t.expected_a)
