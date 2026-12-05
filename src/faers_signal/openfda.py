"""Cliente mínimo de la API de eventos adversos de openFDA (FAERS).

Con `drug_role="any"` solo pide CONTEOS: cada celda de la tabla 2x2 sale
de `meta.results.total` de una búsqueda con `limit=1`.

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
Por eso el modo `drug_role="suspect"` NO usa esa consulta: recorre los
reportes en STREAMING (pide una página, cuenta el rol de nuestra droga en
cada reporte, descarta la página y sigue) y persiste solo los conteos
agregados. En memoria hay como máximo una página; en disco, nada más que
los conteos y un punto de control para retomar una corrida cortada.

Exige una API key (variable de entorno OPENFDA_API_KEY): sin key openFDA
no da páginas de más de 100 reportes y corta a los 1.000 pedidos por día.
La key nunca se escribe en la caché, en los puntos de control ni en los
mensajes de error. El tráfico sigue siendo ~29 KB por reporte: la key
cambia el límite de pedidos, no el volumen que hay que transferir.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from collections import deque
from typing import Callable, Iterable, Iterator
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .table import Table2x2

BASE_URL = "https://api.fda.gov/drug/event.json"
DRUG_FIELD = "patient.drug.openfda.generic_name"
EVENT_FIELD = "patient.reaction.reactionmeddrapt.exact"
MODES = ("offline", "cache", "refresh")
DRUG_ROLES = ("any", "suspect")
SUSPECT = "1"  # drugcharacterization: 1 sospechosa, 2 concomitante, 3 interactuante
KEY_ENV = "OPENFDA_API_KEY"
KEY_URL = "https://open.fda.gov/apis/authentication/"
RATE_PER_MINUTE = 240  # límite de openFDA, con y sin key
PAGE_WITH_KEY = 1000
KB_PER_REPORT = 29  # medido: 28,0 MB por página de 1000 reportes
SECONDS_PER_PAGE = 2.5  # medido con key: ~2,3 s por página de 1000
MIN_PAGE = 10
GATEWAY_TIMEOUT = 504  # el gateway de openFDA corta a los ~30 s


class FixtureMissingError(RuntimeError):
    """Modo offline y la respuesta no está en la caché."""


class OpenFDAError(RuntimeError):
    """La API devolvió un error distinto de 'sin resultados'."""


class RoleNotFeasibleError(RuntimeError):
    """Contar solo como sospechosa exigiría bajar demasiados reportes."""


class ApiKeyMissingError(RoleNotFeasibleError):
    """El modo suspect necesita descargar y no hay OPENFDA_API_KEY."""


def api_key_missing_message(n_reports: int | None = None) -> str:
    size = f" ({n_reports:,} reportes)" if n_reports is not None else ""
    return (
        f"Contar la droga solo como sospechosa exige recorrer sus reportes{size}, "
        f"y para eso hace falta una API key de openFDA en la variable de entorno {KEY_ENV}. "
        f"La key es gratuita: pedila en {KEY_URL} (solo se necesita un email) y "
        f"exportala antes de correr, por ejemplo `export {KEY_ENV}=...` en la terminal. "
        "No la escribas en archivos del repositorio. Sin key podés usar --drug-role any."
    )


class RateLimiter:
    """Ventana deslizante: como máximo `max_calls` pedidos por `period` segundos."""

    def __init__(self, max_calls: int = RATE_PER_MINUTE, period: float = 60.0,
                 clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self.max_calls, self.period = max_calls, period
        self._clock, self._sleep = clock, sleep
        self._calls: deque[float] = deque()

    def wait(self) -> None:
        now = self._clock()
        while self._calls and now - self._calls[0] >= self.period:
            self._calls.popleft()
        if len(self._calls) >= self.max_calls:
            self._sleep(self.period - (now - self._calls[0]))
            self._calls.popleft()
        self._calls.append(self._clock())


def strip_api_key(url: str) -> str:
    """La misma URL sin el parámetro api_key (para guardarla o mostrarla)."""
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != "api_key"]
    return urlunsplit(parts._replace(query=urlencode(query)))


def set_limit(url: str, n: int) -> str:
    """La misma URL con limit=n (el cursor search_after no depende de limit)."""
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != "limit"]
    return urlunsplit(parts._replace(query=urlencode(query + [("limit", str(n))])))


def format_duration(seconds: float) -> str:
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}h{m:02d}m" if h else f"{m}m{s:02d}s"


def estimate(n_reports: int, page: int = PAGE_WITH_KEY) -> str:
    pages = -(-n_reports // page)
    return (f"{n_reports:,} reportes, {pages:,} pedidos, ~{n_reports * KB_PER_REPORT / 1e6:,.1f} GB "
            f"de tráfico, ~{format_duration(pages * SECONDS_PER_PAGE)}")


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
        pause: float = 0.0,
        max_retries: int = 8,  # 2+4+…+120+120 s ≈ 6 min: un 504 pasajero no corta una corrida larga
        max_reports: int = 2_000_000,
        progress: Callable[[dict], None] | None = None,
        sleep: Callable[[float], None] = time.sleep,
        rate_limiter: RateLimiter | None = None,
    ) -> None:
        if mode not in MODES:
            raise ValueError(f"mode tiene que ser uno de {MODES}, recibí {mode!r}")
        self.cache_dir = Path(cache_dir)
        self.mode = mode
        # El CLI nunca pasa api_key: se lee solo de la variable de entorno.
        self.api_key = (api_key if api_key is not None else os.environ.get(KEY_ENV)) or None
        self.base_url = base_url
        self.pause = pause
        self.max_retries = max_retries
        self.max_reports = max_reports
        self.progress = progress
        self._sleep = sleep
        self._limiter = rate_limiter or RateLimiter(sleep=sleep)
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

    def _redact(self, text: str) -> str:
        return text.replace(self.api_key, "***") if self.api_key else text

    def _request(self, url: str, fail_fast: tuple[int, ...] = ()):
        """GET con límite de 240/min y reintentos ante 429, 5xx y errores de red.
        Los códigos de `fail_fast` se devuelven sin reintentar.

        Los errores nunca muestran la URL: podría llevar la API key."""
        for attempt in range(self.max_retries + 1):
            self._limiter.wait()
            last = attempt == self.max_retries
            try:
                resp = self.session.get(url, timeout=300)
            except OSError as exc:  # requests.RequestException hereda de OSError
                if last:
                    raise OpenFDAError(
                        f"Error de red consultando openFDA: {type(exc).__name__}: "
                        f"{self._redact(str(exc))[:300]}"
                    ) from None
                self._sleep(min(2 ** attempt * 2, 120))
                continue
            if resp.status_code in fail_fast:
                break
            if resp.status_code == 429 or resp.status_code >= 500:
                if last:
                    break
                retry_after = getattr(resp, "headers", {}).get("Retry-After", "")
                wait = float(retry_after) if retry_after.isdigit() else 2 ** attempt * 2
                self._sleep(min(wait, 120))
                continue
            break
        if self.pause:
            self._sleep(self.pause)
        return resp

    def _url(self, params: dict[str, str]) -> str:
        return self._with_key(f"{self.base_url}?{urlencode(params)}")

    def _with_key(self, url: str) -> str:
        # El link "next" de openFDA NO trae la api_key: hay que volver a ponerla.
        url = strip_api_key(url)
        if self.api_key:
            url += ("&" if "?" in url else "?") + urlencode({"api_key": self.api_key})
        return url

    def _fetch(self, params: dict[str, str]) -> dict:
        resp = self._request(self._url(params))
        if resp.status_code == 404:
            # openFDA responde 404 NOT_FOUND cuando la búsqueda no tiene resultados.
            return {"total": 0, "results": []}
        if resp.status_code != 200:
            raise OpenFDAError(
                f"openFDA devolvió {resp.status_code} para {params}: {self._redact(resp.text)[:300]}"
            )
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

    def _cached(self, params: dict[str, str]) -> bool:
        return self.mode != "refresh" and self._cache_path(params).exists()

    @staticmethod
    def _role_params(drugs: list[str], search: str) -> dict[str, str]:
        return {"search": search, "role_breakdown": ",".join(sorted(d.lower() for d in drugs))}

    def _check_feasible(self, search: str) -> int:
        """Antes de recorrer: hay key y el tamaño entra bajo el tope."""
        expected = self.total(search)
        if expected > 0 and not self.api_key:
            raise ApiKeyMissingError(api_key_missing_message(expected))
        if expected > self.max_reports:
            raise RoleNotFeasibleError(
                f"Contar solo como sospechosa exige recorrer {expected:,} reportes "
                f"({estimate(expected)}) y el tope es {self.max_reports:,}. "
                "openFDA no permite filtrar el rol de una droga concreta en la "
                "consulta (ver README). Subí --max-download si querés hacer esa corrida."
            )
        return expected

    def _pages(self, url: str) -> Iterator[tuple[list[dict], str | None]]:
        """Una página por vez: (reportes, URL de la siguiente SIN api_key).

        Tamaño de página adaptativo: hay tramos de reportes enormes (medido:
        100 reportes de AINEs = 50 MB) donde una página de 1000 supera el
        timeout de ~30 s del gateway y da 504. Ante un 504 la página se divide
        por 4 (hasta MIN_PAGE) y, tras 5 páginas buenas, se vuelve a duplicar.
        Como search_after es un cursor, cambiar `limit` no saltea ni repite
        reportes; igual se verifica al final que el total cierre."""
        max_page = PAGE_WITH_KEY if self.api_key else 100
        self.page_size, good = max_page, 0
        while url:
            shrinkable = self.page_size > MIN_PAGE
            resp = self._request(
                self._with_key(set_limit(url, self.page_size)),
                fail_fast=(GATEWAY_TIMEOUT,) if shrinkable else (),
            )
            if resp.status_code == GATEWAY_TIMEOUT and shrinkable:
                self.page_size, good = max(MIN_PAGE, self.page_size // 4), 0
                continue
            if resp.status_code != 200:
                raise OpenFDAError(f"openFDA devolvió {resp.status_code}: {self._redact(resp.text)[:300]}")
            nxt = getattr(resp, "links", {}).get("next", {}).get("url")
            nxt = strip_api_key(nxt) if nxt else None
            results = resp.json().get("results", [])
            del resp
            good += 1
            if self.page_size < max_page and good >= 5:
                self.page_size, good = min(max_page, self.page_size * 2), 0
            yield results, nxt
            url = nxt

    def _checkpoint_path(self, params: dict[str, str]) -> Path:
        path = self._cache_path(params)
        return path.with_name("partial-" + path.name)

    def role_breakdown(self, drugs: str | Iterable[str], search: str, label: str = "") -> dict[str, int]:
        """Recorre en streaming los reportes que cumplen `search` y cuenta en
        cuántos nuestras drogas son sospechosas, solo no sospechosas, o no casan.

        Se persisten solo conteos: el resultado final en la caché y, durante la
        corrida, un punto de control (conteos + cursor de paginación sin key)
        que permite retomar si se corta. Ningún reporte toca el disco."""
        drugs = _as_list(drugs)
        params = self._role_params(drugs, search)
        label = label or ", ".join(drugs)

        def fetch(_params):
            self._check_feasible(search)
            # Total VIVO (no el de la caché): es contra lo que se verifica que
            # la recorrida esté completa y que el punto de control siga valiendo.
            expected = int(self._fetch({"limit": "1", "search": search})["total"])
            counts = {"suspect": 0, "non_suspect": 0, "unmatched": 0}
            if expected == 0:
                return {"total": 0, "breakdown": counts}
            patterns = [name_pattern(d) for d in drugs]
            ckpt = self._checkpoint_path(params)
            page = PAGE_WITH_KEY if self.api_key else 100
            url, seen = strip_api_key(self._url({"search": search, "limit": str(page)})), 0
            if ckpt.exists():
                state = json.loads(ckpt.read_text(encoding="utf-8"))
                # Solo se retoma si la base no cambió desde que se empezó.
                if state.get("params") == params and state.get("expected") == expected and state.get("next_url"):
                    counts, seen, url = state["counts"], state["seen"], state["next_url"]
            started, seen0 = time.monotonic(), seen
            self._report(label, seen, expected, started, seen0)
            for results, nxt in self._pages(url):
                for report in results:
                    counts[classify_report(report, patterns)] += 1
                seen += len(results)
                del results  # la página se descarta acá
                if nxt:
                    self._write_json(ckpt, {
                        "params": params, "expected": expected, "seen": seen,
                        "counts": counts, "next_url": nxt,
                        "updated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    })
                self._report(label, seen, expected, started, seen0)
            ckpt.unlink(missing_ok=True)
            if seen != expected:
                raise OpenFDAError(
                    f"Se recorrieron {seen:,} reportes pero la API anunció {expected:,} "
                    "(¿se actualizó la base durante la corrida?)"
                )
            return {"total": seen, "breakdown": counts}

        return dict(self._get(params, fetcher=fetch)["breakdown"])

    def _report(self, label: str, seen: int, expected: int, started: float, seen0: int) -> None:
        if self.progress is None:
            return
        elapsed = time.monotonic() - started
        rate = (seen - seen0) / elapsed if elapsed > 0 and seen > seen0 else None
        eta = (expected - seen) / rate if rate else None
        self.progress({"label": label, "seen": seen, "expected": expected,
                       "rate": rate, "eta": eta, "resumed_from": seen0,
                       "page_size": getattr(self, "page_size", None)})

    @staticmethod
    def _write_json(path: Path, record: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(path)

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
            drug_list = _as_list(drugs)
            name = ", ".join(drug_list) if len(drug_list) <= 2 else f"{len(drug_list)} drogas"
            searches = [(f"{dq} AND {eq}", f"{name} + evento"), (dq, name)]
            # Verificar key y tamaño de TODO lo que falte antes de recorrer nada.
            for search, _ in searches:
                if not self._cached(self._role_params(drug_list, search)):
                    self._check_feasible(search)
            a, n_drug = (self.role_breakdown(drug_list, s_, label)["suspect"] for s_, label in searches)
        return Table2x2.from_marginals(a=a, n_drug=n_drug, n_event=n_event, n_total=n_total)

    def top_events(self, drugs: str | Iterable[str], n: int = 10) -> list[tuple[str, int]]:
        """Los n Preferred Terms más reportados junto con la droga, con su conteo."""
        if not 1 <= n <= 1000:
            raise ValueError("n tiene que estar entre 1 y 1000")
        params = {"search": drug_query(drugs), "count": EVENT_FIELD, "limit": str(n)}
        return [(r["term"], int(r["count"])) for r in self._get(params)["results"]]
