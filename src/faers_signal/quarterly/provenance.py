"""Trazabilidad: qué configuración y qué datos produjeron cada tabla 2x2.

Cada cálculo guarda un registro JSON (`<salida>.run.json`) con:

    config         la configuración resuelta (con todos los valores por
                   defecto ya aplicados) y su sha256
    data           por trimestre usado: zip, sha256 del zip, versión del
                   lector, y si aportó datos o solo su lista de eliminados;
                   `data_sha256` resume todo eso en un hash
    code           versión del paquete, commit de git (si se corre desde un
                   checkout) y versiones de DuckDB y Python
    counts, flow   a, b, c, d y cuántas unidades salieron en cada paso
    metrics        PRR, ROR, χ², IC (o el motivo por el que no se calculan)

`replay` vuelve a correr el cálculo desde el registro y falla si el hash de
los datos de entrada cambió (otro zip, otra versión del lector) o si los
conteos no coinciden.
"""

from __future__ import annotations

import hashlib
import json
import platform
import subprocess
from datetime import datetime, timezone
from pathlib import Path

FORMAT = "faers-signal/quarterly-run"
FORMAT_VERSION = 1


class ReplayError(RuntimeError):
    """El cálculo no se puede repetir exactamente."""


def canonical_json(obj) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def sha256_of(obj) -> str:
    return hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()


def data_fingerprint(inputs: list[dict]) -> str:
    keys = ("quarter", "zip_sha256", "parser_version", "role")
    return sha256_of(sorted(([i[k] for k in keys] for i in inputs)))


def code_version() -> dict:
    import duckdb

    from .. import __version__
    from .ingest import PARSER_VERSION

    from .study import laers_country_map

    info = {"faers_signal": __version__, "parser_version": PARSER_VERSION,
            "laers_country_map_sha256": laers_country_map()[1]["sha256"],
            "duckdb": duckdb.__version__, "python": platform.python_version(),
            "git_commit": None, "git_dirty": None}
    here = Path(__file__).resolve().parent
    try:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=here, capture_output=True,
                                text=True, timeout=10)
        if commit.returncode == 0:
            info["git_commit"] = commit.stdout.strip()
            status = subprocess.run(["git", "status", "--porcelain", "--", "src"], cwd=here,
                                    capture_output=True, text=True, timeout=10)
            info["git_dirty"] = bool(status.stdout.strip()) if status.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        pass
    return info


def build_record(res) -> dict:
    from .study import metrics_row

    config = res.config.to_dict()
    return {
        "format": FORMAT,
        "format_version": FORMAT_VERSION,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "code": code_version(),
        "config": config,
        "config_sha256": sha256_of(config),
        "data": {"data_sha256": data_fingerprint(res.inputs), "inputs": res.inputs},
        "counts": res.counts,
        "flow": res.flow,
        "details": res.details,
        "metrics": metrics_row(res),
    }


def write_run(record: dict, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def load_run(path: str | Path) -> dict:
    record = json.loads(Path(path).read_text(encoding="utf-8"))
    if record.get("format") != FORMAT:
        raise ReplayError(f"{path} no es un registro de cálculo de faers-signal")
    if sha256_of(record["config"]) != record["config_sha256"]:
        raise ReplayError(f"{path}: la configuración no coincide con su hash (¿se editó a mano?)")
    return record


def replay(path: str | Path, data_dir: str | Path):
    """Repite el cálculo de un registro. Devuelve el resultado nuevo.

    Falla si los datos de entrada no son los mismos (hash) o si los conteos
    difieren.
    """
    from .study import StudyConfig, compute_table

    record = load_run(path)
    cfg = StudyConfig.from_dict(record["config"])
    if sha256_of(cfg.to_dict()) != record["config_sha256"]:
        raise ReplayError("La configuración resuelta hoy difiere de la guardada (cambió el código que la resuelve)")
    res = compute_table(data_dir, cfg)
    new_hash = data_fingerprint(res.inputs)
    old = record["data"]
    if new_hash != old["data_sha256"]:
        before = {i["quarter"]: i for i in old["inputs"]}
        now = {i["quarter"]: i for i in res.inputs}
        diffs = []
        for q in sorted(set(before) | set(now)):
            b, n = before.get(q), now.get(q)
            if b != n:
                what = ("falta hoy" if n is None else "no estaba antes" if b is None else
                        "otro zip" if b["zip_sha256"] != n["zip_sha256"] else
                        "otra versión del lector" if b["parser_version"] != n["parser_version"] else "otro uso")
                diffs.append(f"{q}: {what}")
        raise ReplayError("Los datos de entrada no son los mismos que en el registro: " + "; ".join(diffs))
    if res.counts != record["counts"]:
        raise ReplayError(f"Mismos datos y configuración, pero otros conteos: {res.counts} != {record['counts']}")
    return res
