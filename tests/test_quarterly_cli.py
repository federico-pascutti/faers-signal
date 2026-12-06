"""Subcomandos quarterly-* de punta a punta, sobre los datos sintéticos."""

import json

from faers_signal.cli import main


def test_quarterly_study_y_replay(quarterly_dir, tmp_path, capsys):
    cfg = tmp_path / "estudio.toml"
    cfg.write_text('quarters = ["2012Q3", "2019Q1"]\nevent_pts = ["EVENTX"]\n'
                   'drug_names = ["DRUGA"]\nroles = ["PS", "SS"]\n', encoding="utf-8")
    out = tmp_path / "salida"
    assert main(["quarterly-study", "--config", str(cfg), "--data-dir", str(quarterly_dir),
                 "--out-dir", str(out)]) == 0
    text = capsys.readouterr().out
    assert "a = 3" in text and "dedup:fda" in text
    run = json.loads((out / "estudio.run.json").read_text())
    assert run["counts"]["N"] == 13
    assert (out / "estudio.csv").read_text().splitlines()[1].startswith("3,1,3,6,13")

    assert main(["quarterly-study", "--replay", str(out / "estudio.run.json"),
                 "--data-dir", str(quarterly_dir), "--out-dir", str(out)]) == 0
    assert (out / "estudio_replay.run.json").exists()


def test_quarterly_verify(quarterly_dir, capsys):
    assert main(["quarterly-verify", "--data-dir", str(quarterly_dir)]) == 0
    assert "sin problemas" in capsys.readouterr().out


def test_errores_de_configuracion_son_mensajes_no_trazas(quarterly_dir, tmp_path, capsys):
    cfg = tmp_path / "mal.toml"
    cfg.write_text('quarters = ["2012Q3", "2019Q1"]\nevent_pts = ["EVENTX"]\n'
                   'drug_names = ["DRUGA"]\nroles = ["XX"]\n', encoding="utf-8")
    assert main(["quarterly-study", "--config", str(cfg), "--data-dir", str(quarterly_dir)]) == 2
    assert "roles desconocidos" in capsys.readouterr().err


def test_plantilla_de_ejemplo_es_valida():
    from pathlib import Path

    from faers_signal.quarterly.study import StudyConfig

    cfg = StudyConfig.from_toml(Path(__file__).parents[1] / "ejemplos" / "estudio_trimestral.toml")
    assert cfg.quarters == ("2019Q1", "2019Q4") and cfg.drug_match == "contains"
