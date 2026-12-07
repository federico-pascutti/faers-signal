"""Tabla 2x2 sobre los archivos trimestrales SINTÉTICOS.

Cada conteo esperado está calculado a mano a partir de
tests/quarterly_fixtures.py (la lista de casos está en su docstring).
Configuración base: 2012Q3-2019Q1, regla FDA, eliminados hasta el fin del
rango, DRUGA como PS o SS, evento EVENTX, comparador = todo FAERS.

Unidades tras deduplicar (14) y quitar el caso 2002 (eliminado en 2019Q1):
    fila droga      L5000 (X), F1001 v3 ("Eventx"), F2004 (X, combinación SS)  -> a = 3
                    F2005 (sin X)                                              -> b = 1
    fila otra droga L3000 (X), F1002 (X; DRUGA solo concomitante), F2003 (X)   -> c = 3
                    L5001, F3000, F1003, F1004, F1005, F4000                    -> d = 6
"""

import pytest

from faers_signal.quarterly.ingest import MissingDataError
from faers_signal.quarterly.quarters import Quarter
from faers_signal.report import format_study
from faers_signal.quarterly.study import (
    StudyConfig,
    StudyConfigError,
    compute_counts,
    compute_table,
    normalize_name,
)

BASE = dict(quarters=["2012Q3", "2019Q1"], event_pts=["EVENTX"], drug_names=["DRUGA"], roles=["PS", "SS"])


def run(data_dir, **extra):
    return compute_counts(data_dir, StudyConfig.from_dict({**BASE, **extra}))


def cells(res):
    return res.a, res.b, res.c, res.d


def step(res, name):
    return next(s for s in res.flow if s["step"].startswith(name))


# --- tabla base y métricas --------------------------------------------------

def test_tabla_base(quarterly_dir):
    res = compute_table(quarterly_dir, StudyConfig.from_dict(BASE))
    assert cells(res) == (3, 1, 3, 6)
    assert res.table is not None and res.table.n == 13
    # Las métricas son las mismas funciones del repo: PRR = (3/4)/(3/9)
    assert res.signal.prr.value == pytest.approx((3 / 4) / (3 / 9))
    assert res.signal.drug_role == "PS+SS"


def test_flujo_de_unidades(quarterly_dir):
    res = run(quarterly_dir)
    assert step(res, "demo")["units"] == 18           # filas de DEMO en el rango
    assert step(res, "dedup")["units"] == 14
    assert step(res, "deleted")["excluded"] == 1      # el caso 2002
    assert res.details["dedup"]["ties_resolved_by_quarter"] == 1  # el caso 4000 (FAQ 29)
    assert res.details["ingest_rejected_rows"] == {"2014Q3": 1}


# --- deduplicación ----------------------------------------------------------

def test_caso_con_tres_versiones_cuenta_una_vez_con_la_ultima(quarterly_dir):
    """1001: v1 (2012Q4, EVENTX), v2 (2014Q3, EVENTY), v3 (2019Q1, "Eventx").

    Con la regla FDA es un solo caso y vale la v3: cuenta en `a`. Sin
    deduplicar son tres reportes: dos en `a` (v1, v3) y uno en `b` (v2).
    """
    solo_faers = ["2012Q4", "2019Q1"]  # L5000 (LAERS) también tiene EVENTY
    fda = run(quarterly_dir, quarters=solo_faers, event_pts=["EVENTY"])
    none = run(quarterly_dir, quarters=solo_faers, event_pts=["EVENTY"], dedup_rule="none")
    # Con EVENTY: la v2 sería `a`, pero con la regla FDA la v2 no cuenta
    assert fda.a == 0
    assert none.a == 1
    assert cells(run(quarterly_dir, dedup_rule="none")) == (6, 2, 3, 7)


def test_misma_version_en_dos_extractos_usa_el_mas_reciente(quarterly_dir):
    """4000 v2 aparece en 2014Q3 (OTHER EVENT) y en 2019Q1 (EVENTY)."""
    res = run(quarterly_dir, event_pts=["EVENTY"], drug_names=["DRUGC"], roles=["PS"])
    # DRUGC PS: L5000 no (C), F1002, F1004, F2004, F4000 -> el 4000 trae EVENTY
    assert res.a == 1


def test_caso_eliminado(quarterly_dir):
    """2002 (DRUGA, EVENTX) está en la lista de eliminados de 2019Q1."""
    con_lista = run(quarterly_dir)
    sin_lista = run(quarterly_dir, deleted_cases="ignore")
    assert con_lista.a == 3 and sin_lista.a == 4
    assert step(con_lista, "deleted")["detail"]["lists"] == ["2019Q1"]


def test_eliminados_publicados_despues_del_rango(quarterly_dir):
    """2003 se elimina recién en la lista de 2019Q2, después del rango."""
    hasta_fin = run(quarterly_dir)
    todas = run(quarterly_dir, deleted_cases="all_downloaded")
    assert hasta_fin.c == 3 and todas.c == 2
    assert step(todas, "deleted")["detail"]["lists"] == ["2019Q1", "2019Q2"]


def test_listas_de_eliminados_que_faltan_son_error(quarterly_dir):
    # El rango termina antes de 2019Q1: no hay listas que aplicar
    assert step(run(quarterly_dir, quarters=["2012Q3", "2014Q3"]), "deleted")["detail"]["lists"] == []
    # Un rango que termina en 2019Q3 exige la lista de 2019Q3, que no se bajó
    with pytest.raises(MissingDataError, match="2019Q3"):
        run(quarterly_dir, quarters=["2019Q1", "2019Q3"])


# --- transición LAERS / FAERS -----------------------------------------------

def test_laers_y_faers_en_el_mismo_rango(quarterly_dir):
    laers = run(quarterly_dir, quarters=["2012Q3", "2012Q3"], deleted_cases="ignore")
    faers = run(quarterly_dir, quarters=["2012Q4", "2012Q4"], deleted_cases="ignore")
    # LAERS: 5000 (2 ISR -> 1 caso, gana el de FDA_DT mayor), 5001, 3000
    assert cells(laers) == (1, 0, 1, 1)
    # FAERS 2012Q4: 1001 (a), 1002 (c, DRUGA concomitante), 3000, 1003, 1004 (d)
    assert cells(faers) == (1, 0, 1, 3)
    both = run(quarterly_dir, quarters=["2012Q3", "2012Q4"], deleted_cases="ignore")
    assert cells(both) == (2, 0, 2, 4)


def test_mismo_numero_en_laers_y_faers_se_fusiona_solo_si_se_pide(quarterly_dir):
    """3000: CASE de LAERS con EVENTX y CASEID de FAERS con OTHER EVENT.

    Además, 5001 es un caso de LAERS cuyo número figura en la lista de
    eliminados de FAERS: solo se elimina si se fusionan los espacios.
    """
    sep = run(quarterly_dir)
    merged = run(quarterly_dir, merge_laers_faers=True)
    assert cells(sep) == (3, 1, 3, 6)
    assert cells(merged) == (3, 1, 2, 5)


# --- rol ----------------------------------------------------------------------

def test_filtro_por_rol(quarterly_dir):
    """1002 tiene DRUGA solo como concomitante (C)."""
    ps_ss = run(quarterly_dir)
    con_c = run(quarterly_dir, roles=["PS", "SS", "C"])
    solo_c = run(quarterly_dir, roles=["C"])
    assert cells(ps_ss) == (3, 1, 3, 6)
    assert cells(con_c) == (4, 1, 2, 6)
    assert (solo_c.a, solo_c.b) == (1, 0)
    assert ps_ss.details["target_only_in_excluded_roles"] == 1


def test_especificidad_cambiar_el_rol_no_altera_nada_mas(quarterly_dir):
    """El rol solo mueve casos entre la fila droga y la fila otra droga.

    Con el comparador "todo FAERS", cambiar los roles no puede cambiar N
    ni los casos con el evento (a + c), ni ningún paso previo a la tabla.
    """
    results = [run(quarterly_dir, roles=r) for r in (["PS"], ["PS", "SS"], ["PS", "SS", "C"], ["C"], ["PS", "SS", "C", "I"])]
    ref = results[0]
    for res in results[1:]:
        assert res.a + res.b + res.c + res.d == ref.a + ref.b + ref.c + ref.d
        assert res.a + res.c == ref.a + ref.c
        assert [s for s in res.flow if s["step"] != "table"] == [s for s in ref.flow if s["step"] != "table"]
        assert res.inputs == ref.inputs


def test_caso_con_la_droga_solo_en_rol_excluido_puede_excluirse(quarterly_dir):
    res = run(quarterly_dir, excluded_role_cases="exclude")
    assert cells(res) == (3, 1, 2, 6)
    assert step(res, "table")["detail"]["excluded_role_cases"] == 1


# --- droga -------------------------------------------------------------------

def test_combinaciones(quarterly_dir):
    assert cells(run(quarterly_dir, include_combinations=False)) == (2, 1, 4, 6)


def test_prod_ai_primero_y_marca_solo_con_both(quarterly_dir):
    """1001 v2 (2014Q3): DRUGNAME=BRANDA, PROD_AI=DRUGA."""
    kw = dict(dedup_rule="none", drug_names=["BRANDA"], event_pts=["EVENTY"])
    solo_ai = run(quarterly_dir, **kw)
    both = run(quarterly_dir, drug_fields="both", **kw)
    assert solo_ai.a + solo_ai.b == 0
    assert (both.a, both.b) == (1, 0)
    assert both.details["drug_match"]["units_via_drugname_only"] == 1


def test_antes_de_2014q3_se_usa_drugname(quarterly_dir):
    res = run(quarterly_dir)
    # L5000 (LAERS) cuenta por DRUGNAME; F1001 v3, F2004, F2005, por PROD_AI
    assert res.details["drug_match"] == {
        "units_via_prod_ai_only": 3, "units_via_drugname_only": 1, "units_via_both": 0}


def test_contains_sobre_el_nombre_normalizado(quarterly_dir):
    assert cells(run(quarterly_dir, drug_names=["RUGA"], drug_match="contains")) == (3, 1, 3, 6)
    assert run(quarterly_dir, drug_names=["RUGA"]).a == 0  # exact no casa
    # El drugname partido en dos líneas ("DRUGA\n 10MG") quedó "DRUGA  10MG" -> "DRUGA 10MG"
    res = run(quarterly_dir, drug_names=["drugA 10mg."], drug_fields="both", event_pts=["OTHER EVENT"])
    assert res.a == 1


def test_normalizacion_de_nombres():
    assert normalize_name("  naproxen\tsodium. ") == "NAPROXEN SODIUM"


# --- comparador ----------------------------------------------------------------

def test_comparador_lista_de_drogas(quarterly_dir):
    res = run(quarterly_dir, comparator=["DRUGB"])
    # Otra droga = casos con DRUGB (PS/SS): L5001, L3000 (X), F3000, F1003, F2003 (X), F1005
    assert cells(res) == (3, 1, 2, 4)
    assert step(res, "table")["detail"]["without_comparator"] == 3


# --- período y filtros ---------------------------------------------------------

def test_periodo_por_fecha_de_evento_cuenta_los_casos_sin_fecha(quarterly_dir):
    res = run(quarterly_dir, date_field="event_dt", period=["2012-07-01", "2014-12-31"])
    d = res.details["date"]
    assert (d["missing"], d["invalid"], d["out_of_period"], d["partial_dates_kept"]) == (2, 0, 5, 1)
    assert cells(res) == (1, 0, 2, 3)


def test_periodo_por_init_fda_dt_usa_la_primera_version(quarterly_dir):
    # 1001 se recibió por primera vez en 2012 (v1, 2012Q4) y su versión elegida
    # es la v3 de 2019Q1: entra por init_fda_dt 2012, no por fda_dt 2012.
    period = ["2012-10-01", "2012-12-31"]
    by_init = run(quarterly_dir, date_field="init_fda_dt", period=period)
    by_fda = run(quarterly_dir, date_field="fda_dt", period=period)
    assert by_init.details["date"]["field"] == "init_fda_dt"
    assert by_init.details["date"]["missing"] == 3  # los casos de LAERS no tienen INIT_FDA_DT
    assert by_init.counts["N"] > by_fda.counts["N"]
    assert by_init.counts["N"] == 5  # 1001, 3000, 1002, 1003, 1004: primera versión en 2012Q4
    assert by_fda.counts["N"] == 4   # 1001 queda afuera: su versión elegida es de 2019


def test_periodo_por_fda_dt_por_defecto_son_los_limites_del_rango(quarterly_dir):
    res = run(quarterly_dir, date_field="fda_dt")
    assert res.config.period == ("2012-07-01", "2019-03-31")
    # El 4000 elegido (2019Q1) tiene FDA_DT 20140901: queda adentro
    assert cells(res) == (3, 1, 3, 6)


def test_filtros_con_faltantes_informados(quarterly_dir):
    sex = run(quarterly_dir, filters={"sex": ["f"]})
    assert cells(sex) == (3, 0, 1, 1)
    assert step(sex, "filter:sex")["detail"]["missing"] == 1  # el 1004
    age = run(quarterly_dir, filters={"age_years": [18, 65]})
    assert cells(age) == (3, 0, 3, 4)  # 600 MON = 50 años y 2 DEC = 20 años quedan adentro
    assert step(age, "filter:age")["detail"]["missing"] == 1
    assert step(age, "filter:age")["detail"]["out"] == 2
    country = run(quarterly_dir, filters={"country": ["US"]})
    assert step(country, "filter:country")["detail"]["missing"] == 3  # LAERS no tiene OCCR_COUNTRY
    assert cells(country) == (2, 1, 1, 3)
    # LAERS: el nombre completo pasa a código; "European Union" no tiene equivalencia
    by_rep = run(quarterly_dir, filters={"country": ["US"], "country_field": "reporter_country"})
    det = step(by_rep, "filter:country")["detail"]
    assert (det["missing"], det["out"]) == (0, 4)  # 1003 (GB), 2003 (FR), 1005 (JP), L5001 (EU)
    assert by_rep.details["laers_country_map"]["unmapped"] == {"European Union": 1}
    assert by_rep.details["laers_country_map"]["rows_mapped"] == 3
    rep = run(quarterly_dir, filters={"reporter": ["MD", "PH"]})
    # Quedan MD y PH: L5000, L3000, F1001, F3000, F1002, F2004, F4000, F2005
    assert cells(rep) == (3, 1, 2, 2)


# --- configuración ----------------------------------------------------------------

def test_configuracion_resuelta_y_canonica():
    cfg = StudyConfig.from_dict({**BASE, "roles": ["ss", "PS"], "drug_names": ["drugA", "DRUGA "]})
    assert cfg.roles == ("PS", "SS") and cfg.drug_names == ("DRUGA",)
    assert cfg.deleted_cases == "range_end"
    assert StudyConfig.from_dict({**BASE, "dedup_rule": "none"}).deleted_cases == "ignore"
    assert cfg.to_dict() == StudyConfig.from_dict(cfg.to_dict()).to_dict()


@pytest.mark.parametrize("bad, msg", [
    ({"roles": ["PS", "X"]}, "roles desconocidos"),
    ({"dedup_rule": "demografica"}, "dedup_rule"),
    ({"date_field": "quarter", "period": ["2019-01-01", "2019-12-31"]}, "period"),
    ({"date_field": "event_dt", "period": ["2019-13-01", "2019-12-31"]}, "Fecha inválida"),
    ({"drug_names": "DRUGA"}, "lista"),
    ({"quarters": ["2019Q2", "2019Q1"]}, "vacío"),
    ({"comparador": "all"}, "desconocidas"),
    ({"filters": {"edad": [1, 2]}}, "Filtros desconocidos"),
])
def test_configuracion_invalida(bad, msg):
    with pytest.raises((StudyConfigError, ValueError), match=msg):
        StudyConfig.from_dict({**BASE, **bad})


def test_trimestres_faltantes_son_error_explicito(quarterly_dir):
    with pytest.raises(MissingDataError, match="quarterly-download"):
        run(quarterly_dir, quarters=["2011Q1", "2012Q3"])


def test_tabla_de_paises_de_laers_versionada():
    from faers_signal.quarterly.study import laers_country_map
    names, meta = laers_country_map()
    assert names["UNITED STATES"] == "US" and names["CROATIA (LOCAL NAME: HRVATSKA)"] == "HR"
    assert "EUROPEAN UNION" not in names
    assert meta["version"] == 1 and meta["names"] == 132 and len(meta["sha256"]) == 64
    assert len(set(names.values())) == len(names)  # un código por nombre
    assert all(len(c) == 2 and c.isalpha() for c in names.values())


def test_pais_original_de_laers_se_conserva(quarterly_dir):
    import duckdb
    from faers_signal.quarterly.ingest import table_path
    from faers_signal.quarterly.quarters import Quarter
    raw = duckdb.connect().execute(
        f"SELECT DISTINCT reporter_country FROM '{table_path(quarterly_dir, Quarter(2012, 3), 'demo')}' ORDER BY 1"
    ).fetchall()
    assert raw == [("European Union",), ("UNITED STATES",)]  # el Parquet no se toca
    res = run(quarterly_dir)
    assert res.details["laers_country_map"]["laers_demo_rows"] == 4


# --- aviso de publicación tardía (date_field = "init_fda_dt") ----------------------

def test_aviso_si_el_rango_termina_en_el_ultimo_trimestre_del_periodo(quarterly_dir):
    res = run(quarterly_dir, date_field="init_fda_dt")  # período por defecto: límites de quarters
    [w] = res.details["warnings"]
    assert "(2019Q1)" in w and "cargá también 2019Q2" in w and "FAQ 2" in w
    est = res.details["late_publication"]
    # En los fixtures ningún caso se publicó tarde: la estimación es 0, no "sin dato"
    assert est["late_next_quarter"] == 0 and est["estimated_missing_cases"] == 0
    assert est["received_in_last_quarter"] == 1  # 2005, recibido y publicado en 2019Q1
    assert "Aviso" in format_study(res)


def test_sin_aviso_si_el_periodo_termina_antes_del_ultimo_trimestre(quarterly_dir):
    res = run(quarterly_dir, date_field="init_fda_dt", period=["2012-10-01", "2018-12-31"])
    assert "warnings" not in res.details and "late_publication" not in res.details


def test_sin_aviso_con_otras_fechas(quarterly_dir):
    for field in ("fda_dt", "event_dt"):
        assert "warnings" not in run(quarterly_dir, date_field=field).details


def test_aviso_no_carga_el_trimestre_siguiente(quarterly_dir):
    res = run(quarterly_dir, date_field="init_fda_dt")
    assert max(i["quarter"] for i in res.inputs) == "2019Q1"  # 2019Q2 está bajado, y no se lee


def _demo_table(rows):
    import duckdb
    con = duckdb.connect()
    con.execute("CREATE TABLE demo (quarter VARCHAR, qidx INTEGER, source VARCHAR, primaryid VARCHAR, "
                "caseid VARCHAR, init_fda_dt VARCHAR)")
    con.executemany("INSERT INTO demo VALUES (?, ?, 'faers', ?, ?, ?)",
                    [(q, Quarter.parse(q).index, f"{cid}{i}", cid, init) for i, (q, cid, init) in enumerate(rows)])
    return con


def test_estimacion_de_casos_publicados_tarde():
    from faers_signal.quarterly.dedup import case_key_sql
    from faers_signal.quarterly.study import late_publication_estimate
    rows = (
        # 2019Q1: 4 a tiempo, 1 sale en 2019Q2
        [("2019Q1", f"A{i}", "20190215") for i in range(4)] + [("2019Q2", "L1", "20190320")]
        # 2019Q2: 4 a tiempo, 1 sale en 2019Q3
        + [("2019Q2", f"B{i}", "20190510") for i in range(4)] + [("2019Q3", "L2", "20190601")]
        # 2019Q3 (último cargado): 12 a tiempo; uno con versión posterior en el mismo trimestre
        + [("2019Q3", f"C{i}", "20190801") for i in range(12)] + [("2019Q3", "C0", "20190801")]
        # recibido antes del rango: no cuenta
        + [("2019Q1", "OLD", "20150101")]
    )
    est = late_publication_estimate(_demo_table(rows), case_key_sql(False), Quarter(2019, 1), Quarter(2019, 3))
    assert (est["on_time"], est["late_next_quarter"], est["received_in_last_quarter"]) == (8, 2, 12)
    assert est["late_fraction"] == pytest.approx(0.2)
    assert est["estimated_missing_cases"] == 3  # 12 * 2 / 8
    assert est["reference_quarters"] == "2019Q1–2019Q2"


def test_estimacion_imposible_con_un_solo_trimestre():
    from faers_signal.quarterly.dedup import case_key_sql
    from faers_signal.quarterly.study import late_publication_estimate
    est = late_publication_estimate(_demo_table([("2019Q3", "C1", "20190801")]), case_key_sql(False),
                                    Quarter(2019, 3), Quarter(2019, 3))
    assert est["estimated_missing_cases"] is None and est["reference_quarters"] is None
