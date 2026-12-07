"""Ingesta: cada zip trimestral pasa a Parquet con columnas canónicas.

Por qué no se le pasan los .txt directo a DuckDB: los archivos tienen
irregularidades que un lector CSV genérico resuelve en silencio (o no
resuelve):

- En LAERS cada fila termina con un '$' de más: un campo vacío extra.
- Hay saltos de línea dentro de campos de texto (la FDA permite LF y CR,
  FAQ 28): una fila lógica queda partida en dos líneas físicas.
- 2012Q4 tiene un BOM UTF-8 en el encabezado de DRUG; hay bytes que no son
  UTF-8 en archivos viejos.

Por eso cada línea se lee en Python y se cuenta lo que se hizo con ella:

    trailing_delimiter   fila con un '$' final de más: se quita el campo vacío
    repaired_multiline   fila partida en varias líneas: se unen con un espacio
    rejected             fila que no cierra con el número de columnas del
                         encabezado: NO entra, y se guarda una muestra
    latin1_lines         línea que no es UTF-8 válido: se lee como latin-1

Los valores no se tocan (salvo vacío -> NULL); la normalización de nombres
de droga y de PT se hace al consultar. Cada trimestre deja en
`<data_dir>/parquet/<trimestre>/` un Parquet por tabla y un `ingest.json`
con estos conteos, el mapeo de columnas aplicado y el sha256 del zip.
"""

from __future__ import annotations

import csv
import json
import re
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable, Iterator

from .columns import CANONICAL, REQUIRED, TABLES, canonical_columns
from .download import RAW, load_manifest, manifest_entry, sha256_file
from .quarters import Quarter

# Subir este número cuando cambie cómo se leen los archivos: invalida los
# Parquet ya generados (y cambia el hash de datos de los cálculos).
PARSER_VERSION = 2  # 2: listas de eliminados con cualquier nombre dentro de deleted/

PARQUET = "parquet"
REPORT = "ingest.json"
MAX_SAMPLES = 5
SAMPLE_CHARS = 300

_TABLE_RE = re.compile(r"(?:^|/)(demo|drug|reac|outc|rpsr|ther|indi)(\d{2})q([1-4])[^/]*\.txt$", re.I)
# Listas de casos eliminados (desde 2019Q1). Los nombres reales varían:
# deleted/ADR19Q1DeletedCases.txt, deleted/AllDeletedCases.txt (acumulativa,
# solo en 2019Q1), Deleted/DELETE26Q3.txt. Cualquier .txt dentro de una
# carpeta deleted/ o con "delete" en el nombre es una lista.
_DELETED_RE = re.compile(r"(?:^|/)deleted?/[^/]+\.txt$|delete[^/]*\.txt$", re.I)
_YYQQ_RE = re.compile(r"(\d{2})q([1-4])", re.I)
# Archivos informativos conocidos que no son datos
_INFO_RE = re.compile(r"(?:^|/)(stat|size)\d{2}q[1-4][^/]*\.txt$", re.I)


class IngestError(RuntimeError):
    """Un zip trimestral que no se puede leer de forma confiable."""


class MissingDataError(RuntimeError):
    """Faltan trimestres bajados o ingeridos para un cálculo."""


@dataclass
class TableStats:
    member: str
    lines: int = 0
    rows: int = 0
    blank_lines: int = 0
    trailing_delimiter: int = 0
    repaired_multiline: int = 0
    rejected: int = 0
    rejected_samples: list[str] = field(default_factory=list)
    latin1_lines: int = 0
    columns: list[str] = field(default_factory=list)
    renamed: dict[str, str] = field(default_factory=dict)
    unknown_columns: list[str] = field(default_factory=list)
    missing_canonical: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------
# Rutas
# --------------------------------------------------------------------------

def quarter_dir(data_dir: Path, q: Quarter) -> Path:
    return Path(data_dir) / PARQUET / str(q)


def table_path(data_dir: Path, q: Quarter, table: str) -> Path:
    return quarter_dir(data_dir, q) / f"{table}.parquet"


def load_report(data_dir: Path, q: Quarter) -> dict | None:
    path = quarter_dir(data_dir, q) / REPORT
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


# --------------------------------------------------------------------------
# Lectura de líneas
# --------------------------------------------------------------------------

def _decode(raw: bytes, stats: TableStats) -> str:
    raw = raw.rstrip(b"\r\n")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        stats.latin1_lines += 1
        return raw.decode("latin-1")


def _reject(stats: TableStats, text: str) -> None:
    stats.rejected += 1
    if len(stats.rejected_samples) < MAX_SAMPLES:
        stats.rejected_samples.append(text[:SAMPLE_CHARS])


def iter_records(lines: Iterable[bytes], stats: TableStats) -> Iterator[list[str]]:
    """Encabezado + filas de un archivo '$'-delimitado, reparando lo reparable.

    La primera fila que produce es el encabezado crudo (sin el campo vacío
    final que deja un '$' de cierre).
    """
    it = iter(lines)
    header = None
    for raw in it:
        stats.lines += 1
        text = _decode(raw, stats)
        if text.strip():
            header = text.split("$")
            break
        stats.blank_lines += 1
    if header is None:
        return
    while header and header[-1].strip() == "":
        header.pop()
    n = len(header)
    yield header

    buf: list[str] | None = None
    buf_text = ""
    buf_lines = 0

    def finish(fields: list[str], text: str, joined: int):
        if len(fields) == n + 1 and fields[-1] == "":
            stats.trailing_delimiter += 1
            fields = fields[:-1]
        if len(fields) != n:
            _reject(stats, text)
            return None
        if joined > 1:
            stats.repaired_multiline += 1
        return fields

    for raw in it:
        stats.lines += 1
        text = _decode(raw, stats)
        if buf is None and not text.strip():
            stats.blank_lines += 1
            continue
        fields = text.split("$")
        if buf is not None:
            # ¿La línea continúa el registro partido o empieza uno nuevo?
            joined = len(buf) + len(fields) - 1
            if joined <= n or (joined == n + 1 and fields[-1] == ""):
                buf[-1] = buf[-1] + " " + fields[0]
                buf.extend(fields[1:])
                buf_text += "\\n" + text
                buf_lines += 1
                if len(buf) >= n:
                    out = finish(buf, buf_text, buf_lines)
                    buf = None
                    if out is not None:
                        yield out
                continue
            _reject(stats, buf_text)
            buf = None
        if len(fields) < n:
            buf, buf_text, buf_lines = fields, text, 1
            continue
        out = finish(fields, text, 1)
        if out is not None:
            yield out
    if buf is not None:
        _reject(stats, buf_text)


# --------------------------------------------------------------------------
# Zip -> Parquet
# --------------------------------------------------------------------------

def find_members(names: Iterable[str], q: Quarter) -> tuple[dict[str, str], list[str], list[str]]:
    """Archivos de datos del zip por tabla, listas de eliminados y avisos.

    Un .txt que no es tabla, lista de eliminados ni archivo informativo
    conocido (STAT, SIZE) se informa como aviso: nunca se ignora en silencio.
    """
    tables: dict[str, list[str]] = {}
    deleted: list[str] = []
    warnings = []
    for name in names:
        if m := _TABLE_RE.search(name):
            tables.setdefault(m.group(1).lower(), []).append(name)
            yy = f"{m.group(2)}Q{m.group(3)}"
        elif _DELETED_RE.search(name):
            deleted.append(name)
            m = _YYQQ_RE.search(name.rsplit("/", 1)[-1])
            yy = f"{m.group(1)}Q{m.group(2)}" if m else None
        else:
            if name.lower().endswith(".txt") and not _INFO_RE.search(name):
                warnings.append(f"{name}: archivo .txt no reconocido (no se lee)")
            continue
        if yy is not None and yy.upper() != q.yyqq:
            warnings.append(f"{name}: el nombre dice {yy.upper()}, el zip es de {q}")
    for table, found in tables.items():
        if len(found) > 1:
            raise IngestError(f"{q}: más de un archivo para {table.upper()}: {found}")
    missing = [t for t in REQUIRED if t not in tables]
    if missing:
        raise IngestError(f"{q}: el zip no tiene {', '.join(t.upper() for t in missing)}")
    return {t: f[0] for t, f in tables.items()}, sorted(deleted), warnings


def _sql_str(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def _write_table(con, zf: zipfile.ZipFile, member: str, table: str, q: Quarter, out: Path) -> TableStats:
    stats = TableStats(member=member)
    tmp = out.with_suffix(".csv.tmp")
    with zf.open(member) as fh, tmp.open("w", newline="", encoding="utf-8") as dst:
        records = iter_records(fh, stats)
        header = next(records, None)
        if header is None:
            raise IngestError(f"{q}: {member} está vacío")
        names, stats.renamed, stats.unknown_columns = canonical_columns(table, header)
        writer = csv.writer(dst)
        writer.writerow(names)
        for rec in records:
            writer.writerow(rec)
            stats.rows += 1
    stats.columns = names
    stats.missing_canonical = [c for c in CANONICAL[table] if c not in names]
    cols = "{" + ", ".join(f"{_sql_str(c)}: 'VARCHAR'" for c in names) + "}"
    select = [f"{_sql_str(str(q))} AS quarter", f"{q.index} AS qidx", f"{_sql_str(q.source)} AS source"]
    select += [f'"{c}"' for c in names]
    select += [f'CAST(NULL AS VARCHAR) AS "{c}"' for c in stats.missing_canonical]
    con.execute(
        f"COPY (SELECT {', '.join(select)} FROM read_csv({_sql_str(str(tmp))}, header=true, "
        f"auto_detect=false, columns={cols}, delim=',', quote='\"', escape='\"')) "
        f"TO {_sql_str(str(out))} (FORMAT parquet)"
    )
    tmp.unlink()
    return stats


def _write_deleted(con, zf: zipfile.ZipFile, members: list[str], q: Quarter, out: Path) -> dict:
    """Todas las listas de eliminados del zip en un Parquet (quarter, list, caseid)."""
    tmp = out.with_suffix(".csv.tmp")
    files, all_ids = [], set()
    with tmp.open("w", encoding="utf-8") as dst:
        dst.write("list,caseid\n")
        for member in members:
            ids, bad = [], []
            with zf.open(member) as fh:
                for raw in fh:
                    text = raw.decode("latin-1").strip()
                    if not text:
                        continue
                    (ids.append(text) if text.isdigit() else bad.append(text[:SAMPLE_CHARS]))
            base = member.rsplit("/", 1)[-1]
            dst.writelines(f"{base},{i}\n" for i in ids)
            all_ids.update(ids)
            files.append({"member": member, "caseids": len(ids), "distinct": len(set(ids)),
                          "unparsed_lines": len(bad), "unparsed_samples": bad[:MAX_SAMPLES]})
    con.execute(
        f"COPY (SELECT {_sql_str(str(q))} AS quarter, {q.index} AS qidx, list, caseid "
        f"FROM read_csv({_sql_str(str(tmp))}, header=true, auto_detect=false, "
        f"columns={{'list': 'VARCHAR', 'caseid': 'VARCHAR'}})) TO {_sql_str(str(out))} (FORMAT parquet)"
    )
    tmp.unlink()
    return {"files": files, "caseids": sum(f["caseids"] for f in files), "distinct": len(all_ids),
            "unparsed_lines": sum(f["unparsed_lines"] for f in files)}


def zip_for_quarter(data_dir: Path, q: Quarter) -> tuple[Path, str]:
    entry = manifest_entry(load_manifest(data_dir), q)
    if entry is None:
        raise MissingDataError(f"{q}: no está bajado. Corré: faers-signal quarterly-download --from {q} --to {q}")
    name, meta = entry
    return Path(data_dir) / RAW / name, meta["sha256"]


def ingest_quarter(data_dir: Path, q: Quarter, force: bool = False,
                   zip_path: Path | None = None) -> dict:
    """Convierte el zip de un trimestre a Parquet. Idempotente.

    Si ya hay un `ingest.json` del mismo zip (sha256) y la misma versión
    del lector, no se hace nada.
    """
    import duckdb

    data_dir = Path(data_dir)
    if zip_path is None:
        zip_path, digest = zip_for_quarter(data_dir, q)
    else:
        digest = sha256_file(zip_path)
    prev = load_report(data_dir, q)
    if (not force and prev and prev.get("zip_sha256") == digest
            and prev.get("parser_version") == PARSER_VERSION):
        return prev

    out_dir = quarter_dir(data_dir, q)
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*.parquet"):
        old.unlink()
    (out_dir / REPORT).unlink(missing_ok=True)

    con = duckdb.connect()
    with zipfile.ZipFile(zip_path) as zf:
        members, deleted_members, warnings = find_members(zf.namelist(), q)
        tables = {}
        for table in TABLES:
            if table in members:
                stats = _write_table(con, zf, members[table], table, q, table_path(data_dir, q, table))
                tables[table] = stats.__dict__
                if stats.unknown_columns:
                    warnings.append(f"{table}: columnas no previstas (se conservan): {stats.unknown_columns}")
                if stats.rejected:
                    warnings.append(f"{table}: {stats.rejected} filas rechazadas (ver rejected_samples)")
        deleted = (_write_deleted(con, zf, deleted_members, q, out_dir / "deleted.parquet")
                   if deleted_members else None)
        if deleted and deleted["unparsed_lines"]:
            warnings.append(f"eliminados: {deleted['unparsed_lines']} líneas que no son un CASEID")
    con.close()

    report = {
        "quarter": str(q),
        "source": q.source,
        "zip": zip_path.name,
        "zip_sha256": digest,
        "parser_version": PARSER_VERSION,
        "ingested_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "tables": tables,
        "optional_missing": [t for t in TABLES if t not in members],
        "deleted": deleted,
        "warnings": warnings,
    }
    (out_dir / REPORT).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


def ingest_quarters(data_dir: Path, quarters: Iterable[Quarter], force: bool = False,
                    log: Callable[[str], None] = print) -> list[dict]:
    reports = []
    for q in quarters:
        r = ingest_quarter(data_dir, q, force=force)
        rows = {t: s["rows"] for t, s in r["tables"].items()}
        rej = sum(s["rejected"] for s in r["tables"].values())
        log(f"{q}: {rows['demo']:,} DEMO, {rows['drug']:,} DRUG, {rows['reac']:,} REAC; "
            f"{rej} filas rechazadas" + (f"; {r['deleted']['caseids']} casos eliminados listados" if r["deleted"] else ""))
        for w in r["warnings"]:
            log(f"  aviso: {w}")
        reports.append(r)
    return reports
