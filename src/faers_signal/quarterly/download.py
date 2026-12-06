"""Descarga de los zip trimestrales ASCII de la FDA, con manifiesto.

Fuente: página oficial "FAERS Quarterly Data Extract Files"
(PAGE_URL). Los zip están en https://fis.fda.gov/content/Exports/ con
nombres como `faers_ascii_2026q3.zip`, `faers_ascii_2024Q4.zip` (la
mayúscula de la Q varía entre trimestres) y, hasta 2012Q3,
`aers_ascii_2004q1.zip`. Por eso primero se leen los links de la página y,
si la página no está disponible, se prueban los patrones conocidos.

Descarga idempotente: un zip que ya está en disco y cuyo tamaño y sha256
coinciden con el manifiesto no se vuelve a bajar. El manifiesto
(`manifest.json` en el directorio de datos) guarda por archivo: trimestre,
URL, tamaño, sha256 y fecha de descarga.

Ojo: el servidor de la FDA responde `Content-Length: 0` a los HEAD, así
que el tamaño solo se conoce bajando el archivo.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable

from .quarters import Quarter

PAGE_URL = "https://fis.fda.gov/extensions/FPD-QDE-FAERS/FPD-QDE-FAERS.html"
EXPORTS_URL = "https://fis.fda.gov/content/Exports/"
DATA_DIR_ENV = "FAERS_DATA_DIR"
DEFAULT_DATA_DIR = Path.home() / ".local" / "share" / "faers-signal" / "quarterly"
MANIFEST = "manifest.json"
RAW = "raw"
CHUNK = 1 << 20

_LINK_RE = re.compile(r"""href\s*=\s*["']([^"']*?\b(f?aers)_ascii_(\d{4})([qQ])([1-4])\.zip)["']""", re.I)


class DownloadError(RuntimeError):
    """No se pudo bajar (o verificar) un zip trimestral."""


class DataDirError(ValueError):
    """El directorio de datos no es aceptable (por ejemplo, está dentro del repo)."""


# --------------------------------------------------------------------------
# Directorio de datos
# --------------------------------------------------------------------------

def _is_this_repo(path: Path) -> bool:
    pyproject = path / "pyproject.toml"
    if not pyproject.is_file():
        return False
    try:
        return 'name = "faers-signal"' in pyproject.read_text(encoding="utf-8")
    except OSError:
        return False


def resolve_data_dir(arg: str | Path | None = None) -> Path:
    """--data-dir, si no FAERS_DATA_DIR, si no DEFAULT_DATA_DIR.

    Se rechaza un directorio dentro del repositorio de faers-signal: son
    varios GB de datos de terceros que no tienen que terminar versionados.
    """
    raw = arg if arg is not None else os.environ.get(DATA_DIR_ENV) or DEFAULT_DATA_DIR
    path = Path(raw).expanduser().resolve()
    for parent in (path, *path.parents):
        if _is_this_repo(parent):
            raise DataDirError(
                f"El directorio de datos {path} está dentro del repositorio ({parent}). "
                f"Usá uno de afuera, por ejemplo {DEFAULT_DATA_DIR}, con --data-dir "
                f"o con la variable de entorno {DATA_DIR_ENV}."
            )
    return path


# --------------------------------------------------------------------------
# URLs
# --------------------------------------------------------------------------

def parse_links(html: str, base: str = EXPORTS_URL) -> dict[Quarter, str]:
    """Links a los zip ASCII de la página de la FDA, por trimestre."""
    out: dict[Quarter, str] = {}
    for m in _LINK_RE.finditer(html):
        href, _prefix, year, _q, n = m.groups()
        url = href if href.lower().startswith("http") else base + href.rsplit("/", 1)[-1]
        out[Quarter(int(year), int(n))] = url
    return out


def candidate_urls(q: Quarter) -> list[str]:
    """Patrones conocidos, por si la página no lista el trimestre."""
    prefix = "faers" if q.source == "faers" else "aers"
    return [f"{EXPORTS_URL}{prefix}_ascii_{q.year}{letter}{q.q}.zip" for letter in ("q", "Q")]


def zip_name(url: str) -> str:
    return url.rsplit("/", 1)[-1]


# --------------------------------------------------------------------------
# Manifiesto
# --------------------------------------------------------------------------

def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()


def load_manifest(data_dir: Path) -> dict:
    path = Path(data_dir) / MANIFEST
    if not path.exists():
        return {"version": 1, "files": {}}
    return json.loads(path.read_text(encoding="utf-8"))


def save_manifest(data_dir: Path, manifest: dict) -> None:
    path = Path(data_dir) / MANIFEST
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def manifest_entry(manifest: dict, q: Quarter) -> tuple[str, dict] | None:
    for name, entry in manifest["files"].items():
        if entry.get("quarter") == str(q):
            return name, entry
    return None


def verify(data_dir: Path, quarters: Iterable[Quarter] | None = None) -> list[str]:
    """Recalcula tamaño y sha256 de cada zip del manifiesto. Devuelve los problemas."""
    data_dir = Path(data_dir)
    manifest = load_manifest(data_dir)
    wanted = None if quarters is None else {str(q) for q in quarters}
    problems = []
    if wanted:
        listed = {e.get("quarter") for e in manifest["files"].values()}
        problems += [f"{q}: no está en el manifiesto (no se bajó)" for q in sorted(wanted - listed)]
    for name, entry in sorted(manifest["files"].items()):
        if wanted is not None and entry.get("quarter") not in wanted:
            continue
        path = data_dir / RAW / name
        if not path.exists():
            problems.append(f"{name}: está en el manifiesto pero no en disco")
            continue
        size = path.stat().st_size
        if size != entry["size"]:
            problems.append(f"{name}: tamaño {size} != {entry['size']} del manifiesto")
            continue
        digest = sha256_file(path)
        if digest != entry["sha256"]:
            problems.append(f"{name}: sha256 {digest[:12]}… != {entry['sha256'][:12]}… del manifiesto")
    return problems


# --------------------------------------------------------------------------
# Descarga
# --------------------------------------------------------------------------

def _session():
    import requests

    s = requests.Session()
    s.headers["User-Agent"] = "faers-signal (descarga de FAERS QDE)"
    return s


def fetch_page_links(session) -> dict[Quarter, str]:
    resp = session.get(PAGE_URL, timeout=60)
    resp.raise_for_status()
    return parse_links(resp.text)


def _download(session, url: str, dest: Path) -> tuple[int, str] | None:
    """Baja url a dest (vía .part). None si el servidor dice 404."""
    tmp = dest.with_name(dest.name + ".part")
    h, size = hashlib.sha256(), 0
    with session.get(url, stream=True, timeout=300) as resp:
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        with tmp.open("wb") as fh:
            for chunk in resp.iter_content(CHUNK):
                fh.write(chunk)
                h.update(chunk)
                size += len(chunk)
    if not zipfile.is_zipfile(tmp):
        tmp.unlink()
        raise DownloadError(f"{url} no devolvió un zip válido ({size} bytes)")
    tmp.replace(dest)
    return size, h.hexdigest()


def download_quarters(
    data_dir: Path,
    quarters: Iterable[Quarter],
    session=None,
    links: dict[Quarter, str] | None = None,
    log: Callable[[str], None] = print,
) -> list[dict]:
    """Baja los zip que falten. Devuelve, por trimestre, qué se hizo.

    `links` permite pasar los links ya leídos (tests); si es None se lee la
    página oficial y, si falla, se usan solo los patrones conocidos.
    """
    data_dir = Path(data_dir)
    (data_dir / RAW).mkdir(parents=True, exist_ok=True)
    session = session or _session()
    manifest = load_manifest(data_dir)
    if links is None:
        try:
            links = fetch_page_links(session)
        except Exception as exc:  # noqa: BLE001 - la página es una comodidad, no un requisito
            log(f"Aviso: no se pudo leer {PAGE_URL} ({exc}); se prueban los nombres conocidos.")
            links = {}

    done = []
    for q in quarters:
        known = manifest_entry(manifest, q)
        if known:
            name, entry = known
            path = data_dir / RAW / name
            if path.exists() and path.stat().st_size == entry["size"] and sha256_file(path) == entry["sha256"]:
                done.append({"quarter": str(q), "file": name, "action": "ya estaba"})
                continue
            log(f"{q}: {name} falta o no coincide con el manifiesto; se vuelve a bajar.")
        urls = ([links[q]] if q in links else []) + [u for u in candidate_urls(q) if u != links.get(q)]
        for url in urls:
            name = zip_name(url)
            result = _download(session, url, data_dir / RAW / name)
            if result is None:
                continue
            size, digest = result
            if known and known[0] != name:
                manifest["files"].pop(known[0], None)
            manifest["files"][name] = {
                "quarter": str(q),
                "url": url,
                "size": size,
                "sha256": digest,
                "downloaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }
            save_manifest(data_dir, manifest)
            log(f"{q}: bajado {name} ({size / 1e6:,.1f} MB, sha256 {digest[:12]}…)")
            done.append({"quarter": str(q), "file": name, "action": "bajado"})
            break
        else:
            raise DownloadError(f"{q}: ninguna URL respondió con un zip ({', '.join(urls)})")
    return done
