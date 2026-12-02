"""Command line entry point.

  python -m terveyshamsteri regions [--runner local] # JSON list of enabled region ids (CI matrix)
  python -m terveyshamsteri scrape pirkanmaa --data ../data [--max-meetings 5]
  python -m terveyshamsteri index --data ../data     # write regions.json + status.json
  python -m terveyshamsteri reextract --data ../data # re-derive decisions and votes of stored meetings
  python -m terveyshamsteri elections --data ../data [--region kainuu] [--refresh]
  python -m terveyshamsteri finances --data ../data [--region kainuu]
  python -m terveyshamsteri funding --data ../data      # campaign funding, aluevaalit 2025
  python -m terveyshamsteri indicators --data ../data   # Sotkanet health and welfare indicators
  python -m terveyshamsteri procurement --data ../data [--region kainuu]  # Hilma (HILMA_API_KEY) and TED
  python -m terveyshamsteri invoices --data ../data     # purchase invoices on avoindata.fi
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from .config import load_regions
from .elections import fetch_elections
from .finances import fetch_finances, fetch_population
from .funding import fetch_funding
from .index import build_index
from .indicators import fetch_indicators
from .invoices import fetch_invoices
from .procurement import fetch_procurement
from .run import reextract_votes, scrape_region


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="terveyshamsteri")
    ap.add_argument("--regions-dir", type=Path, default=Path(__file__).resolve().parents[2] / "regions")
    sub = ap.add_subparsers(dest="cmd", required=True)

    rg = sub.add_parser("regions", help="print enabled region ids as JSON")
    rg.add_argument("--runner", choices=("cloud", "local"), default="cloud",
                    help="cloud: regions GitHub's servers can reach; local: regions with `runner: local`")

    sc = sub.add_parser("scrape", help="scrape one region")
    sc.add_argument("region")
    sc.add_argument("--data", type=Path, required=True)
    sc.add_argument("--since")
    sc.add_argument("--max-meetings", type=int)
    sc.add_argument("--max-minutes", type=float)
    sc.add_argument("--refresh", action="store_true", help="refetch every meeting")
    sc.add_argument("--delay", type=float, default=1.0, help="seconds between requests per host")

    ix = sub.add_parser("index", help="write regions.json and status.json")
    ix.add_argument("--data", type=Path, required=True)

    rx = sub.add_parser("reextract", help="re-derive decisions and votes of stored meetings")
    rx.add_argument("--data", type=Path, required=True)

    el = sub.add_parser("elections", help="fetch 2025 regional election results")
    el.add_argument("--data", type=Path, required=True)
    el.add_argument("--region", action="append", help="only these regions (repeatable)")
    el.add_argument("--refresh", action="store_true", help="refetch counties already on disk")

    fi = sub.add_parser("finances", help="fetch county finances from the State Treasury")
    fi.add_argument("--data", type=Path, required=True)
    fi.add_argument("--region", action="append", help="only these regions (repeatable)")

    for name, help_ in (("funding", "fetch campaign funding disclosures (aluevaalit 2025)"),
                        ("indicators", "fetch health and welfare indicators from Sotkanet"),
                        ("procurement", "fetch procurement notices from Hilma and TED"),
                        ("invoices", "fetch purchase invoice summaries from avoindata.fi")):
        x = sub.add_parser(name, help=help_)
        x.add_argument("--data", type=Path, required=True)
        x.add_argument("--region", action="append", help="only these regions (procurement only)")

    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    regions = load_regions(args.regions_dir)

    if args.cmd == "regions":
        print(json.dumps([r["id"] for r in regions.values()
                          if r.get("enabled") and r.get("runner", "cloud") == args.runner]))
        return 0
    if args.cmd == "scrape":
        status = scrape_region(regions[args.region], args.data, since=args.since,
                               max_meetings=args.max_meetings, max_minutes=args.max_minutes,
                               refresh=args.refresh, delay=args.delay)
        print(json.dumps(status, ensure_ascii=False, indent=1))
        return 0 if status["result"] in ("ok", "partial", "blocked", "not-implemented") else 1
    if args.cmd == "reextract":
        print(json.dumps(reextract_votes(args.data, regions)))
        return 0
    if args.cmd == "elections":
        results = fetch_elections(args.data, regions=args.region, refresh=args.refresh)
        print(json.dumps(results, ensure_ascii=False, indent=1))
        return 0 if any(not v.startswith("error") for v in results.values()) else 1
    if args.cmd == "finances":
        try:
            results = fetch_finances(args.data, regions=args.region)
        except Exception as e:  # noqa: BLE001 - the State Treasury API is sometimes unreachable
            # The files from the previous run stay in place, so the site keeps last week's
            # figures. Warn instead of failing the whole weekly run.
            logging.exception("finances failed")
            print(f"::warning title=Finances not updated::{e!r}")
            results = {"finances": f"kept previous data: {e!r}"}
        try:
            pop = fetch_population(args.data)
            results["population"] = f"ok ({len(pop['regions'])} counties)"
        except Exception as e:  # noqa: BLE001 - population is optional context
            logging.exception("population failed")
            results["population"] = f"error: {e!r}"
        print(json.dumps(results, ensure_ascii=False, indent=1))
        return 0 if any(not v.startswith("error") for v in results.values()) else 1
    if args.cmd in ("funding", "indicators", "procurement", "invoices"):
        # These sources add context to the minutes. When one fails, the previous week's files
        # stay in place and the run goes on with a warning.
        try:
            if args.cmd == "funding":
                results = fetch_funding(args.data, regions)
            elif args.cmd == "indicators":
                results = fetch_indicators(args.data, regions)
            elif args.cmd == "procurement":
                results = fetch_procurement(args.data, regions, only=args.region)
            else:
                results = fetch_invoices(args.data, regions)
        except Exception as e:  # noqa: BLE001
            logging.exception("%s failed", args.cmd)
            print(f"::warning title={args.cmd} not updated::{e!r}")
            results = {args.cmd: f"kept previous data: {e!r}"}
        print(json.dumps(results, ensure_ascii=False, indent=1))
        for k, v in results.items():
            if "error" in v or "not found" in v:
                print(f"::notice title={args.cmd} {k}::{v[:300]}")
        return 0
    if args.cmd == "index":
        build_index(regions, args.data)
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
