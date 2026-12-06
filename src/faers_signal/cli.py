"""Línea de comandos.

    faers-signal pairs --drug nsaids --event MELAENA --event gastric_ulcer
    faers-signal pairs --drug infliximab --top 10
    faers-signal class-sensitivity --drug tnf_inhibitors --event tuberculosis

Archivos trimestrales ASCII de la FDA (segunda fuente de datos):

    faers-signal quarterly-download --from 2014Q3 --to 2023Q4
    faers-signal quarterly-ingest   --from 2014Q3 --to 2023Q4
    faers-signal quarterly-verify
    faers-signal quarterly-study --config estudio.toml
    faers-signal quarterly-study --replay salida/estudio.run.json

Por compatibilidad, sin subcomando se asume `pairs`.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from .event_groups import load_event_groups, resolve_event
from .groups import DRUG_GROUPS, resolve_drugs
from .nonclinical import ALL_NON_CLINICAL, is_non_clinical
from .openfda import (
    DRUG_ROLES,
    ApiKeyMissingError,
    OpenFDAClient,
    RoleNotFeasibleError,
    estimate,
    format_duration,
)
from .report import (
    format_class,
    format_pair,
    format_study,
    write_class_csv,
    write_class_markdown,
    write_csv,
    write_markdown,
    write_ranking_csv,
    write_study_csv,
    write_study_markdown,
)
from .sensitivity import DEFAULT_MIN_CASES, class_sensitivity
from .signals import analyze
from .table import InvalidTableError

DEFAULT_CACHE = Path.home() / ".cache" / "faers-signal"
COMMANDS = ("pairs", "class-sensitivity", "quarterly-download", "quarterly-ingest",
            "quarterly-verify", "quarterly-study")


def _common(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--drug", required=True,
        help="Nombre genérico, varios separados por coma, o una clase: "
        + ", ".join(DRUG_GROUPS),
    )
    p.add_argument(
        "--drug-role", choices=DRUG_ROLES, default="any",
        help="any: la droga cuenta en cualquier rol (default). suspect: solo "
        "como sospechosa; recorre todos los reportes de la droga y exige una "
        "API key en la variable de entorno OPENFDA_API_KEY (ver README)",
    )
    p.add_argument(
        "--max-download", type=int, default=2_000_000, metavar="N",
        help="Tope de reportes a recorrer con --drug-role suspect (default 2000000, "
        "~1 h 25 min con key). Una corrida cortada se retoma al repetir el comando.",
    )
    p.add_argument("--out-dir", type=Path, default=Path("salida"), help="Carpeta de salida (default: salida/)")
    p.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE, help=f"Caché de respuestas (default: {DEFAULT_CACHE})")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--refresh", action="store_true", help="Ignorar la caché y consultar la API real")
    mode.add_argument("--offline", action="store_true", help="Usar solo la caché, sin red")


EVENT_HELP = "Preferred Term de MedDRA o nombre de grupo. Grupos: "


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="faers-signal",
        description="Detección de señales de desproporcionalidad en FAERS (openFDA o archivos trimestrales ASCII). "
        "La desproporcionalidad NO es causalidad.",
    )
    sub = p.add_subparsers(dest="command", required=True)

    pairs = sub.add_parser("pairs", help="Tabla 2x2, estadísticas y criterios por par droga-evento")
    _common(pairs)
    g = pairs.add_mutually_exclusive_group(required=True)
    g.add_argument("--event", action="append", help=EVENT_HELP + ", ".join(load_event_groups()) + " (repetible)")
    g.add_argument("--top", type=int, metavar="N", help="Los N eventos clínicos más reportados con la droga")
    pairs.add_argument(
        "--include-non-clinical", action="store_true",
        help="En --top, no excluir términos no clínicos (OFF LABEL USE, DRUG "
        "INEFFECTIVE, ...). Siempre se marcan en la columna non_clinical.",
    )

    cls = sub.add_parser(
        "class-sensitivity",
        help="PRR de la clase completa vs cada droga por separado",
    )
    _common(cls)
    cls.add_argument("--event", required=True, help=EVENT_HELP + ", ".join(load_event_groups()))
    cls.add_argument(
        "--min-cases", type=int, default=DEFAULT_MIN_CASES, metavar="N",
        help=f"Piso de casos (a) para el cociente máx/mín principal (default {DEFAULT_MIN_CASES}). "
        "El cociente con todos los miembros se informa siempre.",
    )

    _quarterly(sub)
    return p


def _quarterly(sub) -> None:
    data_help = ("Directorio de los archivos trimestrales, FUERA del repo (default: variable de "
                 "entorno FAERS_DATA_DIR o ~/.local/share/faers-signal/quarterly)")

    def rng(parser, required=True):
        parser.add_argument("--from", dest="q_from", required=required, metavar="AAAAQn",
                            help="Primer trimestre, por ejemplo 2014Q3")
        parser.add_argument("--to", dest="q_to", required=required, metavar="AAAAQn",
                            help="Último trimestre, incluido")
        parser.add_argument("--data-dir", type=Path, default=None, help=data_help)

    dl = sub.add_parser("quarterly-download", help="Bajar los zip trimestrales ASCII de la FDA (idempotente)")
    rng(dl)
    ing = sub.add_parser("quarterly-ingest", help="Pasar los zip bajados a Parquet con columnas canónicas")
    rng(ing)
    ing.add_argument("--force", action="store_true", help="Rehacer aunque ya estén ingeridos")
    ver = sub.add_parser("quarterly-verify", help="Recalcular tamaño y sha256 de los zip del manifiesto")
    rng(ver, required=False)
    st = sub.add_parser("quarterly-study", help="Tabla 2x2 y métricas desde una configuración TOML")
    src = st.add_mutually_exclusive_group(required=True)
    src.add_argument("--config", type=Path, help="Configuración del estudio (TOML; ver README)")
    src.add_argument("--replay", type=Path, help="Repetir un cálculo desde su registro .run.json")
    st.add_argument("--data-dir", type=Path, default=None, help=data_help)
    st.add_argument("--out-dir", type=Path, default=Path("salida"), help="Carpeta de salida (default: salida/)")


def _quarters_arg(args):
    from .quarterly.quarters import quarter_range

    if args.q_from is None and args.q_to is None:
        return None
    if args.q_from is None or args.q_to is None:
        raise ValueError("--from y --to van juntos")
    return quarter_range(args.q_from, args.q_to)


def run_quarterly(args) -> int:
    from .quarterly.download import download_quarters, resolve_data_dir, verify
    from .quarterly.ingest import ingest_quarters
    from .quarterly.provenance import replay, write_run
    from .quarterly.study import StudyConfig, compute_table

    data_dir = resolve_data_dir(args.data_dir)
    if args.command == "quarterly-download":
        print(f"Directorio de datos: {data_dir}")
        download_quarters(data_dir, _quarters_arg(args))
        return 0
    if args.command == "quarterly-ingest":
        ingest_quarters(data_dir, _quarters_arg(args), force=args.force)
        return 0
    if args.command == "quarterly-verify":
        problems = verify(data_dir, _quarters_arg(args))
        for pr in problems:
            print(f"[problema] {pr}", file=sys.stderr)
        print("Manifiesto verificado: sin problemas." if not problems else f"{len(problems)} problemas.")
        return 1 if problems else 0

    if args.replay:
        res = replay(args.replay, data_dir)
        stem = args.replay.name.removesuffix(".run.json") + "_replay"
        print(f"Replay de {args.replay}: mismos datos de entrada (hash) y mismos conteos.")
    else:
        res = compute_table(data_dir, StudyConfig.from_toml(args.config))
        stem = args.config.stem
    print(format_study(res), end="\n\n")
    run_path = write_run(res.provenance, args.out_dir / f"{stem}.run.json")
    csv_path = write_study_csv(res, args.out_dir / f"{stem}.csv")
    md_path = write_study_markdown(res, args.out_dir / f"{stem}.md")
    print(f"Escrito: {csv_path}\nEscrito: {md_path}\nEscrito: {run_path}")
    return 0


def _progress_printer():
    """Progreso de las recorridas del modo suspect, por stderr."""
    tty = sys.stderr.isatty()
    last = [0.0]

    def show(p: dict) -> None:
        seen, expected = p["seen"], p["expected"]
        now = time.monotonic()
        if seen == p["resumed_from"]:
            msg = f"[rol] {p['label']}: recorriendo {estimate(expected - seen)}"
            if seen:
                msg += f" (se retoma desde {seen:,} ya contados)"
        elif seen >= expected or now - last[0] >= (2 if tty else 30):
            msg = f"[rol] {p['label']}: {seen:,}/{expected:,} ({100 * seen / expected:.1f} %)"
            if p["rate"]:
                msg += f" · {p['rate']:,.0f} reportes/s · faltan ~{format_duration(p['eta'])}"
            if p.get("page_size") and p["page_size"] < 1000:
                msg += f" · páginas de {p['page_size']} (tramo pesado)"
        else:
            return
        last[0] = now
        print(msg, file=sys.stderr, flush=True)

    return show


def _client(args) -> OpenFDAClient:
    mode = "refresh" if args.refresh else "offline" if args.offline else "cache"
    # La API key se lee SOLO de la variable de entorno OPENFDA_API_KEY.
    return OpenFDAClient(args.cache_dir, mode=mode, max_reports=args.max_download,
                         progress=_progress_printer())


def _stem(prefix: str, *parts: str) -> str:
    clean = [p.strip().replace(",", "+").replace(" ", "-") for p in parts]
    return "_".join([prefix, *clean])


def run_pairs(args) -> int:
    client = _client(args)
    drugs = resolve_drugs(args.drug)
    label = args.drug.strip()
    ranking, excluded_nc = [], []
    if args.event:
        events = args.event
    else:
        # Pedimos de más para que, tras excluir los no clínicos, queden N.
        # Sin API key openFDA acepta hasta 100 términos en un `count`.
        fetch_n = args.top if args.include_non_clinical else min(args.top + len(ALL_NON_CLINICAL), 100)
        events = []
        for rank, (term, count) in enumerate(client.top_events(drugs, max(fetch_n, args.top)), 1):
            nc = is_non_clinical(term)
            include = len(events) < args.top and (args.include_non_clinical or not nc)
            if include:
                events.append(term)
            elif nc and len(events) < args.top:
                excluded_nc.append((term, count))
            ranking.append({"rank": rank, "term": term, "count": count,
                            "non_clinical": nc, "included": include})
        for term, count in excluded_nc:
            print(f"[no clínico, excluido del ranking] {term} ({count:,} reportes)", file=sys.stderr)
        if len(events) < args.top:
            print(f"Aviso: solo {len(events)} eventos clínicos entre los primeros "
                  f"{len(ranking)} términos.", file=sys.stderr)

    results, skipped = [], []
    for event in events:
        event_label, terms = resolve_event(event)
        try:
            table = client.table(drugs, terms, drug_role=args.drug_role)
        except ApiKeyMissingError:
            raise
        except (InvalidTableError, RoleNotFeasibleError) as exc:
            skipped.append((label, event_label, str(exc)))
            continue
        nc = any(is_non_clinical(t) for t in terms)
        if nc and args.event:
            print(f"Aviso: {event_label} no es un evento adverso clínico; se analiza "
                  "igual porque se pidió explícitamente.", file=sys.stderr)
        results.append(analyze(table, label, event_label, args.drug_role, terms, nc))

    for r in results:
        print(format_pair(r), end="\n\n")
    for d, e, why in skipped:
        print(f"[no calculable] {d} — {e}: {why}", file=sys.stderr)

    if not results:
        print("Ningún par pudo calcularse.", file=sys.stderr)
        return 1

    stem = _stem("faers", label)
    csv_path = write_csv(results, args.out_dir / f"{stem}.csv")
    md_path = write_markdown(
        results,
        args.out_dir / f"{stem}.md",
        skipped,
        source_note=f"Drogas consultadas: {', '.join(drugs)}.",
        excluded_non_clinical=excluded_nc,
    )
    print(f"Escrito: {csv_path}\nEscrito: {md_path}")
    if ranking:
        rk = write_ranking_csv(ranking, args.out_dir / f"{stem}_ranking.csv")
        print(f"Escrito: {rk}")
    return 0


def run_class_sensitivity(args) -> int:
    client = _client(args)
    drugs = resolve_drugs(args.drug)
    event_label, terms = resolve_event(args.event)
    try:
        s = class_sensitivity(
            client, drugs, terms,
            class_label=args.drug.strip(), event_label=event_label, drug_role=args.drug_role,
            min_cases=args.min_cases,
        )
    except ApiKeyMissingError:
        raise
    except (InvalidTableError, RoleNotFeasibleError, ValueError) as exc:
        print(f"No se pudo calcular la sensibilidad de clase: {exc}", file=sys.stderr)
        return 1
    print(format_class(s), end="\n\n")
    stem = _stem("class", args.drug, event_label)
    csv_path = write_class_csv(s, args.out_dir / f"{stem}.csv")
    md_path = write_class_markdown(s, args.out_dir / f"{stem}.md")
    print(f"Escrito: {csv_path}\nEscrito: {md_path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] not in COMMANDS and argv[0] not in ("-h", "--help"):
        argv.insert(0, "pairs")  # compatibilidad: sin subcomando = pairs
    args = build_parser().parse_args(argv)
    if args.command.startswith("quarterly-"):
        from .quarterly.download import DataDirError, DownloadError
        from .quarterly.ingest import IngestError, MissingDataError
        from .quarterly.provenance import ReplayError
        from .quarterly.quarters import QuarterError
        from .quarterly.study import StudyConfigError

        try:
            return run_quarterly(args)
        except (DataDirError, DownloadError, IngestError, MissingDataError, ReplayError,
                QuarterError, StudyConfigError, ValueError, FileNotFoundError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
    try:
        if args.command == "class-sensitivity":
            return run_class_sensitivity(args)
        return run_pairs(args)
    except ApiKeyMissingError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nInterrumpido. Los conteos hechos quedaron en un punto de control: "
              "repetí el mismo comando para retomar.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
