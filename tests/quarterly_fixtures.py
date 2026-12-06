"""Zips trimestrales SINTÉTICOS para los tests (nunca datos reales).

Cinco trimestres chicos que imitan las mañas de los archivos reales:

  2012Q3  LAERS: ISR/CASE, MAYÚSCULAS, '$' final en cada fila, GNDR_COD,
          país del reportante con nombre completo, sin OCCR_COUNTRY.
  2012Q4  primer FAERS: archivos en minúscula, BOM en el encabezado de
          DRUG, ' rept_dt' con espacio, gndr_cod, outc_code, sin prod_ai.
  2014Q3  encabezados en MAYÚSCULAS, SEX, PROD_AI; un byte latin-1; una
          fila de REAC con columnas de más (tiene que rechazarse).
  2019Q1  carpeta ASCII/, PT en minúscula ("Eventx"), un drugname partido
          en dos líneas, lista Deleted/DELETE19Q1.txt.
  2019Q2  lista deleted/ADR19Q2DeletedCases.txt (nombre real de 2019).
  Los trimestres intermedios (2013Q1-2014Q2, 2014Q4-2018Q4) van vacíos.

Casos con historia:
  - 1001: 3 versiones en 2012Q4, 2014Q3 y 2019Q1 (gana la v3).
  - 5000: LAERS, dos ISR en 2012Q3 (gana el de FDA_DT mayor).
  - 3000: mismo número como CASE de LAERS y como CASEID de FAERS.
  - 2002: eliminado en la lista de 2019Q1; 2003: eliminado en 2019Q2.
  - 5001: caso LAERS cuyo número aparece en la lista de eliminados de FAERS.
  - 4000: misma versión (mismo primaryid) en 2014Q3 y en 2019Q1 (FAQ 29).
  - 1002: DRUGA solo como concomitante.
  - 2004: DRUGA dentro de una combinación (prod_ai 'DRUGA\\DRUGB').
  - 1004: sin fecha de evento, sin sexo ni edad.
"""

from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

DRUGA, DRUGB, DRUGC = "DRUGA", "DRUGB", "DRUGC"
X, Y, O = "EVENTX", "EVENTY", "OTHER EVENT"


@dataclass
class Case:
    pid: str
    cid: str
    ver: str | None
    fda: str
    ev: str
    sex: str
    age: str
    age_cod: str
    occp: str
    rep_country: str
    occr_country: str | None
    drugs: list[tuple] = field(default_factory=list)  # (rol, drugname, prod_ai)
    pts: list[str] = field(default_factory=list)


def _c(pid, cid, ver, fda, ev, sex, age, age_cod, occp, rc, oc, drugs, pts):
    return Case(pid, cid, ver, fda, ev, sex, age, age_cod, occp, rc, oc, drugs, pts)


CASES: dict[str, list[Case]] = {
    "2012Q3": [
        _c("5000001", "5000", None, "20120705", "20120601", "F", "50", "YR", "MD", "UNITED STATES", None,
           [("PS", DRUGA, None)], [X]),
        _c("5000002", "5000", None, "20120801", "20120601", "F", "50", "YR", "MD", "UNITED STATES", None,
           [("PS", DRUGA, None), ("C", DRUGC, None)], [X, Y]),
        _c("5000003", "5001", None, "20120710", "20120615", "M", "600", "MON", "CN", "European Union", None,
           [("PS", DRUGB, None)], [O]),
        _c("5000004", "3000", None, "20120720", "", "M", "40", "YR", "MD", "UNITED STATES", None,
           [("PS", DRUGB, None)], [X]),
    ],
    "2012Q4": [
        _c("10011", "1001", "1", "20121015", "20121001", "F", "45", "YR", "MD", "US", "US",
           [("PS", DRUGA, None)], [X]),
        _c("30001", "3000", "1", "20121020", "20120701", "M", "40", "YR", "MD", "US", "US",
           [("PS", DRUGB, None)], [O]),
        _c("10021", "1002", "1", "20121101", "201210", "F", "30", "YR", "PH", "US", "US",
           [("PS", DRUGC, None), ("C", DRUGA, None)], [X]),
        _c("10031", "1003", "1", "20121105", "2012", "M", "70", "YR", "CN", "GB", "GB",
           [("PS", DRUGB, None)], [Y]),
        _c("10041", "1004", "1", "20121110", "", "", "", "", "CN", "US", "US",
           [("PS", DRUGC, None)], [O]),
    ],
    "2014Q3": [
        _c("10012", "1001", "2", "20140801", "20121001", "F", "45", "YR", "MD", "US", "US",
           [("PS", "BRANDA", DRUGA)], [Y]),
        _c("20021", "2002", "1", "20140805", "20140701", "F", "60", "YR", "MD", "US", "US",
           [("PS", DRUGA, DRUGA)], [X]),
        _c("20031", "2003", "1", "20140810", "20140702", "M", "55", "YR", "OT", "FR", "FR",
           [("PS", DRUGB, DRUGB)], [X]),
        _c("20041", "2004", "1", "20140815", "20140703", "F", "2", "DEC", "MD", "US", "US",
           [("PS", DRUGC, DRUGC), ("SS", "COMBO", "DRUGA\\DRUGB")], [X]),
        _c("10051", "1005", "1", "20140820", "20140704", "M", "300", "MON", "CN", "JP", "JP",
           [("PS", DRUGB, DRUGB), ("C", "ACETAMINOFÉN", "ACETAMINOPHEN")], [O]),
        _c("40002", "4000", "2", "20140901", "20140705", "F", "33", "YR", "MD", "US", "US",
           [("PS", DRUGC, DRUGC)], [O]),
    ],
    "2019Q1": [
        _c("10013", "1001", "3", "20190110", "201812", "F", "46", "YR", "MD", "US", "US",
           [("PS", DRUGA, DRUGA)], ["Eventx"]),
        _c("40002", "4000", "2", "20140901", "20140705", "F", "33", "YR", "MD", "US", "US",
           [("PS", DRUGC, DRUGC)], [Y]),
        _c("20051", "2005", "1", "20190115", "20190101", "M", "80", "YR", "MD", "US", "US",
           [("PS", "DRUGA\n 10MG", DRUGA)], [O]),
    ],
    "2019Q2": [
        _c("20061", "2006", "1", "20190410", "20190401", "F", "20", "YR", "MD", "US", "US",
           [("PS", DRUGC, DRUGC)], [Y]),
    ],
}
DELETED = {"2019Q1": ["2002", "5001"], "2019Q2": ["2003"]}


def _all_quarters(start="2012Q3", end="2019Q2"):
    y, q = int(start[:4]), int(start[-1])
    out = []
    while f"{y}Q{q}" <= end:
        out.append(f"{y}Q{q}")
        y, q = (y + 1, 1) if q == 4 else (y, q + 1)
    return out


# Los trimestres sin casos van igual (solo encabezados): un rango exige
# todos los trimestres intermedios.
QUARTERS = _all_quarters()

LAERS_DEMO = ("ISR CASE I_F_COD FOLL_SEQ IMAGE EVENT_DT MFR_DT FDA_DT REPT_COD MFR_NUM MFR_SNDR AGE "
              "AGE_COD GNDR_COD E_SUB WT WT_COD REPT_DT OCCP_COD DEATH_DT TO_MFR CONFID REPORTER_COUNTRY").split()
LAERS_DRUG = "ISR DRUG_SEQ ROLE_COD DRUGNAME VAL_VBM ROUTE DOSE_VBM DECHAL RECHAL LOT_NUM EXP_DT NDA_NUM".split()
F12_DEMO = ("primaryid caseid caseversion i_f_code event_dt mfr_dt init_fda_dt fda_dt rept_cod mfr_num "
            "mfr_sndr age age_cod gndr_cod e_sub wt wt_cod |rept_dt to_mfr occp_cod reporter_country "
            "occr_country").replace("|", " |").split()
F12_DRUG = ("primaryid caseid drug_seq role_cod drugname val_vbm route dose_vbm cum_dose_chr cum_dose_unit "
            "dechal rechal lot_nbr exp_dt nda_num dose_amt dose_unit dose_form dose_freq").split()
F14_DEMO = ("primaryid caseid caseversion i_f_code event_dt mfr_dt init_fda_dt fda_dt rept_cod auth_num "
            "mfr_num mfr_sndr lit_ref age age_cod age_grp sex e_sub wt wt_cod rept_dt to_mfr occp_cod "
            "reporter_country occr_country").split()
F14_DRUG = ("primaryid caseid drug_seq role_cod drugname prod_ai val_vbm route dose_vbm cum_dose_chr "
            "cum_dose_unit dechal rechal lot_num exp_dt nda_num dose_amt dose_unit dose_form dose_freq").split()


def _row(header: list[str], values: dict[str, str]) -> str:
    return "$".join(values.get(h.strip(" |").lower(), "") for h in header)


def _first_fda_dt(cid: str) -> str:
    """INIT_FDA_DT de FAERS: el FDA_DT de la primera versión del caso (LAERS no la tiene)."""
    return min((c.fda for q, cases in CASES.items() if q != "2012Q3" for c in cases if c.cid == cid), default="")


def _demo_values(c: Case) -> dict[str, str]:
    return {
        "isr": c.pid, "case": c.cid, "primaryid": c.pid, "caseid": c.cid, "caseversion": c.ver or "",
        "i_f_code": "F" if (c.ver or "1") != "1" else "I", "i_f_cod": "I", "event_dt": c.ev,
        "fda_dt": c.fda, "init_fda_dt": _first_fda_dt(c.cid), "rept_cod": "EXP", "age": c.age, "age_cod": c.age_cod,
        "sex": c.sex, "gndr_cod": c.sex, "occp_cod": c.occp, "reporter_country": c.rep_country,
        "occr_country": c.occr_country or "", "rept_dt": c.fda,
    }


def build_zip(quarter: str) -> bytes:
    cases = CASES.get(quarter, [])
    files: dict[str, bytes] = {}
    yy = quarter[2:]
    if quarter == "2012Q3":
        demo = ["$".join(LAERS_DEMO)] + [_row(LAERS_DEMO, _demo_values(c)) + "$" for c in cases]
        drug = ["$".join(LAERS_DRUG)] + [
            _row(LAERS_DRUG, {"isr": c.pid, "drug_seq": f"{c.pid}{i}", "role_cod": r, "drugname": n}) + "$"
            for c in cases for i, (r, n, _ai) in enumerate(c.drugs, 1)]
        reac = ["ISR$PT"] + [f"{c.pid}${pt}$" for c in cases for pt in c.pts]
        base = f"ascii/{{}}{yy}.TXT"
        names = {t: base.format(t.upper()) for t in ("demo", "drug", "reac")}
        enc = "ascii"
    else:
        early = quarter == "2012Q4"
        dh, rh = (F12_DEMO, F12_DRUG) if early else (F14_DEMO, F14_DRUG)
        demo = ["$".join(h.replace("|", " ") for h in dh)] + [_row(dh, _demo_values(c)) for c in cases]
        drug = ["$".join(rh)] + [
            _row(rh, {"primaryid": c.pid, "caseid": c.cid, "drug_seq": str(i), "role_cod": r,
                      "drugname": n, "prod_ai": ai or ""})
            for c in cases for i, (r, n, ai) in enumerate(c.drugs, 1)]
        reac_h = "primaryid$caseid$pt" + ("" if early else "$drug_rec_act")
        reac = [reac_h] + [f"{c.pid}${c.cid}${pt}" + ("" if early else "$") for c in cases for pt in c.pts]
        if quarter == "2014Q3":
            demo[0], drug[0], reac[0] = demo[0].upper(), drug[0].upper(), reac[0].upper()
            reac.append("99999$9999$EVENTX$$columna$de$mas")  # tiene que rechazarse
        if early:
            names = {t: f"ascii/{t}{yy.lower()}.txt" for t in ("demo", "drug", "reac", "outc")}
            files[names["outc"]] = ("primaryid$caseid$outc_code\n" + "".join(
                f"{c.pid}${c.cid}$OT\n" for c in cases)).encode()
        else:
            folder = "ASCII" if quarter >= "2019" else "ascii"
            names = {t: f"{folder}/{t.upper()}{yy}.txt" for t in ("demo", "drug", "reac")}
        enc = "latin-1"
    files[names["demo"]] = ("\n".join(demo) + "\n").encode(enc)
    drug_bytes = ("\r\n".join(drug) + "\r\n").encode(enc)
    if quarter == "2012Q4":
        drug_bytes = b"\xef\xbb\xbf" + drug_bytes
    files[names["drug"]] = drug_bytes
    files[names["reac"]] = ("\n".join(reac) + "\n").encode(enc)
    if quarter in DELETED:
        # Los dos estilos de nombre reales: deleted/ADR19Q2DeletedCases.txt (2019)
        # y Deleted/DELETE26Q3.txt (2026), con CRLF o con una línea en blanco inicial
        if quarter == "2019Q2":
            files[f"deleted/ADR{yy}DeletedCases.txt"] = ("\r\n".join(DELETED[quarter]) + "\r\n").encode()
        else:
            files[f"Deleted/DELETE{yy}.txt"] = (" \n" + "\n".join(DELETED[quarter]) + "\n").encode()
    files["ASC_NTS.pdf"] = b"%PDF sintetico"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return buf.getvalue()


def build_data_dir(data_dir: Path, quarters=QUARTERS) -> Path:
    """Escribe los zips y un manifiesto válido, como si se hubieran bajado."""
    from faers_signal.quarterly.download import RAW, save_manifest, sha256_file

    raw = Path(data_dir) / RAW
    raw.mkdir(parents=True, exist_ok=True)
    manifest = {"version": 1, "files": {}}
    for q in quarters:
        prefix = "aers" if q <= "2012Q3" else "faers"
        name = f"{prefix}_ascii_{q.lower()}.zip"
        path = raw / name
        path.write_bytes(build_zip(q))
        manifest["files"][name] = {"quarter": q, "url": f"https://example.invalid/{name}",
                                   "size": path.stat().st_size, "sha256": sha256_file(path),
                                   "downloaded_at": "2026-12-06T00:00:00+00:00"}
    save_manifest(data_dir, manifest)
    return Path(data_dir)
