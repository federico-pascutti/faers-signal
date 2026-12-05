"""Cliente de openFDA contra un transporte falso: nunca toca la red."""

import json
from urllib.parse import parse_qs, urlparse

import pytest

from faers_signal.openfda import (
    KEY_URL,
    ApiKeyMissingError,
    FixtureMissingError,
    OpenFDAClient,
    OpenFDAError,
    RateLimiter,
    RoleNotFeasibleError,
    strip_api_key,
    classify_report,
    drug_query,
    event_query,
    name_pattern,
)
from faers_signal.table import Table2x2


class FakeResponse:
    def __init__(self, status, body, headers=None):
        self.status_code = status
        self._body = body
        self.text = json.dumps(body)
        self.headers = headers or {}

    def json(self):
        return self._body


class FakeSession:
    """Responde según el parámetro `search` de la URL."""

    def __init__(self, totals, counts=None):
        self.totals = totals
        self.counts = counts or {}
        self.calls = []

    def get(self, url, timeout):
        q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
        self.calls.append(q)
        if "count" in q:
            return FakeResponse(200, {"results": self.counts[q["search"]]})
        total = self.totals.get(q.get("search"))
        if total == 0:
            return FakeResponse(404, {"error": {"code": "NOT_FOUND"}})
        return FakeResponse(200, {"meta": {"results": {"total": total}}})


DQ = drug_query("ibuprofen")
EQ = event_query("melaena")
TOTALS = {f"{DQ} AND {EQ}": 50, DQ: 1_000, EQ: 2_000, None: 100_000}


def client(tmp_path, mode="cache", session=None):
    return OpenFDAClient(tmp_path, mode=mode, session=session or FakeSession(TOTALS), pause=0)


def test_queries():
    assert drug_query("Ibuprofen") == 'patient.drug.openfda.generic_name:"ibuprofen"'
    assert event_query("melaena") == 'patient.reaction.reactionmeddrapt.exact:"MELAENA"'
    assert drug_query(["a", "b"]) == (
        '(patient.drug.openfda.generic_name:"a" patient.drug.openfda.generic_name:"b")'
    )
    with pytest.raises(ValueError):
        drug_query('bad"name')
    with pytest.raises(ValueError):
        event_query([])


def test_table_desde_la_api(tmp_path):
    t = client(tmp_path).table("ibuprofen", "melaena")
    assert t == Table2x2(50, 950, 1_950, 97_050)


def test_cache_evita_segunda_consulta(tmp_path):
    s = FakeSession(TOTALS)
    client(tmp_path, session=s).table("ibuprofen", "melaena")
    n = len(s.calls)
    client(tmp_path, session=s).table("ibuprofen", "melaena")
    assert len(s.calls) == n == 4


def test_offline_lee_fixtures_y_no_usa_red(tmp_path):
    client(tmp_path).table("ibuprofen", "melaena")  # genera fixtures

    class NoNetwork:
        def get(self, *a, **k):
            raise AssertionError("modo offline no debe usar la red")

    t = client(tmp_path, mode="offline", session=NoNetwork()).table("ibuprofen", "melaena")
    assert t.a == 50


def test_offline_sin_fixture_falla_claro(tmp_path):
    with pytest.raises(FixtureMissingError, match="refresh-fixtures"):
        client(tmp_path, mode="offline").table("ibuprofen", "melaena")


def test_refresh_sobrescribe(tmp_path):
    client(tmp_path).table("ibuprofen", "melaena")
    nuevos = dict(TOTALS)
    nuevos[f"{DQ} AND {EQ}"] = 60
    t = client(tmp_path, mode="refresh", session=FakeSession(nuevos)).table("ibuprofen", "melaena")
    assert t.a == 60
    assert client(tmp_path, mode="offline").table("ibuprofen", "melaena").a == 60


def test_404_es_cero(tmp_path):
    totals = dict(TOTALS)
    totals[f"{DQ} AND {EQ}"] = 0
    assert client(tmp_path, session=FakeSession(totals)).table("ibuprofen", "melaena").a == 0


def test_fixture_es_legible(tmp_path):
    client(tmp_path).table("ibuprofen", "melaena")
    files = list(tmp_path.glob("*.json"))
    assert len(files) == 4
    rec = json.loads(files[0].read_text())
    assert {"params", "retrieved_utc", "total"} <= rec.keys()


def test_top_events(tmp_path):
    s = FakeSession(TOTALS, counts={DQ: [{"term": "PAIN", "count": 9}, {"term": "NAUSEA", "count": 5}]})
    assert client(tmp_path, session=s).top_events("ibuprofen", 2) == [("PAIN", 9), ("NAUSEA", 5)]


def test_api_key_no_queda_en_la_cache(tmp_path):
    s = FakeSession(TOTALS)
    c = OpenFDAClient(tmp_path, session=s, api_key="SECRETO", pause=0)
    c.table("ibuprofen", "melaena")
    assert all(q["api_key"] == "SECRETO" for q in s.calls)
    for f in tmp_path.glob("*.json"):
        assert "SECRETO" not in f.read_text()
        assert "secreto" not in f.name


# ---------------------------------------------------------------------------
# Rol de la droga
# ---------------------------------------------------------------------------

def _report(*entries):
    """entries: (generic_name, drugcharacterization)"""
    return {"patient": {"drug": [
        {"drugcharacterization": role, "openfda": {"generic_name": [name]}} if name
        else {"drugcharacterization": role}
        for name, role in entries
    ]}}


def test_name_pattern_imita_la_busqueda_por_frase():
    p = name_pattern("naproxen")
    assert p.search("esomeprazole magnesium and naproxen")
    assert p.search("naproxen sodium")
    assert not p.search("naproxenx")
    assert name_pattern("certolizumab pegol").search("certolizumab pegol")
    assert not name_pattern("certolizumab pegol").search("certolizumab")


def test_classify_report_mira_el_rol_de_NUESTRA_droga():
    pats = [name_pattern("ibuprofen")]
    # ibuprofeno concomitante, OTRA droga sospechosa: no cuenta como sospechosa.
    # Es justo el caso que la consulta aplanada de openFDA cuenta mal.
    assert classify_report(_report(("IBUPROFEN", "2"), ("WARFARIN", "1")), pats) == "non_suspect"
    assert classify_report(_report(("IBUPROFEN", "1"), ("WARFARIN", "2")), pats) == "suspect"
    assert classify_report(_report(("IBUPROFEN", "2"), ("IBUPROFEN", "1")), pats) == "suspect"
    assert classify_report(_report(("IBUPROFEN", "3")), pats) == "non_suspect"
    assert classify_report(_report(("WARFARIN", "1"), (None, "1")), pats) == "unmatched"


class PagedSession(FakeSession):
    """Sirve reportes en páginas enlazadas por el header Link (search_after).

    Como la API real, el link "next" NO trae la api_key."""

    def __init__(self, totals, pages, fail_at=None, heavy=None):
        super().__init__(totals)
        self.pages = pages  # search -> lista de páginas (listas de reportes)
        self.fail_at = fail_at  # (search, página) que responde 500
        self.heavy = heavy  # (search, página, límite máx.) que da 504 si limit > máx.

    def get(self, url, timeout):
        q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
        self.calls.append(q)
        if q.get("limit") == "1":
            return FakeResponse(200, {"meta": {"results": {"total": self.totals[q.get("search")]}}})
        i = int(q.get("page", 0))
        if self.fail_at == (q["search"], i):
            return FakeResponse(500, {"error": "boom"})
        if self.heavy and self.heavy[:2] == (q["search"], i) and int(q["limit"]) > self.heavy[2]:
            return FakeResponse(504, {"error": "Gateway Time-out"})
        resp = FakeResponse(200, {"results": self.pages[q["search"]][i]})
        if i + 1 < len(self.pages[q["search"]]):
            base = strip_api_key(url).split("&page=")[0]
            resp.links = {"next": {"url": f"{base}&page={i + 1}"}}
        return resp


def role_client(tmp_path, session, **kw):
    kw.setdefault("api_key", "SECRETO")
    return OpenFDAClient(tmp_path, session=session, pause=0, sleep=lambda s: None, **kw)


def test_tabla_suspect_cuenta_solo_reportes_con_la_droga_sospechosa(tmp_path):
    S, C = ("IBUPROFEN", "1"), ("IBUPROFEN", "2")
    pages = {
        # 3 reportes droga+evento: 2 sospechosa, 1 concomitante
        f"{DQ} AND {EQ}": [[_report(S), _report(C)], [_report(S)]],
        # 5 reportes con la droga: 3 sospechosa
        DQ: [[_report(S), _report(C), _report(S)], [_report(C), _report(S)]],
    }
    totals = {f"{DQ} AND {EQ}": 3, DQ: 5, EQ: 40, None: 1000}
    c = role_client(tmp_path, PagedSession(totals, pages))
    t = c.table("ibuprofen", "melaena", drug_role="suspect")
    # a=2, a+b=3, a+c=40, N=1000
    assert t == Table2x2(2, 1, 38, 959)
    assert c.role_breakdown("ibuprofen", DQ) == {"suspect": 3, "non_suspect": 2, "unmatched": 0}
    # y la caché guarda conteos, no reportes
    for f in tmp_path.glob("roles-*.json"):
        assert "drugcharacterization" not in f.read_text()


def test_suspect_inviable_falla_claro_sin_descargar(tmp_path):
    s = FakeSession({**TOTALS, DQ: 1_000_000})
    c = OpenFDAClient(tmp_path, session=s, pause=0, max_reports=20_000, api_key="k")
    with pytest.raises(RoleNotFeasibleError, match="1,000,000 reportes"):
        c.table("ibuprofen", "melaena", drug_role="suspect")
    assert all(q.get("limit") == "1" for q in s.calls)  # solo conteos, ninguna descarga


def test_rol_invalido(tmp_path):
    with pytest.raises(ValueError):
        client(tmp_path).table("ibuprofen", "melaena", drug_role="primary")


# ---------------------------------------------------------------------------
# Modo suspect: API key, streaming, punto de control, límite de pedidos
# ---------------------------------------------------------------------------

S_, C_ = ("IBUPROFEN", "1"), ("IBUPROFEN", "2")
PAGES = {
    f"{DQ} AND {EQ}": [[_report(S_), _report(C_)], [_report(S_)]],
    DQ: [[_report(S_), _report(C_), _report(S_)], [_report(C_), _report(S_)], [_report(S_)]],
}
ROLE_TOTALS = {f"{DQ} AND {EQ}": 3, DQ: 6, EQ: 40, None: 1000}


def test_suspect_sin_api_key_falla_claro_y_sin_descargar(tmp_path):
    s = PagedSession(ROLE_TOTALS, PAGES)
    c = OpenFDAClient(tmp_path, session=s, pause=0, api_key="")
    with pytest.raises(ApiKeyMissingError) as exc:
        c.table("ibuprofen", "melaena", drug_role="suspect")
    msg = str(exc.value)
    assert "OPENFDA_API_KEY" in msg and KEY_URL in msg
    assert all(q.get("limit") == "1" for q in s.calls)


def test_suspect_sin_key_pero_en_cache_no_necesita_key(tmp_path):
    role_client(tmp_path, PagedSession(ROLE_TOTALS, PAGES)).table("ibuprofen", "melaena", drug_role="suspect")

    class NoNetwork:
        def get(self, *a, **k):
            raise AssertionError("no debería usar la red")

    c = OpenFDAClient(tmp_path, mode="offline", session=NoNetwork(), api_key="")
    assert c.table("ibuprofen", "melaena", drug_role="suspect").a == 2


def test_el_link_next_recibe_la_key_de_nuevo(tmp_path):
    """openFDA no incluye la api_key en el link de la página siguiente."""
    s = PagedSession(ROLE_TOTALS, PAGES)
    role_client(tmp_path, s).role_breakdown("ibuprofen", DQ)
    pages = [q for q in s.calls if q.get("limit") != "1"]
    assert len(pages) == 3
    assert all(q.get("api_key") == "SECRETO" for q in pages)
    assert all(q["limit"] == "1000" for q in pages)


def test_streaming_persiste_solo_conteos_y_nunca_la_key(tmp_path):
    seen = []
    c = role_client(tmp_path, PagedSession(ROLE_TOTALS, PAGES), progress=seen.append)
    assert c.role_breakdown("ibuprofen", DQ) == {"suspect": 4, "non_suspect": 2, "unmatched": 0}
    assert [p["seen"] for p in seen] == [0, 3, 5, 6]
    assert seen[-1]["expected"] == 6
    files = list(tmp_path.iterdir())
    assert not [f for f in files if f.name.startswith("partial-")]  # punto de control borrado
    for f in files:
        text = f.read_text()
        assert "SECRETO" not in text and "drugcharacterization" not in text


def test_corrida_cortada_se_retoma_desde_el_punto_de_control(tmp_path):
    s1 = PagedSession(ROLE_TOTALS, PAGES, fail_at=(DQ, 2))
    with pytest.raises(OpenFDAError):
        role_client(tmp_path, s1, max_retries=1).role_breakdown("ibuprofen", DQ)
    [ckpt] = tmp_path.glob("partial-*.json")
    state = json.loads(ckpt.read_text())
    assert state["seen"] == 5 and "SECRETO" not in ckpt.read_text()

    s2 = PagedSession(ROLE_TOTALS, PAGES)
    b = role_client(tmp_path, s2).role_breakdown("ibuprofen", DQ)
    assert b == {"suspect": 4, "non_suspect": 2, "unmatched": 0}
    assert [q.get("page") for q in s2.calls if q.get("limit") != "1"] == ["2"]  # solo lo que faltaba
    assert not list(tmp_path.glob("partial-*.json"))


def test_punto_de_control_viejo_se_ignora_si_la_base_cambio(tmp_path):
    s1 = PagedSession(ROLE_TOTALS, PAGES, fail_at=(DQ, 2))
    with pytest.raises(OpenFDAError):
        role_client(tmp_path, s1, max_retries=0).role_breakdown("ibuprofen", DQ)
    pages = {**PAGES, DQ: PAGES[DQ] + [[_report(C_)]]}
    s2 = PagedSession({**ROLE_TOTALS, DQ: 7}, pages)
    b = role_client(tmp_path, s2).role_breakdown("ibuprofen", DQ)
    assert sum(b.values()) == 7  # recorrida completa desde cero


def test_reintenta_429_respetando_retry_after(tmp_path):
    sleeps = []

    class Flaky(FakeSession):
        n = 0

        def get(self, url, timeout):
            Flaky.n += 1
            if Flaky.n == 1:
                return FakeResponse(429, {}, headers={"Retry-After": "7"})
            return super().get(url, timeout)

    c = OpenFDAClient(tmp_path, session=Flaky(TOTALS), pause=0, sleep=sleeps.append)
    assert c.total(DQ) == 1_000
    assert 7.0 in sleeps


def test_error_de_red_no_filtra_la_key(tmp_path):
    class Broken:
        def get(self, url, timeout):
            raise ConnectionError(f"Max retries exceeded with url: {url}")

    c = OpenFDAClient(tmp_path, session=Broken(), api_key="SECRETO", pause=0,
                      max_retries=1, sleep=lambda s: None)
    with pytest.raises(OpenFDAError) as exc:
        c.total(DQ)
    assert "SECRETO" not in str(exc.value)
    assert exc.value.__suppress_context__  # el traceback original (con la URL) no se encadena


def test_rate_limiter_no_pasa_de_240_por_minuto():
    now, sleeps = [0.0], []

    def sleep(s):
        sleeps.append(s)
        now[0] += s

    rl = RateLimiter(max_calls=240, period=60, clock=lambda: now[0], sleep=sleep)
    for _ in range(240):
        rl.wait()
        now[0] += 0.01
    assert sleeps == []
    rl.wait()  # el 241.º espera a que salga el primero de la ventana
    assert len(sleeps) == 1 and abs(sleeps[0] - (60 - 2.4)) < 1e-9


def test_strip_api_key():
    assert strip_api_key("https://x/y?search=a&api_key=K&limit=1") == "https://x/y?search=a&limit=1"


def test_504_por_pagina_pesada_achica_la_pagina_sin_perder_reportes(tmp_path):
    """Medido en la corrida real: una página de 1000 reportes de AINEs da 504
    (timeout del gateway) y la misma página con limit=100 da 200."""
    s = PagedSession(ROLE_TOTALS, PAGES, heavy=(DQ, 1, 100))
    progress = []
    c = role_client(tmp_path, s, progress=progress.append)
    assert c.role_breakdown("ibuprofen", DQ) == {"suspect": 4, "non_suspect": 2, "unmatched": 0}
    limits = [(q.get("page", "0"), q["limit"]) for q in s.calls if q.get("limit") != "1"]
    # 1000 -> 504 -> 250 -> 504 -> 62 -> 200; la página siguiente sigue en 62
    assert limits == [("0", "1000"), ("1", "1000"), ("1", "250"), ("1", "62"), ("2", "62")]
    assert progress[-1]["page_size"] == 62


def test_la_pagina_vuelve_a_crecer_despues_del_tramo_pesado(tmp_path):
    many = {DQ: [[_report(S_)]] * 9}
    s = PagedSession({**ROLE_TOTALS, DQ: 9}, many, heavy=(DQ, 0, 250))
    role_client(tmp_path, s).role_breakdown("ibuprofen", DQ)
    limits = [q["limit"] for q in s.calls if q.get("limit") != "1"]
    # 1 intento fallido + 9 páginas: 5 de 250, y las 4 restantes ya de 500
    assert limits == ["1000", "250", "250", "250", "250", "250", "500", "500", "500", "500"]


def test_504_con_pagina_minima_reintenta_y_despues_falla(tmp_path):
    s = PagedSession(ROLE_TOTALS, PAGES, heavy=(DQ, 0, 1))
    with pytest.raises(OpenFDAError, match="504"):
        role_client(tmp_path, s, max_retries=2).role_breakdown("ibuprofen", DQ)
    limits = [q["limit"] for q in s.calls if q.get("limit") != "1"]
    assert limits == ["1000", "250", "62", "15", "10", "10", "10"]
