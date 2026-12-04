"""Línea de comandos.

    faers-signal --drug nsaids --event MELAENA --event "GASTRIC ULCER"
    faers-signal --drug infliximab --top 10
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .event_groups import load_event_groups, resolve_event
from .groups import DRUG_GROUPS, resolve_drugs
from .openfda import DRUG_ROLES, OpenFDAClient, RoleNotFeasibleError
from .report import format_pair, write_csv, write_markdown
from .signals import analyze
from .table import InvalidTableError

DEFAULT_CACHE = Path.home() / ".cache" / "faers-signal"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="faers-signal",
        description="Detección de señales de desproporcionalidad en FAERS (openFDA). "
        "La desproporcionalidad NO es causalidad.",
    )
    p.add_argument(
        "--drug", required=True,
        help="Nombre genérico, varios separados por coma, o una clase: "
        + ", ".join(DRUG_GROUPS),
    )
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument(
        "--event", action="append",
        help="Preferred Term de MedDRA o nombre de grupo (repetible). Grupos: "
        + ", ".join(load_event_groups()),
    )
    g.add_argument("--top", type=int, metavar="N", help="Los N eventos más reportados con la droga")
    p.add_argument("--out-dir", type=Path, default=Path("salida"), help="Carpeta de salida (default: salida/)")
    p.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE, help=f"Caché de respuestas (default: {DEFAULT_CACHE})")
    p.add_argument(
        "--drug-role", choices=DRUG_ROLES, default="any",
        help="any: la droga cuenta en cualquier rol (default). suspect: solo "
        "como sospechosa; exige descargar los reportes (ver NOTAS.md)",
    )
    p.add_argument(
        "--max-download", type=int, default=20_000, metavar="N",
        help="Tope de reportes a descargar con --drug-role suspect (default 20000)",
    )
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--refresh", action="store_true", help="Ignorar la caché y consultar la API real")
    mode.add_argument("--offline", action="store_true", help="Usar solo la caché, sin red")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    mode = "refresh" if args.refresh else "offline" if args.offline else "cache"
    client = OpenFDAClient(args.cache_dir, mode=mode, max_reports=args.max_download)

    drugs = resolve_drugs(args.drug)
    label = args.drug.strip()
    events = args.event if args.event else [t for t, _ in client.top_events(drugs, args.top)]

    results, skipped = [], []
    for event in events:
        event_label, terms = resolve_event(event)
        try:
            table = client.table(drugs, terms, drug_role=args.drug_role)
        except (InvalidTableError, RoleNotFeasibleError) as exc:
            skipped.append((label, event_label, str(exc)))
            continue
        results.append(analyze(table, label, event_label, args.drug_role, terms))

    for r in results:
        print(format_pair(r), end="\n\n")
    for d, e, why in skipped:
        print(f"[no calculable] {d} — {e}: {why}", file=sys.stderr)

    if not results:
        print("Ningún par pudo calcularse.", file=sys.stderr)
        return 1

    stem = "_".join(["faers", label.replace(",", "+").replace(" ", "-")])
    csv_path = write_csv(results, args.out_dir / f"{stem}.csv")
    md_path = write_markdown(
        results,
        args.out_dir / f"{stem}.md",
        skipped,
        source_note=f"Drogas consultadas: {', '.join(drugs)}.",
    )
    print(f"Escrito: {csv_path}\nEscrito: {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
