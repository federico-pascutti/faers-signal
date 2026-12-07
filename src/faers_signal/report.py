"""Salidas: CSV (una fila por par) y reporte Markdown legible."""

from __future__ import annotations

import csv
import math
from datetime import date
from pathlib import Path
from typing import Sequence

from .signals import SignalResult

DISCLAIMER = (
    "> **La desproporcionalidad NO es causalidad.** Un PRR alto significa que el "
    "evento se reportó más veces de lo esperado, no que la droga lo cause. FAERS "
    "tiene sesgo de reporte, sesgo de notoriedad, duplicados, y no tiene "
    "denominador de exposición."
)


def write_csv(results: Sequence[SignalResult], path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not results:
        raise ValueError("No hay resultados para escribir")
    rows = [r.as_row() for r in results]
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return path


def _f(x: float, nd: int = 2) -> str:
    return "—" if math.isnan(x) else f"{x:.{nd}f}"


def _ci(est) -> str:
    return f"{_f(est.value)} ({_f(est.lower)}–{_f(est.upper)})"


def _p(p: float) -> str:
    # chi2.sf subdesborda a 0.0 con chi2 enormes (habitual con millones de reportes)
    return "< 1e-300" if p == 0 else f"= {p:.2g}"


def _yes(flag: bool) -> str:
    return "**sí**" if flag else "no"


def format_pair(r: SignalResult) -> str:
    t = r.table
    return "\n".join(
        [
            f"## {r.drug} — {r.event}",
            "",
            "|               | evento | otro evento |",
            "|---------------|-------:|------------:|",
            f"| **droga**     | a = {t.a:,} | b = {t.b:,} |",
            f"| **otra droga**| c = {t.c:,} | d = {t.d:,} |",
            "",
            f"N = {t.n:,} · esperado(a) = {t.expected_a:,.1f} · "
            f"rol de la droga: {r.drug_role}",
            *(
                ["", f"Grupo de eventos ({len(r.event_terms)} PT): " + ", ".join(r.event_terms)]
                if len(r.event_terms) > 1 else []
            ),
            "",
            "| Estadística | Valor (IC 95 %) |",
            "|---|---|",
            f"| PRR | {_ci(r.prr)} |",
            f"| ROR | {_ci(r.ror)} |",
            f"| χ² (Yates) | {_f(r.chi2.value)} (p {_p(r.chi2.p_value)}) |",
            f"| IC | {_ci(r.ic)} |",
            "",
            "| Criterio | ¿Señal? |",
            "|---|---|",
            f"| Evans (PRR ≥ 2, χ² ≥ 4, a ≥ 3) | {_yes(r.evans)} |",
            f"| ROR (a ≥ 3, IC95 inferior > 1) | {_yes(r.ror_signal)} |",
            f"| IC (IC025 > 0) | {_yes(r.ic_signal)} |",
        ]
    )


def write_markdown(
    results: Sequence[SignalResult],
    path: str | Path,
    skipped: Sequence[tuple[str, str, str]] = (),
    source_note: str = "",
    excluded_non_clinical: Sequence[tuple[str, int]] = (),
) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not results and not skipped:
        raise ValueError("No hay resultados para escribir")
    flagged = [r.event for r in results if r.non_clinical]
    parts = [
        "# Reporte de desproporcionalidad — FAERS (openFDA)",
        "",
        DISCLAIMER,
        "",
        f"Generado: {date.today().isoformat()}." + (f" {source_note}" if source_note else ""),
        "",
        "## Resumen",
        "",
        "| Droga | Evento | a | PRR | ROR | IC025 | Evans | ROR | IC |",
        "|---|---|--:|--:|--:|--:|:-:|:-:|:-:|",
    ]
    for r in results:
        parts.append(
            f"| {r.drug} | {r.event} | {r.table.a:,} | {_f(r.prr.value)} | "
            f"{_f(r.ror.value)} | {_f(r.ic.lower)} | {_yes(r.evans)} | "
            f"{_yes(r.ror_signal)} | {_yes(r.ic_signal)} |"
        )
    for r in results:
        parts += ["", format_pair(r)]
    if flagged:
        parts += [
            "",
            "## Términos no clínicos incluidos",
            "",
            "Estos pares se analizaron, pero el término no describe un evento "
            "adverso clínico (columna `non_clinical` del CSV): "
            + ", ".join(flagged) + ".",
        ]
    if excluded_non_clinical:
        parts += [
            "",
            "## Términos no clínicos excluidos del ranking",
            "",
            "Aparecieron entre los más reportados pero no se analizaron por no ser "
            "eventos adversos clínicos (lista en `nonclinical.py`; usar "
            "`--include-non-clinical` para incluirlos):",
            "",
        ]
        parts += [f"- {term} ({count:,} reportes)" for term, count in excluded_non_clinical]
    if skipped:
        parts += ["", "## Pares no calculables", ""]
        parts += [f"- {d} — {e}: {why}" for d, e, why in skipped]
    path.write_text("\n".join(parts) + "\n", encoding="utf-8")
    return path


# --------------------------------------------------------------------------
# Sensibilidad de clase
# --------------------------------------------------------------------------

def write_class_csv(s, path: str | Path) -> Path:
    """Una fila para la clase completa y una por miembro (columna `scope`).
    Los miembros excluidos del rango llevan el motivo en `range_note`."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    reasons = dict(s.excluded)
    for m in s.below_floor:
        reasons[m.drug] = (f"a = {m.table.a} < piso de {s.min_cases}: entra al cociente "
                           "con todos los miembros, no al del piso")
    rows = [{"scope": "class", "range_note": "", **s.class_result.as_row()}]
    for m in s.members:
        rows.append({"scope": "member", "range_note": reasons.get(m.drug, ""), **m.as_row()})
    for drug, why in s.excluded:
        if drug not in {m.drug for m in s.members}:
            rows.append({"scope": "member", "range_note": why, "drug": drug})
    fields = list(rows[0])
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    return path


def format_class(s) -> str:
    c = s.class_result
    lines = [
        f"## Sensibilidad de clase — {c.drug} + {c.event}",
        "",
        f"Rol de la droga: {c.drug_role}"
        + (f" · Grupo de eventos ({len(c.event_terms)} PT): {', '.join(c.event_terms)}"
           if len(c.event_terms) > 1 else ""),
        "",
        "| Droga | a | a+b | PRR (IC 95 %) | IC025 | Evans | ROR | IC |",
        "|---|--:|--:|---|--:|:-:|:-:|:-:|",
    ]
    for r, bold in [(c, True)] + [(m, False) for m in sorted(s.members, key=lambda m: -m.prr.value)]:
        name = f"**{r.drug} (clase completa)**" if bold else r.drug
        lines.append(
            f"| {name} | {r.table.a:,} | {r.table.a + r.table.b:,} | {_ci(r.prr)} | "
            f"{_f(r.ic.lower)} | {_yes(r.evans)} | {_yes(r.ror_signal)} | {_yes(r.ic_signal)} |"
        )
    lo, hi = s.prr_min_all, s.prr_max_all
    lines += [""]
    if s.has_floor_range:
        lines.append(
            f"**Rango entre miembros con al menos {s.min_cases} casos:** PRR mínimo "
            f"{_f(s.prr_min.prr.value)} ({s.prr_min.drug}), máximo {_f(s.prr_max.prr.value)} "
            f"({s.prr_max.drug}); cociente máx/mín = **{_f(s.ratio)}**."
        )
    else:
        lines.append(f"**Rango con piso de {s.min_cases} casos:** no calculable, menos de "
                     "dos miembros llegan al piso.")
    lines += [
        "",
        f"Rango con todos los miembros con a > 0: PRR mínimo {_f(lo.prr.value)} ({lo.drug}), "
        f"máximo {_f(hi.prr.value)} ({hi.drug}); cociente máx/mín = {_f(s.ratio_all)}.",
    ]
    if s.below_floor:
        lines += ["", f"Por debajo del piso de {s.min_cases} casos (se muestran, pero no entran "
                  "al cociente del piso):"]
        lines += [f"- {m.drug}: a = {m.table.a}, PRR {_ci(m.prr)}" for m in s.below_floor]
    if s.excluded:
        lines += ["", "Fuera del rango:"]
        lines += [f"- {d}: {why}" for d, why in s.excluded]
    return "\n".join(lines)


def write_class_markdown(s, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "\n".join([
        "# Sensibilidad del PRR a la composición de la clase — FAERS (openFDA)",
        "",
        DISCLAIMER,
        "",
        f"Generado: {date.today().isoformat()}.",
        "",
        "Si el cociente máx/mín es grande, \"la señal de la clase\" depende de qué "
        "drogas se incluyan: puede estar arrastrada por uno o dos miembros. "
        f"El cociente principal usa solo miembros con al menos {s.min_cases} casos; "
        "el piso es una elección del proyecto, no un estándar.",
        "",
        format_class(s),
    ])
    path.write_text(text + "\n", encoding="utf-8")
    return path


def write_ranking_csv(ranking: Sequence[dict], path: str | Path) -> Path:
    """El ranking top-N completo tal como lo devolvió la API, con la bandera
    `non_clinical` y si el término se analizó (`included`)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=["rank", "term", "count", "non_clinical", "included"])
        writer.writeheader()
        writer.writerows(ranking)
    return path


# --------------------------------------------------------------------------
# Estudio sobre archivos trimestrales
# --------------------------------------------------------------------------

def _detail(d: dict | None) -> str:
    if not d:
        return ""
    keep = {k: v for k, v in d.items() if k not in ("quarters", "factors", "rule", "merge_laers_faers")}
    return "; ".join(f"{k}={v}" for k, v in keep.items())


def format_study(res) -> str:
    """Reporte Markdown de un StudyResult (quarterly/study.py)."""
    cfg = res.config
    rec = res.provenance or {}
    lines = [
        f"## {cfg.label or '+'.join(cfg.drug_names)} — {'+'.join(cfg.event_pts)}",
        "",
        f"Archivos trimestrales ASCII de FAERS, {cfg.quarters[0]}–{cfg.quarters[1]} · "
        f"deduplicación: {cfg.dedup_rule} · eliminados: {cfg.deleted_cases} · "
        f"roles: {', '.join(cfg.roles)} · comparador: "
        + ("todo FAERS" if cfg.comparator == "all" else ", ".join(cfg.comparator)),
        "",
        "| Paso | Unidades | Excluidas | Detalle |",
        "|---|--:|--:|---|",
    ]
    lines += [f"| {s['step']} | {s['units']:,} | {s['excluded']:,} | {_detail(s.get('detail'))} |"
              for s in res.flow]
    lines.append("")
    for w in res.details.get("warnings", []):
        lines += [f"> **Aviso:** {w}", ""]
    if res.signal is not None:
        lines.append(format_pair(res.signal))
    else:
        lines += [
            "|               | evento | otro evento |",
            "|---------------|-------:|------------:|",
            f"| **droga**     | a = {res.a:,} | b = {res.b:,} |",
            f"| **otra droga**| c = {res.c:,} | d = {res.d:,} |",
            "",
            f"Las métricas no se pueden calcular: {res.table_error}",
        ]
    if rec:
        lines += ["", f"Hash de los datos de entrada: `{rec['data']['data_sha256'][:16]}…` · "
                      f"hash de la configuración: `{rec['config_sha256'][:16]}…`"]
    return "\n".join(lines)


def write_study_markdown(res, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    parts = ["# Estudio sobre los archivos trimestrales de FAERS", "", DISCLAIMER, "",
             f"Generado: {date.today().isoformat()}.", "", format_study(res)]
    path.write_text("\n".join(parts) + "\n", encoding="utf-8")
    return path


def write_study_csv(res, path: str | Path) -> Path:
    from .quarterly.study import metrics_row

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    row = metrics_row(res)
    row["data_sha256"] = res.provenance["data"]["data_sha256"] if res.provenance else None
    row["config_sha256"] = res.provenance["config_sha256"] if res.provenance else None
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(row))
        writer.writeheader()
        writer.writerow(row)
    return path
