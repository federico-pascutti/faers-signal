"""Cliente mínimo de la API de eventos adversos de openFDA (FAERS).

Solo pide CONTEOS: cada celda de la tabla 2x2 sale de `meta.results.total`
de una búsqueda con `limit=1`. No se descargan reportes individuales.

Caché en disco
--------------
Cada respuesta se guarda como un JSON legible (consulta, fecha de descarga,
total) en `cache_dir`. Tres modos:

    "offline"  solo lee la caché; si falta una respuesta, error. (tests)
    "cache"    lee la caché y, si falta, consulta la API y la guarda. (CLI)
    "refresh"  consulta siempre la API y sobrescribe la caché.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable
from urllib.parse import urlencode

from .table import Table2x2

BASE_URL = "https://api.fda.gov/drug/event.json"
DRUG_FIELD = "patient.drug.openfda.generic_name"
EVENT_FIELD = "patient.reaction.reactionmeddrapt.exact"
MODES = ("offline", "cache", "refresh")


class FixtureMissingError(RuntimeError):
    """Modo offline y la respuesta no está en la caché."""


class OpenFDAError(RuntimeError):
    """La API devolvió un error distinto de 'sin resultados'."""


def _as_list(x: str | Iterable[str]) -> list[str]:
    items = [x] if isinstance(x, str) else list(x)
    if not items:
        raise ValueError("Hace falta al menos un término")
    for item in items:
        if not item or '"' in item:
            raise ValueError(f"Término inválido para openFDA: {item!r}")
    return items


def drug_query(drugs: str | Iterable[str]) -> str:
    """Reportes que mencionan CUALQUIERA de las drogas (nombre genérico,
    en cualquier rol: sospechosa, concomitante o interactuante)."""
    terms = [f'{DRUG_FIELD}:"{d.lower()}"' for d in _as_list(drugs)]
    return terms[0] if len(terms) == 1 else "(" + " ".join(terms) + ")"


def event_query(events: str | Iterable[str]) -> str:
    """Reportes con CUALQUIERA de los Preferred Terms de MedDRA (match exacto)."""
    terms = [f'{EVENT_FIELD}:"{e.upper()}"' for e in _as_list(events)]
    return terms[0] if len(terms) == 1 else "(" + " ".join(terms) + ")"


def _slug(text: str, maxlen: int = 60) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:maxlen].rstrip("-") or "all"


class OpenFDAClient:
    def __init__(
        self,
        cache_dir: str | os.PathLike,
        mode: str = "cache",
        api_key: str | None = None,
        session=None,
        base_url: str = BASE_URL,
        pause: float = 0.3,
        max_retries: int = 4,
    ) -> None:
        if mode not in MODES:
            raise ValueError(f"mode tiene que ser uno de {MODES}, recibí {mode!r}")
        self.cache_dir = Path(cache_dir)
        self.mode = mode
        self.api_key = api_key if api_key is not None else os.environ.get("OPENFDA_API_KEY")
        self.base_url = base_url
        self.pause = pause
        self.max_retries = max_retries
        self._session = session

    # -- transporte y caché ----------------------------------------------

    @property
    def session(self):
        if self._session is None:
            import requests

            self._session = requests.Session()
        return self._session

    def _cache_path(self, params: dict[str, str]) -> Path:
        key = urlencode(sorted(params.items()))
        digest = hashlib.sha256(key.encode()).hexdigest()[:12]
        label = params.get("search", "all")
        if "count" in params:
            label = f"count-{label}"
        return self.cache_dir / f"{_slug(label)}-{digest}.json"

    def _fetch(self, params: dict[str, str]) -> dict:
        query = dict(params)
        if self.api_key:
            query["api_key"] = self.api_key
        url = f"{self.base_url}?{urlencode(query)}"
        for attempt in range(self.max_retries + 1):
            resp = self.session.get(url, timeout=60)
            if resp.status_code == 429 and attempt < self.max_retries:
                time.sleep(2 ** attempt * 2)
                continue
            break
        time.sleep(self.pause)
        if resp.status_code == 404:
            # openFDA responde 404 NOT_FOUND cuando la búsqueda no tiene resultados.
            return {"total": 0, "results": []}
        if resp.status_code != 200:
            raise OpenFDAError(f"openFDA devolvió {resp.status_code} para {params}: {resp.text[:300]}")
        body = resp.json()
        if "count" in params:
            return {"total": None, "results": body.get("results", [])}
        return {"total": int(body["meta"]["results"]["total"]), "results": []}

    def _get(self, params: dict[str, str]) -> dict:
        path = self._cache_path(params)
        if self.mode != "refresh" and path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        if self.mode == "offline":
            raise FixtureMissingError(
                f"No hay fixture para {params} (se esperaba {path}). "
                "Regenerá las fixtures con `pytest --refresh-fixtures` "
                "o el CLI con `--refresh`."
            )
        data = self._fetch(params)
        record = {
            "params": params,
            "retrieved_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            **data,
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return record

    # -- consultas -------------------------------------------------------

    def total(self, search: str | None = None) -> int:
        """Número de reportes que cumplen `search` (todos si es None)."""
        params = {"limit": "1"}
        if search:
            params["search"] = search
        return int(self._get(params)["total"])

    def table(self, drugs: str | Iterable[str], events: str | Iterable[str]) -> Table2x2:
        """Los cuatro conteos de la tabla 2x2 para un par droga-evento."""
        dq, eq = drug_query(drugs), event_query(events)
        a = self.total(f"{dq} AND {eq}")
        n_drug = self.total(dq)
        n_event = self.total(eq)
        n_total = self.total(None)
        return Table2x2.from_marginals(a=a, n_drug=n_drug, n_event=n_event, n_total=n_total)

    def top_events(self, drugs: str | Iterable[str], n: int = 10) -> list[str]:
        """Los n Preferred Terms más reportados junto con la droga."""
        if not 1 <= n <= 1000:
            raise ValueError("n tiene que estar entre 1 y 1000")
        params = {"search": drug_query(drugs), "count": EVENT_FIELD, "limit": str(n)}
        return [r["term"] for r in self._get(params)["results"]]
