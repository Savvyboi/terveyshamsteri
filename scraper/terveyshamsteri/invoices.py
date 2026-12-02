"""Purchase invoice data (ostolaskudata) that counties publish on avoindata.fi.

Publishing purchase invoices is voluntary for now (the Ministry of Finance is preparing a
law), so only some counties do it, usually as one CSV per year. We find the datasets through
the avoindata.fi CKAN API by title, download the CSV files and keep only a summary per year:
total, top suppliers and top account groups. The raw rows stay at the source and every
summary links to its file.

Files differ by county: delimiter, encoding, column names and number format. Columns are
found by name. A file whose columns we cannot recognise is listed with an error instead of
being guessed at.
"""

from __future__ import annotations

import csv
import io
import json
import logging
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .funding import amount, decode, fold
from .http import Fetcher

log = logging.getLogger(__name__)

CKAN = "https://avoindata.suomi.fi/data/api/3/action"
DATASET = "https://avoindata.suomi.fi/data/fi/dataset/{name}"
TOP_SUPPLIERS = 50
TOP_ACCOUNTS = 25


def find_datasets(packages: list[dict[str, Any]], county_name: str) -> list[dict[str, Any]]:
    """Datasets whose title or publisher names the county and mentions purchase invoices."""
    stem = fold(county_name)                       # "pohjois-savon hyvinvointialue"
    out = []
    for p in packages:
        title = fold(p.get("title") or (p.get("title_translated") or {}).get("fi") or p.get("name") or "")
        org = fold((p.get("organization") or {}).get("title") or "")
        if "ostolasku" not in title.replace(" ", "") and "ostolasku" not in fold(p.get("name") or "").replace("-", ""):
            continue
        if stem in title or stem in org:
            out.append(p)
    return out


def _col(head: list[str], *patterns: str) -> str | None:
    for p in patterns:
        for h in head:
            if re.search(p, fold(h)):
                return h
    return None


def summarize_rows(text: str) -> dict[str, Any]:
    """{year: {total, rows, suppliers, accounts}} from one invoice CSV."""
    text = text.lstrip("﻿")
    first = text.split("\n", 1)[0]
    delim = max((";", ",", "\t"), key=first.count)
    reader = csv.DictReader(io.StringIO(text), delimiter=delim)
    head = reader.fieldnames or []
    c_sup = _col(head, r"toimittaja.*nimi", r"toimittajan nimi", r"^toimittaja$", r"supplier", r"leverantor", r"^nimi$")
    c_yt = _col(head, r"y-?tunnus", r"business id", r"toimittaja.*tunnus")
    c_sum = _col(head, r"summa", r"euro", r"maara", r"amount", r"belopp", r"veroton", r"netto")
    c_date = _col(head, r"tositepaiv", r"paivamaara", r"pvm", r"date", r"datum", r"kirjaus", r"laskun pvm")
    c_year = _col(head, r"^vuosi$", r"year", r"^ar$")
    c_acc = _col(head, r"tili.*nimi", r"tiliryhm", r"kustannuslaji", r"^tili$", r"account", r"konto")
    if not (c_sup and c_sum and (c_date or c_year)):
        raise ValueError(f"unrecognised columns: {head[:20]}")
    years: dict[str, dict[str, Any]] = {}
    sup: dict[str, dict[tuple[str, str], list[float]]] = defaultdict(lambda: defaultdict(lambda: [0.0, 0]))
    acc: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for row in reader:
        v = amount(row.get(c_sum))
        if v is None:
            continue
        y = (row.get(c_year) or "").strip() if c_year else ""
        if not y and c_date:
            m = re.search(r"(20\d\d)", row.get(c_date) or "")
            y = m.group(1) if m else ""
        if not y:
            continue
        yr = years.setdefault(y, {"total": 0.0, "rows": 0})
        yr["total"] += v
        yr["rows"] += 1
        s = sup[y][((row.get(c_sup) or "").strip() or "?", (row.get(c_yt) or "").strip() if c_yt else "")]
        s[0] += v
        s[1] += 1
        if c_acc:
            acc[y][(row.get(c_acc) or "").strip() or "?"] += v
    for y, yr in years.items():
        yr["total"] = round(yr["total"], 2)
        yr["supplier_count"] = len(sup[y])
        yr["suppliers"] = [{"name": n, "ytunnus": t or None, "amount": round(a, 2), "invoices": c}
                           for (n, t), (a, c) in sorted(sup[y].items(), key=lambda kv: -kv[1][0])[:TOP_SUPPLIERS]]
        yr["accounts"] = [{"name": n, "amount": round(a, 2)}
                          for n, a in sorted(acc[y].items(), key=lambda kv: -kv[1])[:TOP_ACCOUNTS]]
    return years


def fetch_invoices(data_dir: Path, regions: dict[str, dict[str, Any]], fetcher: Fetcher | None = None) -> dict[str, str]:
    """Write data/invoices/{region}.json for every county that publishes invoice data."""
    fetcher = fetcher or Fetcher(delay=2.0, timeout=(20, 300))
    out_dir = data_dir / "invoices"
    out_dir.mkdir(parents=True, exist_ok=True)
    packages: list[dict[str, Any]] = []
    for q in ("ostolaskudata", "ostolaskut hyvinvointialue", "ostolasku"):
        r = fetcher.get(f"{CKAN}/package_search?q={q}&rows=1000")
        packages += r.json()["result"]["results"]
    packages = list({p["id"]: p for p in packages}.values())
    results: dict[str, str] = {}
    for rid, cfg in regions.items():
        sets = find_datasets(packages, cfg["name"]["fi"])
        path = out_dir / f"{rid}.json"
        if not sets:
            path.unlink(missing_ok=True)
            continue
        old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        old_files = {f["url"]: f for f in old.get("files", [])}
        files = []
        for p in sets:
            for res in p.get("resources", []):
                fmt = (res.get("format") or "").lower()
                url = res.get("url") or ""
                if "csv" not in fmt and not url.lower().split("?")[0].endswith(".csv"):
                    continue
                stamp = res.get("last_modified") or res.get("metadata_modified") or ""
                f = {"dataset": p.get("title"), "dataset_url": DATASET.format(name=p["name"]), "url": url,
                     "name": res.get("name"), "modified": stamp,
                     "license": p.get("license_title")}
                prev = old_files.get(url)
                if prev and prev.get("modified") == stamp and "years" in prev:
                    files.append(prev)      # unchanged since last week
                    continue
                try:
                    f["years"] = summarize_rows(decode(fetcher.get(url).content))
                except Exception as e:  # noqa: BLE001 - one bad file must not stop the rest
                    log.warning("invoice file %s failed: %s", url, e)
                    f["error"] = repr(e)[:300]
                files.append(f)
        doc = {"region": rid, "source": "https://avoindata.suomi.fi/data/fi/dataset/?q=ostolasku",
               "fetched_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(), "files": files}
        path.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        ok = sum(1 for f in files if "years" in f)
        results[rid] = f"{ok}/{len(files)} files from {len(sets)} datasets"
    return results
