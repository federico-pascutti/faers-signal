"""Descarga de los zip trimestrales: links, idempotencia, manifiesto.

Sin red: la sesión HTTP es un doble que sirve bytes en memoria.
"""

import io
import zipfile

import pytest

from faers_signal.quarterly.download import (
    DataDirError,
    DownloadError,
    candidate_urls,
    download_quarters,
    load_manifest,
    parse_links,
    resolve_data_dir,
    verify,
)
from faers_signal.quarterly.quarters import Quarter, QuarterError, quarter_range


def _zip_bytes(content: str = "x") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("ascii/DEMO19Q1.txt", content)
    return buf.getvalue()


class _Resp:
    def __init__(self, status, body=b""):
        self.status_code, self._body = status, body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def iter_content(self, n):
        for i in range(0, len(self._body), n):
            yield self._body[i:i + n]


class FakeSession:
    def __init__(self, files: dict[str, bytes]):
        self.files, self.calls = files, []

    def get(self, url, **kw):
        self.calls.append(url)
        return _Resp(200, self.files[url]) if url in self.files else _Resp(404)


# --- trimestres -------------------------------------------------------------

def test_trimestres_y_transicion_laers_faers():
    assert [str(q) for q in quarter_range("2012Q2", "2013Q1")] == ["2012Q2", "2012Q3", "2012Q4", "2013Q1"]
    assert Quarter.parse("2012q3").source == "laers"
    assert Quarter.parse("2012Q4").source == "faers"
    assert Quarter.parse("2019Q1").yyqq == "19Q1"
    assert str(Quarter.parse("2020Q1").last_day) == "2020-03-31"
    assert str(Quarter.parse("2020Q4").last_day) == "2020-12-31"
    with pytest.raises(QuarterError):
        quarter_range("2013Q1", "2012Q4")
    with pytest.raises(QuarterError):
        Quarter.parse("2012-4")


# --- links ------------------------------------------------------------------

def test_links_de_la_pagina_con_mayusculas_variables():
    html = """
      <a href="https://fis.fda.gov/content/Exports/faers_ascii_2026q3.zip">ASCII</a>
      <a href="https://fis.fda.gov/content/Exports/faers_ascii_2024Q4.zip">ASCII</a>
      <a href="https://fis.fda.gov/content/Exports/faers_xml_2024Q4.zip">XML</a>
      <a href='/content/Exports/aers_ascii_2004q1.zip'>ASCII</a>
    """
    links = parse_links(html)
    assert links[Quarter(2026, 3)].endswith("faers_ascii_2026q3.zip")
    assert links[Quarter(2024, 4)].endswith("faers_ascii_2024Q4.zip")
    assert links[Quarter(2004, 1)] == "https://fis.fda.gov/content/Exports/aers_ascii_2004q1.zip"
    assert len(links) == 3  # el XML no cuenta


def test_patrones_de_respaldo():
    assert candidate_urls(Quarter(2012, 3))[0].endswith("/aers_ascii_2012q3.zip")
    assert candidate_urls(Quarter(2012, 4))[1].endswith("/faers_ascii_2012Q4.zip")


# --- descarga ---------------------------------------------------------------

def test_descarga_idempotente_y_manifiesto(tmp_path):
    url = "https://fis.fda.gov/content/Exports/faers_ascii_2019Q1.zip"
    body = _zip_bytes()
    s = FakeSession({url: body})
    q = Quarter(2019, 1)

    first = download_quarters(tmp_path, [q], session=s, links={q: url}, log=lambda m: None)
    assert first[0]["action"] == "bajado"
    entry = load_manifest(tmp_path)["files"]["faers_ascii_2019Q1.zip"]
    assert entry["quarter"] == "2019Q1" and entry["size"] == len(body) and len(entry["sha256"]) == 64

    s.calls.clear()
    second = download_quarters(tmp_path, [q], session=s, links={q: url}, log=lambda m: None)
    assert second[0]["action"] == "ya estaba"
    assert s.calls == []  # no tocó la red
    assert verify(tmp_path) == []


def test_sin_link_en_la_pagina_prueba_q_minuscula_y_mayuscula(tmp_path):
    url = "https://fis.fda.gov/content/Exports/faers_ascii_2021Q2.zip"
    s = FakeSession({url: _zip_bytes()})
    download_quarters(tmp_path, [Quarter(2021, 2)], session=s, links={}, log=lambda m: None)
    assert s.calls == [url.replace("Q2", "q2"), url]


def test_verify_detecta_corrupcion_y_se_rebaja(tmp_path):
    url = "https://fis.fda.gov/content/Exports/faers_ascii_2019Q1.zip"
    s = FakeSession({url: _zip_bytes()})
    q = Quarter(2019, 1)
    download_quarters(tmp_path, [q], session=s, links={q: url}, log=lambda m: None)
    zpath = tmp_path / "raw" / "faers_ascii_2019Q1.zip"
    data = bytearray(zpath.read_bytes())
    data[-1] ^= 0xFF  # mismo tamaño, otro contenido
    zpath.write_bytes(bytes(data))
    problems = verify(tmp_path)
    assert len(problems) == 1 and "sha256" in problems[0]

    again = download_quarters(tmp_path, [q], session=s, links={q: url}, log=lambda m: None)
    assert again[0]["action"] == "bajado"
    assert verify(tmp_path) == []


def test_verify_avisa_trimestres_no_bajados(tmp_path):
    assert verify(tmp_path, [Quarter(2019, 1)]) == ["2019Q1: no está en el manifiesto (no se bajó)"]


def test_respuesta_que_no_es_zip_es_error(tmp_path):
    url = "https://fis.fda.gov/content/Exports/faers_ascii_2019Q1.zip"
    s = FakeSession({url: b"<html>Error</html>"})
    with pytest.raises(DownloadError):
        download_quarters(tmp_path, [Quarter(2019, 1)], session=s, links={Quarter(2019, 1): url},
                          log=lambda m: None)
    assert not (tmp_path / "raw" / "faers_ascii_2019Q1.zip").exists()
    assert load_manifest(tmp_path)["files"] == {}


def test_ninguna_url_responde(tmp_path):
    with pytest.raises(DownloadError, match="2019Q1"):
        download_quarters(tmp_path, [Quarter(2019, 1)], session=FakeSession({}), links={},
                          log=lambda m: None)


# --- directorio de datos ----------------------------------------------------

def test_directorio_de_datos_dentro_del_repo_se_rechaza(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "pyproject.toml").write_text('[project]\nname = "faers-signal"\n')
    with pytest.raises(DataDirError):
        resolve_data_dir(repo / "datos")
    monkeypatch.setenv("FAERS_DATA_DIR", str(tmp_path / "afuera"))
    assert resolve_data_dir() == (tmp_path / "afuera").resolve()
