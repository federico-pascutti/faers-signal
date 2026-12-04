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

Rol de la droga
---------------
openFDA indexa `patient.drug` como un arreglo APLANADO: una búsqueda
`generic_name:"x" AND drugcharacterization:1` encuentra reportes donde x
aparece y ALGUNA droga (no necesariamente x) es sospechosa. Para la
levotiroxina eso devuelve el 99,8 % de sus reportes: el filtro no filtra.
Por eso el modo `drug_role="suspect"` NO usa esa consulta: descarga los
reportes y revisa, droga por droga, si la que buscamos tiene
drugcharacterization = 1. Es exacto pero caro (~29 KB por reporte), y se
corta con un error si hay que bajar más de `max_reports`.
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
DRUG_ROLES = ("any", "suspect")
SUSPECT = "1"  # drugcharacterization: 1 sospechosa, 2 concomitante, 3 interactuante


class FixtureMissingError(RuntimeError):
    """Modo offline y la respuesta no está en la caché."""


class OpenFDAError(RuntimeError):
    """La API devolvió un error distinto de 'sin resultados'."""


class RoleNotFeasibleError(RuntimeError):
    """Contar solo como sospechosa exigiría bajar demasiados reportes."""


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


def name_pattern(drug: str) -> re.Pattern:
    """Regex que imita la búsqueda por frase de openFDA sobre generic_name:
    los tokens del nombre, en orden, separados por no-alfanuméricos.
    'naproxen' casa con 'ESOMEPRAZOLE MAGNESIUM AND NAPROXEN' igual que en la API."""
    tokens = re.findall(r"[a-z0-9]+", drug.lower())
    body = r"[^a-z0-9]+".join(map(re.escape, tokens))
    return re.compile(rf"(?<![a-z0-9]){body}(?![a-z0-9])")


def classify_report(report: dict, patterns: list[re.Pattern]) -> str:
    """Rol de nuestras drogas en UN reporte:
        'suspect'      alguna entrada de nuestras drogas es sospechosa
        'non_suspect'  aparecen, pero solo como concomitante o interactuante
        'unmatched'    la API lo devolvió pero ninguna entrada casa con el
                       nombre (no debería pasar; se cuenta, no se descarta)"""
    roles = set()
    for entry in report.get("patient", {}).get("drug", []):
        names = " | ".join(entry.get("openfda", {}).get("generic_name", [])).lower()
        if any(p.search(names) for p in patterns):
            roles.add(str(entry.get("drugcharacterization", "")))
    if SUSPECT in roles:
        return "suspect"
    return "non_suspect" if roles else "unmatched"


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
        max_reports: int = 20_000,
    ) -> None:
        if mode not in MODES:
            raise ValueError(f"mode tiene que ser uno de {MODES}, recibí {mode!r}")
        self.cache_dir = Path(cache_dir)
        self.mode = mode
        self.api_key = api_key if api_key is not None else os.environ.get("OPENFDA_API_KEY")
        self.base_url = base_url
        self.pause = pause
        self.max_retries = max_retries
        self.max_reports = max_reports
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
        if "role_breakdown" in params:
            label = f"roles-{label}"
        return self.cache_dir / f"{_slug(label)}-{digest}.json"

    def _request(self, url: str):
        for attempt in range(self.max_retries + 1):
            resp = self.session.get(url, timeout=120)
            if resp.status_code == 429 and attempt < self.max_retries:
                time.sleep(2 ** attempt * 2)
                continue
            break
        time.sleep(self.pause)
        return resp

    def _url(self, params: dict[str, str]) -> str:
        query = dict(params)
        if self.api_key:
            query["api_key"] = self.api_key
        return f"{self.base_url}?{urlencode(query)}"

    def _fetch(self, params: dict[str, str]) -> dict:
        resp = self._request(self._url(params))
        if resp.status_code == 404:
            # openFDA responde 404 NOT_FOUND cuando la búsqueda no tiene resultados.
            return {"total": 0, "results": []}
        if resp.status_code != 200:
            raise OpenFDAError(f"openFDA devolvió {resp.status_code} para {params}: {resp.text[:300]}")
        body = resp.json()
        if "count" in params:
            return {"total": None, "results": body.get("results", [])}
        return {"total": int(body["meta"]["results"]["total"]), "results": []}

    def _get(self, params: dict[str, str], fetcher=None) -> dict:
        path = self._cache_path(params)
        if self.mode != "refresh" and path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        if self.mode == "offline":
            raise FixtureMissingError(
                f"No hay fixture para {params} (se esperaba {path}). "
                "Regenerá las fixtures con `pytest --refresh-fixtures` "
                "o el CLI con `--refresh`."
            )
        data = (fetcher or self._fetch)(params)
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

    def _check_feasible(self, search: str) -> int:
        expected = self.total(search)
        if expected > self.max_reports:
            raise RoleNotFeasibleError(
                f"Contar solo como sospechosa exige descargar {expected:,} reportes "
                f"(~{expected * 29 / 1e6:,.1f} GB) y el tope es {self.max_reports:,}. "
                "openFDA no permite filtrar el rol de una droga concreta en la "
                "consulta (ver NOTAS.md). Usá --drug-role any, o subí --max-download "
                "si tenés una API key y espacio."
            )
        return expected

    def role_breakdown(self, drugs: str | Iterable[str], search: str) -> dict[str, int]:
        """Descarga los reportes que cumplen `search` y cuenta en cuántos
        nuestras drogas son sospechosas, solo no sospechosas, o no casan.

        Solo se guarda en la caché el conteo, nunca los reportes."""
        drugs = _as_list(drugs)
        expected = self._check_feasible(search)
        patterns = [name_pattern(d) for d in drugs]
        params = {
            "search": search,
            "role_breakdown": ",".join(sorted(d.lower() for d in drugs)),
        }

        def fetch(_params):
            counts = {"suspect": 0, "non_suspect": 0, "unmatched": 0}
            if expected == 0:
                return {"total": 0, "breakdown": counts}
            page = 1000 if self.api_key else 100
            url = self._url({"search": search, "limit": str(page)})
            seen = 0
            while url:
                resp = self._request(url)
                if resp.status_code != 200:
                    raise OpenFDAError(f"openFDA devolvió {resp.status_code}: {resp.text[:300]}")
                for report in resp.json().get("results", []):
                    counts[classify_report(report, patterns)] += 1
                    seen += 1
                # Paginación por search_after (header Link): no tiene el tope de skip=25000.
                url = getattr(resp, "links", {}).get("next", {}).get("url")
            if seen != expected:
                raise OpenFDAError(
                    f"Se descargaron {seen} reportes pero la API anunció {expected}"
                )
            return {"total": seen, "breakdown": counts}

        return dict(self._get(params, fetcher=fetch)["breakdown"])

    def table(
        self,
        drugs: str | Iterable[str],
        events: str | Iterable[str],
        drug_role: str = "any",
    ) -> Table2x2:
        """Los cuatro conteos de la tabla 2x2 para un par droga-evento.

        drug_role="any"      la droga cuenta en cualquier rol (conteos agregados).
        drug_role="suspect"  solo reportes donde la droga es sospechosa; las
                             filas son "droga sospechosa" vs "todo lo demás".
        """
        if drug_role not in DRUG_ROLES:
            raise ValueError(f"drug_role tiene que ser uno de {DRUG_ROLES}")
        dq, eq = drug_query(drugs), event_query(events)
        n_event = self.total(eq)
        n_total = self.total(None)
        if drug_role == "any":
            a = self.total(f"{dq} AND {eq}")
            n_drug = self.total(dq)
        else:
            # Verificar viabilidad de AMBAS descargas antes de bajar nada.
            for search in (dq, f"{dq} AND {eq}"):
                self._check_feasible(search)
            a = self.role_breakdown(drugs, f"{dq} AND {eq}")["suspect"]
            n_drug = self.role_breakdown(drugs, dq)["suspect"]
        return Table2x2.from_marginals(a=a, n_drug=n_drug, n_event=n_event, n_total=n_total)

    def top_events(self, drugs: str | Iterable[str], n: int = 10) -> list[tuple[str, int]]:
        """Los n Preferred Terms más reportados junto con la droga, con su conteo."""
        if not 1 <= n <= 1000:
            raise ValueError("n tiene que estar entre 1 y 1000")
        params = {"search": drug_query(drugs), "count": EVENT_FIELD, "limit": str(n)}
        return [(r["term"], int(r["count"])) for r in self._get(params)["results"]]
