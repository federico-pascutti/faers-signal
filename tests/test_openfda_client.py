"""Cliente de openFDA contra un transporte falso: nunca toca la red."""

import json
from urllib.parse import parse_qs, urlparse

import pytest

from faers_signal.openfda import (
    FixtureMissingError,
    OpenFDAClient,
    drug_query,
    event_query,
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
    assert client(tmp_path, session=s).top_events("ibuprofen", 2) == ["PAIN", "NAUSEA"]


def test_api_key_no_queda_en_la_cache(tmp_path):
    s = FakeSession(TOTALS)
    c = OpenFDAClient(tmp_path, session=s, api_key="SECRETO", pause=0)
    c.table("ibuprofen", "melaena")
    assert all(q["api_key"] == "SECRETO" for q in s.calls)
    for f in tmp_path.glob("*.json"):
        assert "SECRETO" not in f.read_text()
        assert "secreto" not in f.name
