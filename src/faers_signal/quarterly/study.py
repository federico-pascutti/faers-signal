"""Estudio sobre los archivos trimestrales: configuración declarable y tabla 2x2.

Todo lo que decide el analista va en un `StudyConfig` (que se carga desde
TOML) y queda guardado junto al resultado. El cálculo sigue siempre estos
pasos, y cada uno informa cuántas unidades entran y cuántas salen:

1. DEMO de los trimestres de `quarters` (los archivos que se cargan).
2. Deduplicación (`dedup_rule`, `merge_laers_faers`; ver dedup.py).
3. Casos eliminados (`deleted_cases`).
4. Período por fecha (`date_field`, `period`), salvo `date_field="quarter"`,
   donde el período es directamente el de los archivos cargados. Las
   fechas se leen de la versión que eligió la deduplicación:
   - `fda_dt`: cuándo recibió la FDA ESA versión (equivale a `receiptdate`
     de openFDA cuando la versión elegida es la última que existe);
   - `init_fda_dt`: cuándo recibió la FDA la PRIMERA versión del caso
     (equivale a `receivedate` de openFDA). No existe en LAERS: allí cuenta
     como fecha faltante;
   - `event_dt`: fecha del evento adverso.
5. Filtros opcionales: país, tipo de reportante, sexo, edad.
6. Clasificación de cada unidad en la tabla 2x2.

Unidad de conteo: el CASO si hay deduplicación; el REPORTE (cada versión de
cada trimestre) con `dedup_rule="none"`.

Droga (`drug_names`, `drug_match`, `drug_fields`, `include_combinations`)
    Cada fila de DRUG se compara por su nombre normalizado (mayúsculas,
    espacios colapsados, sin puntos finales). Por defecto
    (`drug_fields="prod_ai_then_drugname"`) se usa PROD_AI cuando no está
    vacío y DRUGNAME si no. PROD_AI existe desde 2014Q3: antes, solo hay
    DRUGNAME (marca validada o texto libre). Las combinaciones de PROD_AI
    vienen separadas por '\\' ("NAPROXEN\\ESOMEPRAZOLE MAGNESIUM") y alcanza
    con que coincida un componente; con `include_combinations=false` una
    fila de combinación no cuenta. Con `drug_fields="both"` se prueba
    contra PROD_AI y contra DRUGNAME: hace falta si `drug_names` trae
    marcas, porque una marca casi nunca está en PROD_AI.
    `drug_match="exact"`: el nombre normalizado tiene que ser igual a uno de
    la lista. `"contains"`: alcanza con que lo contenga como subcadena.

Rol (`roles`)
    La droga cuenta como expuesta solo si la MISMA fila que coincide en
    nombre tiene un ROLE_COD de `roles` (PS, SS, C, I; DN existe desde
    2024Q4). Un caso donde la droga aparece solo en un rol excluido va a la
    fila "otra droga" (`excluded_role_cases="comparator"`, por defecto) o
    se excluye de la tabla (`"exclude"`).

Comparador
    `comparator="all"`: todo el resto de la base. Una lista de drogas: solo
    los casos con alguna de esas drogas (mismas reglas de nombre, roles
    `comparator_roles`, por defecto los mismos `roles`); los demás quedan
    fuera de la tabla y se cuentan. Un caso con la droga y con un comparador
    va a la fila de la droga.

Evento (`event_pts`)
    Lista de Preferred Terms de MedDRA; el caso tiene el evento si alguna
    fila de REAC coincide (mayúsculas y espacios normalizados: LAERS trae
    los PT en mayúsculas y FAERS en "Sentence case", FAQ 7).
"""

from __future__ import annotations

import hashlib
import math
import re
import tomllib
from dataclasses import asdict, dataclass, field, fields, replace
from datetime import date
from importlib.resources import files
from pathlib import Path

from ..signals import SignalResult, analyze
from ..table import InvalidTableError, Table2x2
from .dedup import DEDUP_RULES, DELETED_MODES, case_key_sql, deduplicate, remove_deleted
from .ingest import MissingDataError, PARQUET, load_report, quarter_dir, table_path
from .quarters import FIRST_DELETED_LIST, Quarter, quarter_range

ROLES = ("PS", "SS", "C", "I", "DN")
DATE_FIELDS = ("quarter", "fda_dt", "init_fda_dt", "event_dt")
DRUG_MATCHES = ("exact", "contains")
DRUG_FIELDS = ("prod_ai_then_drugname", "both")
EXCLUDED_ROLE_CASES = ("comparator", "exclude")
COUNTRY_FIELDS = ("occr_country", "reporter_country")
# Años por unidad de AGE_COD (ASC_NTS, sección D)
AGE_FACTORS = {"YR": 1.0, "DEC": 10.0, "MON": 1 / 12, "WK": 7 / 365.25, "DY": 1 / 365.25, "HR": 1 / 8766}


LAERS_COUNTRY_MAP = "data/laers_countries.toml"


def laers_country_map() -> tuple[dict[str, str], dict]:
    """Tabla versionada nombre de país de LAERS -> código ISO 3166-1 alfa-2.

    Devuelve el diccionario (claves en mayúsculas, sin espacios al borde) y
    sus metadatos: archivo, versión y sha256 de los bytes.
    """
    raw = files("faers_signal").joinpath(LAERS_COUNTRY_MAP).read_bytes()
    data = tomllib.loads(raw.decode("utf-8"))
    names = {k.strip().upper(): v.strip().upper() for k, v in data["names"].items()}
    return names, {"table": f"faers_signal/{LAERS_COUNTRY_MAP}", "version": data["version"],
                   "sha256": hashlib.sha256(raw).hexdigest(), "names": len(names)}


def late_publication_estimate(con, key_sql: str, first: Quarter, last: Quarter, source: str = "demo") -> dict:
    """Casos recibidos en `last` que la FDA podría publicar recién en el extracto siguiente.

    FAQ 2 de la FDA: un caso que se está actualizando cuando se prepara el
    extracto sale en el siguiente. Se estima solo con los trimestres
    cargados: para cada trimestre Q de `first` a `last` - 1, entre los casos
    de FAERS con INIT_FDA_DT en Q, cuántos aparecen por primera vez en Q
    ("a tiempo") y cuántos en Q+1 ("tarde"). Con esa proporción se proyecta
    cuántos de los casos recibidos en `last` saldrán tarde:

        estimado = a_tiempo(last) * tarde / a_tiempo   (sumados sobre los Q previos)

    Subestima: no cuenta los que salen dos o más extractos después. Es un
    conteo de casos de todo FAERS, antes de filtros y de clasificar droga y
    evento; no es una estimación por celda.
    """
    digits = "regexp_replace(coalesce(init_fda_dt, ''), '[^0-9]', '', 'g')"
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE _first_seen AS
        SELECT {key_sql} AS k, min(qidx) AS first_q,
               min(year(try_strptime({digits}, '%Y%m%d')) * 4 + quarter(try_strptime({digits}, '%Y%m%d')) - 1) AS init_q
        FROM {source}
        WHERE source = 'faers' AND length({digits}) = 8 AND try_strptime({digits}, '%Y%m%d') IS NOT NULL
        GROUP BY 1
    """)
    on_time, late, last_on_time = con.execute(f"""
        SELECT count(*) FILTER (WHERE init_q BETWEEN {first.index} AND {last.index - 1} AND first_q = init_q),
               count(*) FILTER (WHERE init_q BETWEEN {first.index} AND {last.index - 1} AND first_q = init_q + 1),
               count(*) FILTER (WHERE init_q = {last.index} AND first_q = init_q)
        FROM _first_seen
    """).fetchall()[0]
    con.execute("DROP TABLE _first_seen")
    out = {"reference_quarters": f"{first}–{Quarter.from_index(last.index - 1)}" if last.index > first.index else None,
           "on_time": on_time, "late_next_quarter": late, "received_in_last_quarter": last_on_time,
           "late_fraction": None, "estimated_missing_cases": None}
    if on_time:
        out["late_fraction"] = late / (on_time + late)
        out["estimated_missing_cases"] = round(last_on_time * late / on_time)
    return out


class StudyConfigError(ValueError):
    """La configuración del estudio es inválida o ambigua."""


# --------------------------------------------------------------------------
# Normalización (la misma en Python y en SQL)
# --------------------------------------------------------------------------

def normalize_name(s: str) -> str:
    s = re.sub(r"\s+", " ", s).upper().strip()
    return re.sub(r"[. ]+$", "", s)


def normalize_pt(s: str) -> str:
    return re.sub(r"\s+", " ", s).upper().strip()


def _sql_name(col: str) -> str:
    return f"regexp_replace(upper(trim(regexp_replace({col}, '\\s+', ' ', 'g'))), '[. ]+$', '')"


def _sql_pt(col: str) -> str:
    return f"upper(trim(regexp_replace({col}, '\\s+', ' ', 'g')))"


def _sql_code(col: str) -> str:
    return f"NULLIF(upper(trim({col})), '')"


# --------------------------------------------------------------------------
# Configuración
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Filters:
    country: tuple[str, ...] | None = None
    country_field: str = "occr_country"
    reporter: tuple[str, ...] | None = None
    sex: tuple[str, ...] | None = None
    age_years: tuple[float, float] | None = None


@dataclass(frozen=True)
class StudyConfig:
    quarters: tuple[str, str]
    event_pts: tuple[str, ...]
    drug_names: tuple[str, ...]
    roles: tuple[str, ...]
    dedup_rule: str = "fda"
    deleted_cases: str | None = None  # None: "ignore" con dedup none, "range_end" si no
    merge_laers_faers: bool = False
    date_field: str = "quarter"
    period: tuple[str, str] | None = None
    drug_match: str = "exact"
    drug_fields: str = "prod_ai_then_drugname"
    include_combinations: bool = True
    comparator: str | tuple[str, ...] = "all"
    comparator_roles: tuple[str, ...] | None = None
    excluded_role_cases: str = "comparator"
    filters: Filters = field(default_factory=Filters)
    label: str = ""

    # --- construcción -----------------------------------------------------

    @classmethod
    def from_dict(cls, data: dict) -> "StudyConfig":
        data = dict(data)
        known = {f.name for f in fields(cls)}
        unknown = set(data) - known
        if unknown:
            raise StudyConfigError(f"Claves desconocidas en la configuración: {sorted(unknown)}. "
                                   f"Válidas: {sorted(known)}")
        filt = data.pop("filters", None) or {}
        fknown = {f.name for f in fields(Filters)}
        if set(filt) - fknown:
            raise StudyConfigError(f"Filtros desconocidos: {sorted(set(filt) - fknown)}. Válidos: {sorted(fknown)}")
        filt = {k: (tuple(v) if isinstance(v, list) else v) for k, v in filt.items()}
        for k in ("quarters", "event_pts", "drug_names", "roles", "period", "comparator_roles"):
            if isinstance(data.get(k), list):
                data[k] = tuple(data[k])
        if isinstance(data.get("comparator"), list):
            data["comparator"] = tuple(data["comparator"])
        for k in ("quarters", "event_pts", "drug_names", "roles"):
            if k not in data:
                raise StudyConfigError(f"Falta '{k}' en la configuración")
        return cls(**data, filters=Filters(**filt)).resolved()

    @classmethod
    def from_toml(cls, path: str | Path) -> "StudyConfig":
        with Path(path).open("rb") as fh:
            return cls.from_dict(tomllib.load(fh))

    def to_dict(self) -> dict:
        """Forma canónica (resuelta y normalizada), la que se guarda y se hashea."""
        d = asdict(self.resolved())
        return _jsonable(d)

    # --- validación y valores por defecto ----------------------------------

    def resolved(self) -> "StudyConfig":
        def choice(name, value, options):
            if value not in options:
                raise StudyConfigError(f"{name}={value!r} inválido. Opciones: {', '.join(options)}")

        if len(self.quarters) != 2:
            raise StudyConfigError("quarters tiene que ser [desde, hasta], por ejemplo [\"2014Q3\", \"2023Q4\"]")
        qs = quarter_range(*self.quarters)
        choice("dedup_rule", self.dedup_rule, DEDUP_RULES)
        choice("date_field", self.date_field, DATE_FIELDS)
        choice("drug_match", self.drug_match, DRUG_MATCHES)
        choice("drug_fields", self.drug_fields, DRUG_FIELDS)
        choice("excluded_role_cases", self.excluded_role_cases, EXCLUDED_ROLE_CASES)
        choice("filters.country_field", self.filters.country_field, COUNTRY_FIELDS)
        deleted = self.deleted_cases or ("ignore" if self.dedup_rule == "none" else "range_end")
        choice("deleted_cases", deleted, DELETED_MODES)

        def names(name, values, norm):
            if isinstance(values, str):
                raise StudyConfigError(f"{name} tiene que ser una lista, no un texto")
            out = tuple(sorted({norm(v) for v in values if norm(v)}))
            if not out:
                raise StudyConfigError(f"{name} está vacío")
            return out

        def roles(name, values):
            out = names(name, values, lambda s: s.strip().upper())
            bad = [r for r in out if r not in ROLES]
            if bad:
                raise StudyConfigError(f"{name}: roles desconocidos {bad}. Válidos: {', '.join(ROLES)}")
            return out

        comparator = self.comparator
        if comparator != "all":
            if isinstance(comparator, str):
                raise StudyConfigError('comparator es "all" o una lista de drogas')
            comparator = names("comparator", comparator, normalize_name)
        main_roles = roles("roles", self.roles)
        comp_roles = roles("comparator_roles", self.comparator_roles) if self.comparator_roles else main_roles

        if self.date_field == "quarter":
            if self.period is not None:
                raise StudyConfigError(
                    'Con date_field="quarter" el período son los trimestres cargados: no pases period, '
                    'o elegí date_field="fda_dt", "init_fda_dt" o "event_dt"')
            period = None
        else:
            raw = self.period or (qs[0].first_day.isoformat(), qs[-1].last_day.isoformat())
            if len(raw) != 2:
                raise StudyConfigError("period tiene que ser [desde, hasta]")
            period = tuple(_parse_day(p).isoformat() for p in raw)
            if period[0] > period[1]:
                raise StudyConfigError(f"period vacío: {period[0]} > {period[1]}")

        f = self.filters
        age = None
        if f.age_years is not None:
            if len(f.age_years) != 2 or not all(isinstance(x, (int, float)) for x in f.age_years):
                raise StudyConfigError("filters.age_years tiene que ser [mínimo, máximo] en años")
            age = (float(f.age_years[0]), float(f.age_years[1]))
        filters = Filters(
            country=names("filters.country", f.country, lambda s: s.strip().upper()) if f.country else None,
            country_field=f.country_field,
            reporter=names("filters.reporter", f.reporter, lambda s: s.strip().upper()) if f.reporter else None,
            sex=names("filters.sex", f.sex, lambda s: s.strip().upper()) if f.sex else None,
            age_years=age,
        )
        return replace(
            self,
            quarters=(str(qs[0]), str(qs[-1])),
            event_pts=names("event_pts", self.event_pts, normalize_pt),
            drug_names=names("drug_names", self.drug_names, normalize_name),
            roles=main_roles,
            deleted_cases=deleted,
            period=period,
            comparator=comparator,
            comparator_roles=comp_roles,
            filters=filters,
            label=self.label.strip(),
        )

    @property
    def quarter_list(self) -> list[Quarter]:
        return quarter_range(*self.quarters)


def _parse_day(text: str) -> date:
    digits = re.sub(r"[^0-9]", "", str(text))
    if len(digits) != 8:
        raise StudyConfigError(f"Fecha inválida en period: {text!r} (usá 2019-01-31 o 20190131)")
    try:
        return date(int(digits[:4]), int(digits[4:6]), int(digits[6:]))
    except ValueError as exc:
        raise StudyConfigError(f"Fecha inválida en period: {text!r}") from exc


def _jsonable(x):
    if isinstance(x, dict):
        return {k: _jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_jsonable(v) for v in x]
    return x


# --------------------------------------------------------------------------
# Resultado
# --------------------------------------------------------------------------

@dataclass
class StudyResult:
    config: StudyConfig
    a: int
    b: int
    c: int
    d: int
    flow: list[dict]
    details: dict
    inputs: list[dict]
    table: Table2x2 | None = None
    signal: SignalResult | None = None
    table_error: str | None = None
    provenance: dict | None = None

    @property
    def counts(self) -> dict[str, int]:
        return {"a": self.a, "b": self.b, "c": self.c, "d": self.d, "N": self.a + self.b + self.c + self.d}


# --------------------------------------------------------------------------
# Cálculo
# --------------------------------------------------------------------------

def _paths(data_dir: Path, quarters: list[Quarter], table: str) -> list[str]:
    return [str(table_path(data_dir, q, table)) for q in quarters]


def _sql_list(values) -> str:
    return "[" + ", ".join("'" + str(v).replace("'", "''") + "'" for v in values) + "]"


def _require_ingested(data_dir: Path, quarters: list[Quarter], why: str) -> list[dict]:
    reports, missing = [], []
    for q in quarters:
        r = load_report(data_dir, q)
        (missing.append(q) if r is None else reports.append(r))
    if missing:
        qs = ", ".join(str(q) for q in missing)
        raise MissingDataError(
            f"Faltan trimestres {why}: {qs}. Bajalos e ingerilos con:\n"
            f"  faers-signal quarterly-download --from {missing[0]} --to {missing[-1]}\n"
            f"  faers-signal quarterly-ingest --from {missing[0]} --to {missing[-1]}")
    return reports


def _deletion_quarters(data_dir: Path, cfg: StudyConfig) -> list[Quarter]:
    if cfg.deleted_cases == "ignore":
        return []
    if cfg.deleted_cases == "all_downloaded":
        base = Path(data_dir) / PARQUET
        found = sorted(Quarter.parse(p.name) for p in base.iterdir() if (p / "deleted.parquet").exists()) \
            if base.exists() else []
        return found
    end = Quarter.parse(cfg.quarters[1])
    first = Quarter.parse(FIRST_DELETED_LIST)
    return quarter_range(first, end) if end >= first else []


def _count(con, sql: str) -> int:
    return con.execute(sql).fetchall()[0][0]


def _step(flow: list, con, name: str, before: int, detail: dict | None = None) -> int:
    after = _count(con, "SELECT count(*) FROM units")
    flow.append({"step": name, "units": after, "excluded": before - after, **({"detail": detail} if detail else {})})
    return after


def compute_counts(data_dir: str | Path, cfg: StudyConfig) -> StudyResult:
    """Corre el estudio y devuelve a, b, c, d con el detalle de cada paso."""
    import duckdb

    data_dir = Path(data_dir)
    cfg = cfg.resolved()
    quarters = cfg.quarter_list
    reports = _require_ingested(data_dir, quarters, "del rango del estudio")
    del_quarters = _deletion_quarters(data_dir, cfg)
    del_reports = _require_ingested(
        data_dir, [q for q in del_quarters if q not in quarters],
        f"para las listas de casos eliminados (deleted_cases={cfg.deleted_cases})")
    all_reports = {r["quarter"]: r for r in reports + del_reports}
    inputs = [{"quarter": q, "zip": r["zip"], "zip_sha256": r["zip_sha256"],
               "parser_version": r["parser_version"], "role": "datos" if Quarter.parse(q) in quarters else "eliminados"}
              for q, r in sorted(all_reports.items())]

    con = duckdb.connect()
    flow: list[dict] = []
    details: dict = {
        "ingest_rejected_rows": {r["quarter"]: sum(t["rejected"] for t in r["tables"].values())
                                 for r in reports if any(t["rejected"] for t in r["tables"].values())},
    }

    # 1. DEMO
    con.execute(f"""
        CREATE TEMP TABLE demo AS
        SELECT quarter, qidx, source, primaryid, caseid, caseversion, fda_dt, init_fda_dt, event_dt,
               sex, age, age_cod, occp_cod, reporter_country, occr_country
        FROM read_parquet({_sql_list(_paths(data_dir, quarters, 'demo'))}, union_by_name=true)
    """)
    rows_in = _count(con, "SELECT count(*) FROM demo")

    # 1b. País del notificador de LAERS: nombre completo -> código ISO. El
    # valor original queda en reporter_country_original; los nombres sin
    # equivalencia conservan el nombre (un filtro por código los deja afuera)
    # y se informan.
    con.execute("ALTER TABLE demo ADD COLUMN reporter_country_original VARCHAR")
    con.execute("UPDATE demo SET reporter_country_original = reporter_country")
    laers_rows = _count(con, "SELECT count(*) FROM demo WHERE source = 'laers'")
    if laers_rows:
        cmap, cmeta = laers_country_map()
        con.execute("CREATE TEMP TABLE country_map (name VARCHAR, code VARCHAR)")
        con.executemany("INSERT INTO country_map VALUES (?, ?)", sorted(cmap.items()))
        con.execute("""
            UPDATE demo SET reporter_country = m.code FROM country_map m
            WHERE demo.source = 'laers' AND upper(trim(demo.reporter_country_original)) = m.name
        """)
        has_name = "source = 'laers' AND NULLIF(trim(reporter_country_original), '') IS NOT NULL"
        unmapped = con.execute(f"""
            SELECT trim(reporter_country_original), count(*) FROM demo
            WHERE {has_name} AND upper(trim(reporter_country_original)) NOT IN (SELECT name FROM country_map)
            GROUP BY 1 ORDER BY 2 DESC, 1
        """).fetchall()
        with_name = _count(con, f"SELECT count(*) FROM demo WHERE {has_name}")
        details["laers_country_map"] = {
            **cmeta, "laers_demo_rows": laers_rows, "rows_without_country": laers_rows - with_name,
            "rows_mapped": with_name - sum(c for _, c in unmapped),
            "unmapped": {name: c for name, c in unmapped},
        }
    flow.append({"step": "demo", "units": rows_in, "excluded": 0,
                 "detail": {"quarters": [str(q) for q in quarters]}})

    # 2. Deduplicación
    dd = deduplicate(con, cfg.dedup_rule, cfg.merge_laers_faers)
    details["dedup"] = dd
    n = _step(flow, con, f"dedup:{cfg.dedup_rule}", rows_in, dd)

    # 3. Eliminados
    if del_quarters:
        lists = [q for q in del_quarters if (quarter_dir(data_dir, q) / "deleted.parquet").exists()]
        if lists:
            con.execute(f"CREATE TEMP TABLE deleted AS SELECT quarter, caseid "
                        f"FROM read_parquet({_sql_list(_paths(data_dir, lists, 'deleted'))})")
        else:
            con.execute("CREATE TEMP TABLE deleted (quarter VARCHAR, caseid VARCHAR)")
        removed = remove_deleted(con)
        n = _step(flow, con, f"deleted:{cfg.deleted_cases}", n, {
            "lists": [str(q) for q in lists], "removed": removed,
            "quarters_without_list": [str(q) for q in del_quarters if q not in lists]})
    else:
        flow.append({"step": f"deleted:{cfg.deleted_cases}", "units": n, "excluded": 0,
                     "detail": {"lists": []}})

    # 4. Período
    if cfg.date_field != "quarter":
        col = cfg.date_field
        digits = f"regexp_replace(coalesce({col}, ''), '[^0-9]', '', 'g')"
        con.execute(f"""
            CREATE OR REPLACE TEMP TABLE units AS
            SELECT *,
              CASE WHEN {digits} = '' THEN 'missing'
                   WHEN length({digits}) IN (4, 6, 8) AND try_strptime(
                        CASE length({digits}) WHEN 8 THEN {digits} WHEN 6 THEN {digits} || '01'
                             ELSE {digits} || '0101' END, '%Y%m%d') IS NOT NULL
                     THEN CASE WHEN length({digits}) = 8 THEN 'full' ELSE 'partial' END
                   ELSE 'invalid' END AS _date_status,
              TRY_CAST(CASE length({digits}) WHEN 8 THEN {digits} WHEN 6 THEN {digits} || '01'
                            WHEN 4 THEN {digits} || '0101' END AS INTEGER) AS _date
            FROM units
        """)
        lo, hi = (int(p.replace("-", "")) for p in cfg.period)
        stats = dict(con.execute("SELECT _date_status, count(*) FROM units GROUP BY 1").fetchall())
        out_of_period = _count(con, f"SELECT count(*) FROM units WHERE _date_status IN ('full', 'partial') "
                                    f"AND NOT (_date BETWEEN {lo} AND {hi})")
        con.execute(f"DELETE FROM units WHERE _date_status NOT IN ('full', 'partial') "
                    f"OR NOT (_date BETWEEN {lo} AND {hi})")
        partial_kept = _count(con, "SELECT count(*) FROM units WHERE _date_status = 'partial'")
        detail = {"field": col, "period": list(cfg.period), "missing": stats.get("missing", 0),
                  "invalid": stats.get("invalid", 0), "out_of_period": out_of_period,
                  "partial_dates_kept": partial_kept,
                  "partial_rule": "YYYYMM -> día 1; YYYY -> 1 de enero"}
        details["date"] = detail
        n = _step(flow, con, f"period:{col}", n, detail)

        # Aviso: con la fecha de primera recepción, si el rango cargado termina
        # en el último trimestre del período, faltan los casos de ese trimestre
        # que la FDA publique en el extracto siguiente (FAQ 2). No se carga nada más.
        end_q = Quarter(int(cfg.period[1][:4]), (int(cfg.period[1][5:7]) - 1) // 3 + 1)
        if col == "init_fda_dt" and quarters[-1] <= end_q:
            est = late_publication_estimate(con, case_key_sql(cfg.merge_laers_faers), quarters[0], quarters[-1])
            details["late_publication"] = est
            msg = (f'date_field="init_fda_dt" y el último trimestre cargado ({quarters[-1]}) es el último del '
                   f"período: pueden faltar casos recibidos en {quarters[-1]} que la FDA publique recién en el "
                   f"extracto siguiente (FAQ 2 de la FDA). Para incluirlos, cargá también "
                   f"{quarters[-1].next()}.")
            if est["estimated_missing_cases"] is not None:
                msg += (f" Estimación con los trimestres cargados ({est['reference_quarters']}): "
                        f"{est['late_fraction']:.2%} de los casos salió un trimestre tarde; "
                        f"~{est['estimated_missing_cases']:,} casos de todo FAERS, antes de filtros "
                        f"(subestima: no cuenta los que salen dos o más trimestres después).")
            else:
                msg += " No se puede estimar cuántos: hace falta más de un trimestre cargado."
            details.setdefault("warnings", []).append(msg)

    # 5. Filtros
    f = cfg.filters
    filter_specs = []
    if f.country:
        filter_specs.append(("country", _sql_code(f.country_field), f"IN (SELECT unnest({_sql_list(f.country)}))",
                             {"field": f.country_field, "values": list(f.country)}))
    if f.reporter:
        filter_specs.append(("reporter", _sql_code("occp_cod"), f"IN (SELECT unnest({_sql_list(f.reporter)}))",
                             {"field": "occp_cod", "values": list(f.reporter)}))
    if f.sex:
        filter_specs.append(("sex", _sql_code("sex"), f"IN (SELECT unnest({_sql_list(f.sex)}))",
                             {"field": "sex", "values": list(f.sex)}))
    if f.age_years:
        factor = "CASE " + " ".join(f"WHEN {_sql_code('age_cod')} = '{k}' THEN {v!r}"
                                    for k, v in AGE_FACTORS.items()) + " END"
        years = f"(TRY_CAST(age AS DOUBLE) * {factor})"
        lo_a, hi_a = f.age_years
        filter_specs.append(("age", years, f"BETWEEN {lo_a!r} AND {hi_a!r}",
                             {"field": "age, age_cod", "years": [lo_a, hi_a],
                              "factors": AGE_FACTORS}))
    for name, expr, cond, meta in filter_specs:
        missing = _count(con, f"SELECT count(*) FROM units WHERE {expr} IS NULL")
        out = _count(con, f"SELECT count(*) FROM units WHERE {expr} IS NOT NULL AND NOT ({expr} {cond})")
        con.execute(f"DELETE FROM units WHERE {expr} IS NULL OR NOT ({expr} {cond})")
        n = _step(flow, con, f"filter:{name}", n, {**meta, "missing": missing, "out": out})

    # 6. Droga, comparador y evento
    con.execute(f"""
        CREATE TEMP TABLE udrug AS
        SELECT d.quarter, d.primaryid, {_sql_code('d.role_cod')} AS role,
               {_sql_name('d.drugname')} AS dn, d.prod_ai AS ai
        FROM read_parquet({_sql_list(_paths(data_dir, quarters, 'drug'))}, union_by_name=true) d
        JOIN units u ON u.quarter = d.quarter AND u.primaryid = d.primaryid
    """)
    has_ai = "(ai IS NOT NULL AND trim(ai) <> '')"
    combo_filter = "" if cfg.include_combinations else "AND NOT contains(ai, '\\')"
    dn_cond = f"NOT {has_ai}" if cfg.drug_fields == "prod_ai_then_drugname" else "true"
    con.execute(f"""
        CREATE TEMP TABLE cand AS
        SELECT quarter, primaryid, role, 'prod_ai' AS field, {_sql_name('comp')} AS name
        FROM (SELECT quarter, primaryid, role, unnest(string_split(ai, '\\')) AS comp
              FROM udrug WHERE {has_ai} {combo_filter})
        UNION ALL
        SELECT quarter, primaryid, role, 'drugname' AS field, dn AS name
        FROM udrug WHERE {dn_cond} AND dn IS NOT NULL AND dn <> ''
    """)
    match = "c.name = t.name" if cfg.drug_match == "exact" else "contains(c.name, t.name)"
    con.execute(f"CREATE TEMP TABLE tnames AS SELECT unnest({_sql_list(cfg.drug_names)}) AS name")
    con.execute(f"""
        CREATE TEMP TABLE tmatch AS
        SELECT DISTINCT c.quarter, c.primaryid, c.role, c.field FROM cand c JOIN tnames t ON {match}
    """)
    roles = _sql_list(cfg.roles)
    con.execute(f"""
        CREATE TEMP TABLE target AS
        SELECT quarter, primaryid,
               bool_or(list_contains({roles}, role)) AS exposed,
               bool_or(list_contains({roles}, role) AND field = 'prod_ai') AS via_ai,
               bool_or(list_contains({roles}, role) AND field = 'drugname') AS via_dn
        FROM tmatch GROUP BY ALL
    """)
    if cfg.comparator == "all":
        con.execute("CREATE TEMP TABLE comp AS SELECT quarter, primaryid FROM units WHERE false")
    else:
        con.execute(f"CREATE TEMP TABLE cnames AS SELECT unnest({_sql_list(cfg.comparator)}) AS name")
        con.execute(f"""
            CREATE TEMP TABLE comp AS
            SELECT DISTINCT c.quarter, c.primaryid FROM cand c JOIN cnames t ON {match}
            WHERE list_contains({_sql_list(cfg.comparator_roles)}, c.role)
        """)
    con.execute(f"CREATE TEMP TABLE epts AS SELECT unnest({_sql_list(cfg.event_pts)}) AS pt")
    con.execute(f"""
        CREATE TEMP TABLE uevent AS
        SELECT DISTINCT r.quarter, r.primaryid
        FROM read_parquet({_sql_list(_paths(data_dir, quarters, 'reac'))}, union_by_name=true) r
        JOIN units u ON u.quarter = r.quarter AND u.primaryid = r.primaryid
        WHERE {_sql_pt('r.pt')} IN (SELECT pt FROM epts)
    """)
    excl = cfg.excluded_role_cases == "exclude"
    comp_all = cfg.comparator == "all"
    con.execute(f"""
        CREATE TEMP TABLE cls AS
        SELECT u.quarter, u.primaryid,
          CASE WHEN coalesce(t.exposed, false) THEN 'drug'
               WHEN t.primaryid IS NOT NULL AND {excl} THEN 'excluded_role'
               WHEN {comp_all} OR c.primaryid IS NOT NULL THEN 'other'
               ELSE 'no_comparator' END AS row,
          e.primaryid IS NOT NULL AS event,
          coalesce(t.via_ai, false) AS via_ai, coalesce(t.via_dn, false) AS via_dn
        FROM units u
        LEFT JOIN target t ON t.quarter = u.quarter AND t.primaryid = u.primaryid
        LEFT JOIN comp c ON c.quarter = u.quarter AND c.primaryid = u.primaryid
        LEFT JOIN uevent e ON e.quarter = u.quarter AND e.primaryid = u.primaryid
    """)
    cells = dict(((r, e), k) for r, e, k in con.execute("SELECT row, event, count(*) FROM cls GROUP BY ALL").fetchall())
    a, b = cells.get(("drug", True), 0), cells.get(("drug", False), 0)
    c, d = cells.get(("other", True), 0), cells.get(("other", False), 0)
    excluded_role = cells.get(("excluded_role", True), 0) + cells.get(("excluded_role", False), 0)
    no_comp = cells.get(("no_comparator", True), 0) + cells.get(("no_comparator", False), 0)
    flow.append({"step": "table", "units": a + b + c + d, "excluded": excluded_role + no_comp,
                 "detail": {"excluded_role_cases": excluded_role, "without_comparator": no_comp}})

    details["drug_match"] = dict(zip(
        ("units_via_prod_ai_only", "units_via_drugname_only", "units_via_both"),
        con.execute("""SELECT count(*) FILTER (WHERE via_ai AND NOT via_dn),
                              count(*) FILTER (WHERE via_dn AND NOT via_ai),
                              count(*) FILTER (WHERE via_ai AND via_dn)
                       FROM cls WHERE row = 'drug'""").fetchall()[0]))
    details["target_only_in_excluded_roles"] = _count(
        con, "SELECT count(*) FROM target WHERE NOT exposed")
    details["units_without_drug_rows"] = _count(
        con, "SELECT count(*) FROM units u WHERE NOT EXISTS (SELECT 1 FROM udrug d WHERE d.quarter = u.quarter AND d.primaryid = u.primaryid)")
    details["units_without_reac_rows"] = _count(con, f"""
        SELECT count(*) FROM units u ANTI JOIN read_parquet({_sql_list(_paths(data_dir, quarters, 'reac'))}, union_by_name=true) r
        ON r.quarter = u.quarter AND r.primaryid = u.primaryid""")
    con.close()
    return StudyResult(config=cfg, a=a, b=b, c=c, d=d, flow=flow, details=details, inputs=inputs)


def compute_table(data_dir: str | Path, cfg: StudyConfig) -> StudyResult:
    """compute_counts + Table2x2 + las métricas del repo (PRR, ROR, χ², IC).

    Adjunta en `provenance` el registro de trazabilidad (provenance.py).
    Si la tabla no permite calcular las métricas (por ejemplo b = 0), el
    resultado trae igual los conteos y el motivo en `table_error`.
    """
    from .provenance import build_record

    res = compute_counts(data_dir, cfg)
    cfg = res.config
    try:
        res.table = Table2x2(res.a, res.b, res.c, res.d)
    except InvalidTableError as exc:
        res.table_error = str(exc)
    else:
        label = cfg.label or "+".join(cfg.drug_names)
        res.signal = analyze(res.table, drug=label, event="+".join(cfg.event_pts),
                             drug_role="+".join(cfg.roles), event_terms=cfg.event_pts)
    res.provenance = build_record(res)
    return res


def metrics_row(res: StudyResult) -> dict:
    """Fila plana con los conteos y, si se pudieron calcular, las métricas."""
    row = {**res.counts}
    if res.signal is not None:
        row.update({k: v for k, v in res.signal.as_row().items() if k not in row})
    else:
        row["table_error"] = res.table_error
    return {k: (None if isinstance(v, float) and math.isnan(v) else v) for k, v in row.items()}
