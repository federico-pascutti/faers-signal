"""Trazabilidad: cada cálculo guarda configuración y hash de datos, y se repite."""

import json

import pytest

from quarterly_fixtures import QUARTERS, build_data_dir, build_zip

from faers_signal.quarterly.download import RAW, load_manifest, save_manifest, sha256_file
from faers_signal.quarterly.ingest import PARSER_VERSION, ingest_quarter
from faers_signal.quarterly.provenance import ReplayError, data_fingerprint, load_run, replay, write_run
from faers_signal.quarterly.quarters import Quarter
from faers_signal.quarterly.study import StudyConfig, compute_table

BASE = dict(quarters=["2012Q3", "2019Q1"], event_pts=["EVENTX"], drug_names=["DRUGA"], roles=["PS", "SS"])


def test_registro_completo(quarterly_dir):
    res = compute_table(quarterly_dir, StudyConfig.from_dict(BASE))
    rec = res.provenance
    assert rec["config"]["dedup_rule"] == "fda" and rec["config"]["deleted_cases"] == "range_end"
    assert rec["counts"] == {"a": 3, "b": 1, "c": 3, "d": 6, "N": 13}
    assert rec["metrics"]["PRR"] == pytest.approx(2.25)
    quarters = [i["quarter"] for i in rec["data"]["inputs"]]
    assert quarters[0] == "2012Q3" and quarters[-1] == "2019Q1" and len(quarters) == 27
    assert all(len(i["zip_sha256"]) == 64 for i in rec["data"]["inputs"])
    assert rec["data"]["data_sha256"] == data_fingerprint(res.inputs)
    assert rec["code"]["parser_version"] == PARSER_VERSION
    json.dumps(rec)  # serializable


def test_lista_de_eliminados_fuera_del_rango_entra_en_el_hash(quarterly_dir):
    rango = compute_table(quarterly_dir, StudyConfig.from_dict(BASE)).provenance
    todas = compute_table(quarterly_dir, StudyConfig.from_dict({**BASE, "deleted_cases": "all_downloaded"})).provenance
    extra = [i for i in todas["data"]["inputs"] if i["role"] == "eliminados"]
    assert [i["quarter"] for i in extra] == ["2019Q2"]
    assert rango["data"]["data_sha256"] != todas["data"]["data_sha256"]


def test_la_tabla_invalida_igual_deja_registro(quarterly_dir):
    res = compute_table(quarterly_dir, StudyConfig.from_dict({**BASE, "roles": ["C"]}))
    assert res.signal is None and "b es 0" in res.table_error
    assert res.provenance["metrics"]["table_error"] == res.table_error


def test_replay_reproduce_el_calculo(quarterly_dir, tmp_path):
    res = compute_table(quarterly_dir, StudyConfig.from_dict({**BASE, "filters": {"sex": ["F"]}}))
    path = write_run(res.provenance, tmp_path / "estudio.run.json")
    again = replay(path, quarterly_dir)
    assert again.counts == res.counts
    assert again.provenance["data"] == res.provenance["data"]


def test_replay_falla_si_cambia_un_zip(tmp_path):
    data_dir = build_data_dir(tmp_path / "datos")
    for q in QUARTERS:
        ingest_quarter(data_dir, Quarter.parse(q))
    res = compute_table(data_dir, StudyConfig.from_dict(BASE))
    path = write_run(res.provenance, tmp_path / "run.json")

    # Se reemplaza el zip de 2014Q3 por otro (sin el caso 2004) y se reingiere
    manifest = load_manifest(data_dir)
    name = next(n for n, e in manifest["files"].items() if e["quarter"] == "2014Q3")
    import quarterly_fixtures as fx
    saved = fx.CASES["2014Q3"]
    fx.CASES["2014Q3"] = [c for c in saved if c.cid != "2004"]
    try:
        (data_dir / RAW / name).write_bytes(build_zip("2014Q3"))
    finally:
        fx.CASES["2014Q3"] = saved
    zpath = data_dir / RAW / name
    manifest["files"][name].update(size=zpath.stat().st_size, sha256=sha256_file(zpath))
    save_manifest(data_dir, manifest)
    ingest_quarter(data_dir, Quarter(2014, 3))

    with pytest.raises(ReplayError, match="2014Q3: otro zip"):
        replay(path, data_dir)


def test_registro_editado_a_mano_se_detecta(quarterly_dir, tmp_path):
    res = compute_table(quarterly_dir, StudyConfig.from_dict(BASE))
    rec = dict(res.provenance)
    rec["config"] = {**rec["config"], "roles": ["PS"]}
    path = write_run(rec, tmp_path / "run.json")
    with pytest.raises(ReplayError, match="hash"):
        load_run(path)
