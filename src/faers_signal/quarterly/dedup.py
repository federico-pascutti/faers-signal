"""Reglas de deduplicación de casos, declarables.

Los archivos trimestrales NO son acumulativos: cada extracto trae lo que
entró en ese trimestre, y un caso con seguimientos aparece en varios
trimestres, una vez por versión. Cada paper elige una regla distinta, así
que la regla es un parámetro (`dedup_rule`):

none
    Sin deduplicar. Cada fila de DEMO de cada trimestre es una unidad:
    la unidad de conteo es el REPORTE (versión), no el caso.

fda  (por defecto)
    Una unidad por caso: la versión con mayor CASEVERSION; si empatan, la
    de mayor FDA_DT; si empatan, la de mayor PRIMARYID. Es la regla que
    recomienda la FDA para FAERS (FAQ 1: "the latest version of a case
    represents the most current information").
    Último desempate: el trimestre más reciente. Cubre la misma versión
    publicada en dos extractos (FAQ 29: "The latest record will contain
    the most complete information").

    LAERS (hasta 2012Q3) no tiene CASEVERSION: la columna queda en NULL y
    la regla se reduce a mayor FDA_DT y, si empatan, mayor ISR (que en LAERS
    hace de PRIMARYID). Es la convención habitual para LAERS (cada ISR es
    una versión del CASE y "the latest ISR represented the most current
    information", FAQ 1), aplicada sin más supuestos.

latest_primaryid
    Una unidad por caso: el mayor PRIMARYID (ISR en LAERS) y, si empatan,
    el trimestre más reciente. Lo usan algunos estudios en lugar de
    CASEVERSION.

LAERS y FAERS: ¿el mismo número es el mismo caso?
    La documentación de la FDA (ASC_NTS, tabla G) mapea el CAMPO CASE de
    LAERS al campo CASEID de FAERS, y la FAQ 7 dice que los datos de LAERS
    se transfirieron a FAERS. Pero en ningún documento se afirma que un caso
    de LAERS conserve su número como CASEID en FAERS (ver docs/DECISIONS.md). Por
    eso es una opción, `merge_laers_faers`, apagada por defecto.

    Evidencia empírica a favor (no documental), en los zips de 2012Q3 y
    2012Q4: 13.021 CASE de LAERS reaparecen como CASEID en 2012Q4, y en las
    muestras revisadas coinciden edad, sexo y fecha de evento. En contra de
    darlo por sentado: 4.732 ISR de 2012Q3 también coinciden con algún
    CASEID de 2012Q4, así que las dos numeraciones se superponen.

      False  CASE de LAERS y CASEID de FAERS son espacios de números
             distintos: el caso 3000 de LAERS y el 3000 de FAERS son dos
             casos.
      True   el mismo número es el mismo caso; gana la versión de FAERS
             (las de LAERS no tienen CASEVERSION y se ordenan después).

Casos eliminados (`deleted_cases`)
    Desde 2019Q1 cada zip trae una lista de CASEID eliminados por la FDA o
    por el fabricante (FAQ 44). Se excluyen después de deduplicar:

      range_end        listas publicadas hasta el último trimestre del rango
                       (lo que tenía a mano quien analizó ese período)
      all_downloaded   todas las listas ingeridas, de cualquier trimestre
      ignore           no se excluye nada

    Son CASEID de FAERS: sin `merge_laers_faers` no se aplican a casos de
    LAERS (un número de LAERS que coincide es otro caso).
"""

from __future__ import annotations

DEDUP_RULES = ("none", "fda", "latest_primaryid")
DELETED_MODES = ("range_end", "all_downloaded", "ignore")

_NUM = "TRY_CAST({} AS HUGEINT)"


def case_key_sql(merge_laers_faers: bool) -> str:
    """Clave de caso. Sin CASEID, cada fila es su propio caso (se informa)."""
    laers = "caseid" if merge_laers_faers else "'L' || caseid"
    return (
        "CASE WHEN caseid IS NULL OR trim(caseid) = '' THEN 'R' || quarter || ':' || primaryid "
        f"WHEN source = 'laers' THEN {laers} ELSE caseid END"
    )


def order_sql(rule: str, merge_laers_faers: bool) -> str:
    """ORDER BY de la ventana: la fila 1 de cada caso es la que queda."""
    faers_first = ["(source = 'faers') DESC"] if merge_laers_faers else []
    if rule == "fda":
        keys = [
            f"{_NUM.format('caseversion')} DESC NULLS LAST",
            f"{_NUM.format('fda_dt')} DESC NULLS LAST",
            f"{_NUM.format('primaryid')} DESC NULLS LAST",
        ]
    elif rule == "latest_primaryid":
        keys = [f"{_NUM.format('primaryid')} DESC NULLS LAST"]
    else:
        raise ValueError(f"Regla sin orden: {rule}")
    return ", ".join(faers_first + keys + ["primaryid DESC", "qidx DESC"])


def deduplicate(con, rule: str, merge_laers_faers: bool = False,
                source: str = "demo", target: str = "units") -> dict:
    """Crea la tabla `target` (una fila por unidad) a partir de `source`.

    Devuelve conteos para el reporte: filas de entrada, unidades, casos sin
    CASEID y casos cuyo desempate llegó hasta el trimestre (misma versión,
    misma FDA_DT, mismo PRIMARYID en dos extractos).
    """
    if rule not in DEDUP_RULES:
        raise ValueError(f"dedup_rule desconocida: {rule!r}. Opciones: {', '.join(DEDUP_RULES)}")
    key = case_key_sql(merge_laers_faers)
    if rule == "none":
        con.execute(f"CREATE OR REPLACE TEMP TABLE {target} AS SELECT *, {key} AS case_key FROM {source}")
        ties = 0
    else:
        order = order_sql(rule, merge_laers_faers)
        con.execute(f"""
            CREATE OR REPLACE TEMP TABLE _ranked AS
            SELECT *, {key} AS case_key,
                   row_number() OVER (PARTITION BY {key} ORDER BY {order}) AS _rn
            FROM {source}
        """)
        con.execute(f"CREATE OR REPLACE TEMP TABLE {target} AS SELECT * EXCLUDE (_rn) FROM _ranked WHERE _rn = 1")
        tie_cols = {"fda": ["caseversion", "fda_dt", "primaryid"], "latest_primaryid": ["primaryid"]}[rule]
        same = " AND ".join(f"a.{c} IS NOT DISTINCT FROM b.{c}" for c in tie_cols)
        ties = con.execute(f"""
            SELECT count(*) FROM _ranked a JOIN _ranked b
              ON a.case_key = b.case_key AND a._rn = 1 AND b._rn = 2 AND a.source = b.source AND {same}
        """).fetchall()[0][0]
        con.execute("DROP TABLE _ranked")
    rows_in = con.execute(f"SELECT count(*) FROM {source}").fetchall()[0][0]
    units, no_caseid = con.execute(
        f"SELECT count(*), count(*) FILTER (WHERE case_key LIKE 'R%') FROM {target}").fetchall()[0]
    return {"rule": rule, "merge_laers_faers": merge_laers_faers, "rows_in": rows_in,
            "units": units, "without_caseid": no_caseid, "ties_resolved_by_quarter": ties}


def remove_deleted(con, deleted: str = "deleted", target: str = "units") -> int:
    """Saca de `target` los casos listados en la tabla `deleted` (columna caseid)."""
    before = con.execute(f"SELECT count(*) FROM {target}").fetchall()[0][0]
    con.execute(f"DELETE FROM {target} WHERE case_key IN (SELECT DISTINCT trim(caseid) FROM {deleted})")
    after = con.execute(f"SELECT count(*) FROM {target}").fetchall()[0][0]
    return before - after
