"""Cliente de openFDA contra un transporte falso: nunca toca la red."""

import json
from urllib.parse import parse_qs, urlparse

import pytest

from faers_signal.openfda import (
    FixtureMissingError,
    OpenFDAClient,
    RoleNotFeasibleError,
    classify_report,
    drug_query,
    event_query,
    name_pattern,
)
from faers_signal.table import Table2x2


class FakeResponse:
    def __init__(self, status, body):
        self.status_code = status
        self._body = body
        self.text = json.dumps(body)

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
    """Sirve reportes en páginas enlazadas por el header Link (search_after)."""

    def __init__(self, totals, pages):
        super().__init__(totals)
        self.pages = pages  # search -> lista de páginas (listas de reportes)

    def get(self, url, timeout):
        q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
        self.calls.append(q)
        if q.get("limit") == "1":
            return FakeResponse(200, {"meta": {"results": {"total": self.totals[q.get("search")]}}})
        i = int(q.get("page", 0))
        resp = FakeResponse(200, {"results": self.pages[q["search"]][i]})
        if i + 1 < len(self.pages[q["search"]]):
            resp.links = {"next": {"url": url.split("&page=")[0] + f"&page={i + 1}"}}
        return resp


def test_tabla_suspect_cuenta_solo_reportes_con_la_droga_sospechosa(tmp_path):
    S, C = ("IBUPROFEN", "1"), ("IBUPROFEN", "2")
    pages = {
        # 3 reportes droga+evento: 2 sospechosa, 1 concomitante
        f"{DQ} AND {EQ}": [[_report(S), _report(C)], [_report(S)]],
        # 5 reportes con la droga: 3 sospechosa
        DQ: [[_report(S), _report(C), _report(S)], [_report(C), _report(S)]],
    }
    totals = {f"{DQ} AND {EQ}": 3, DQ: 5, EQ: 40, None: 1000}
    c = client(tmp_path, session=PagedSession(totals, pages))
    t = c.table("ibuprofen", "melaena", drug_role="suspect")
    # a=2, a+b=3, a+c=40, N=1000
    assert t == Table2x2(2, 1, 38, 959)
    assert c.role_breakdown("ibuprofen", DQ) == {"suspect": 3, "non_suspect": 2, "unmatched": 0}
    # y la caché guarda conteos, no reportes
    for f in tmp_path.glob("roles-*.json"):
        assert "drugcharacterization" not in f.read_text()


def test_suspect_inviable_falla_claro_sin_descargar(tmp_path):
    s = FakeSession({**TOTALS, DQ: 1_000_000})
    c = OpenFDAClient(tmp_path, session=s, pause=0, max_reports=20_000)
    with pytest.raises(RoleNotFeasibleError, match="1,000,000 reportes"):
        c.table("ibuprofen", "melaena", drug_role="suspect")
    assert all(q.get("limit") == "1" for q in s.calls)  # solo conteos, ninguna descarga


def test_rol_invalido(tmp_path):
    with pytest.raises(ValueError):
        client(tmp_path).table("ibuprofen", "melaena", drug_role="primary")
