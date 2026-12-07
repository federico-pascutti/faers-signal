"""Nombres de columnas canónicos para las siete tablas ASCII.

Los encabezados cambian entre trimestres (verificado en los zip reales de
2012Q3, 2012Q4 y 2026Q3, y en la tabla G de ASC_NTS.pdf):

- LAERS (hasta 2012Q3) usa ISR y CASE; FAERS, PRIMARYID y CASEID.
- Mayúsculas: LAERS y FAERS reciente en MAYÚSCULAS o minúsculas según el
  trimestre; se pasan todos a minúsculas.
- GNDR_COD pasó a llamarse SEX en 2014Q3.
- 2012Q4: `outc_code` en vez de `outc_cod`, `lot_nbr` en vez de `lot_num`,
  un espacio delante de ` rept_dt` y un BOM UTF-8 delante de `primaryid`
  en DRUG.
- THER e INDI llaman a la secuencia de droga `dsg_drug_seq` e
  `indi_drug_seq`; aquí las tres se llaman `drug_seq`.
- PROD_AI, AGE_GRP, AUTH_NUM, LIT_REF y DRUG_REC_ACT existen desde 2014Q3.
  OCCR_COUNTRY, CASEVERSION e INIT_FDA_DT, desde 2012Q4.

Una columna canónica que falta en un trimestre queda en NULL. Una columna
que no está en este mapa se conserva con su nombre normalizado y se informa
en el reporte de ingesta; nunca se descarta.
"""

from __future__ import annotations

import re

TABLES = ("demo", "drug", "reac", "outc", "rpsr", "ther", "indi")
REQUIRED = ("demo", "drug", "reac")

_COMMON = {"isr": "primaryid", "case": "caseid"}
RENAMES: dict[str, dict[str, str]] = {
    "demo": {**_COMMON, "i_f_cod": "i_f_code", "gndr_cod": "sex", "init_fda_date": "init_fda_dt"},
    "drug": {**_COMMON, "lot_nbr": "lot_num", "cum_dos_unit": "cum_dose_unit"},
    "reac": dict(_COMMON),
    "outc": {**_COMMON, "outc_code": "outc_cod"},
    "rpsr": dict(_COMMON),
    "ther": {**_COMMON, "dsg_drug_seq": "drug_seq"},
    "indi": {**_COMMON, "indi_drug_seq": "drug_seq"},
}

CANONICAL: dict[str, tuple[str, ...]] = {
    "demo": (
        "primaryid", "caseid", "caseversion", "i_f_code", "event_dt", "mfr_dt", "init_fda_dt",
        "fda_dt", "rept_cod", "auth_num", "mfr_num", "mfr_sndr", "lit_ref", "age", "age_cod",
        "age_grp", "sex", "e_sub", "wt", "wt_cod", "rept_dt", "to_mfr", "occp_cod",
        "reporter_country", "occr_country",
    ),
    "drug": (
        "primaryid", "caseid", "drug_seq", "role_cod", "drugname", "prod_ai", "val_vbm", "route",
        "dose_vbm", "cum_dose_chr", "cum_dose_unit", "dechal", "rechal", "lot_num", "exp_dt",
        "nda_num", "dose_amt", "dose_unit", "dose_form", "dose_freq",
    ),
    "reac": ("primaryid", "caseid", "pt", "drug_rec_act"),
    "outc": ("primaryid", "caseid", "outc_cod"),
    "rpsr": ("primaryid", "caseid", "rpsr_cod"),
    "ther": ("primaryid", "caseid", "drug_seq", "start_dt", "end_dt", "dur", "dur_cod"),
    "indi": ("primaryid", "caseid", "drug_seq", "indi_pt"),
}

# Columnas de LAERS que FAERS eliminó (FAQ 5 y tabla G). Se conservan; no
# se informan como "desconocidas".
LEGACY_ONLY = {"foll_seq", "image", "death_dt", "confid"}

_BOMS = ("﻿", "ï»¿")  # BOM UTF-8 leído como UTF-8 o como latin-1


def normalize_header(name: str) -> str:
    """' rept_dt' -> 'rept_dt'; '\\ufeffprimaryid' -> 'primaryid'; 'ISR' -> 'isr'."""
    for bom in _BOMS:
        name = name.replace(bom, "")
    return re.sub(r"[^a-z0-9_]", "", name.strip().lower())


def canonical_columns(table: str, header: list[str]) -> tuple[list[str], dict[str, str], list[str]]:
    """Nombres canónicos de un encabezado crudo.

    Devuelve (nombres, renombres aplicados, columnas desconocidas).
    """
    renames = RENAMES[table]
    names, applied, unknown = [], {}, []
    for raw in header:
        norm = normalize_header(raw)
        canon = renames.get(norm, norm)
        if canon != raw:
            applied[raw] = canon
        if canon not in CANONICAL[table] and canon not in LEGACY_ONLY:
            unknown.append(canon)
        names.append(canon)
    dup = sorted({n for n in names if names.count(n) > 1})
    if dup:
        raise ValueError(f"{table}: columnas repetidas tras normalizar los nombres: {dup} (encabezado {header})")
    return names, applied, unknown
