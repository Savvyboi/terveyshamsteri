"""Campaign funding disclosures of the 2025 regional elections.

Every elected councillor and deputy must report what their campaign cost and how it was
funded to the National Audit Office (VTV), which publishes the reports as CSV files on
vaalirahoitusvalvonta.fi. We use three of them:

- E_VI: the disclosures that elected councillors and deputies must file (final reports),
- E_JI: disclosures filed late (jälki-ilmoitukset), which replace or add to E_VI,
- RAHOITUSRIVIT_E_VI: one row per donor whose support must be itemised (1 500 € or more).

The files are semicolon separated, every field wrapped in single quotes, amounts with a
decimal comma and sometimes a space as thousands separator. Column names have their
umlauts folded to ASCII. We match columns by name, not position, so a reordered file
still parses.
"""

from __future__ import annotations

import csv
import io
import json
import logging
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

from .http import Fetcher

log = logging.getLogger(__name__)

PAGE = ("https://www.vaalirahoitusvalvonta.fi/fi/index/vaalirahoitus/haetietoavaalirahoitusilmoituksista/"
        "tutkitietoaineistoja.html")
DIR = ("https://www.vaalirahoitusvalvonta.fi/fi/index/vaalirahoitus/haetietoavaalirahoitusilmoituksista/"
       "tutkitietoaineistoja/aluevaalit2025/")
FILES = {"final": "E_VI_aluevaalit2025.csv", "late": "E_JI_aluevaalit2025.csv",
         "donors": "RAHOITUSRIVIT_E_VI_aluevaalit2025.csv", "late_donors": "RAHOITUSRIVIT_E_JI_aluevaalit2025.csv"}
ELECTION = "aluevaalit-2025"


def fold(s: str) -> str:
    """Lower case, umlauts folded and whitespace collapsed, for matching names and headers."""
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip().lower()


def amount(v: str | None) -> float | None:
    """'3 094,00' -> 3094.0; '', '-' and other non-numbers -> None."""
    if v is None:
        return None
    s = re.sub(r"[\s '€]", "", v).replace(",", ".")
    if not s or s == "-":
        return None
    try:
        return round(float(s), 2)
    except ValueError:
        return None


def decode(b: bytes) -> str:
    try:
        return b.decode("utf-8-sig")
    except UnicodeDecodeError:
        return b.decode("cp1252", errors="replace")


def read_csv(text: str) -> list[dict[str, str]]:
    text = text.lstrip("﻿")
    first = text.split("\n", 1)[0]
    delim = ";" if first.count(";") >= first.count(",") else ","
    quote = "'" if first.startswith("'") else '"'
    rows = list(csv.reader(io.StringIO(text), delimiter=delim, quotechar=quote))
    if not rows:
        return []
    head = [h.strip() for h in rows[0]]
    return [{h: (c.strip() if c else "") for h, c in zip(head, r)} for r in rows[1:] if any(c.strip() for c in r)]


def _col(head: list[str], *words: str, exclude: tuple[str, ...] = ()) -> str | None:
    for h in head:
        f = fold(h)
        if all(w in f for w in words) and not any(x in f for x in exclude):
            return h
    return None


def parse_disclosures(rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    """One dict per disclosure: who, which county, totals and the cost and funding lines."""
    if not rows:
        return []
    head = list(rows[0].keys())
    c_num = _col(head, "ehdokasnumero")
    c_first, c_last = _col(head, "etunim"), _col(head, "sukunimi")
    c_area = _col(head, "vaalipiiri") or _col(head, "hyvinvointialue") or _col(head, "kunta")
    c_party = _col(head, "puolue")
    c_title = _col(head, "ammatti") or _col(head, "arvo")
    c_filed, c_edited = _col(head, "saapumis"), _col(head, "muokkaus")
    c_costs = _col(head, "kulut yhteensa")
    c_funding = _col(head, "rahoitus yhteensa")
    c_group = _col(head, "tukiryhma")
    # Cost lines sit between the cost total and the funding total; funding lines are the
    # columns numbered 2.1 to 2.8, minus their "not included" flags and free-text fields.
    i_costs = head.index(c_costs) if c_costs else -1
    i_funding = head.index(c_funding) if c_funding else len(head)
    cost_cols = [h for h in head[i_costs + 1:i_funding] if c_costs and not re.match(r"^\s*\d", h)]
    fund_cols = [h for h in head if re.match(r"^\s*2\.\d", h) and not re.search(r"ei sisall|lisatieto|teksti", fold(h))]
    out = []
    for r in rows:
        first, last = r.get(c_first or "", ""), r.get(c_last or "", "")
        if not (first or last):
            continue
        out.append({
            "number": r.get(c_num or "") or None,
            "first_names": first, "surname": last,
            "name": f"{first} {last}".strip(),
            "area": r.get(c_area or "", ""),
            "party": r.get(c_party or "", ""),
            "title": r.get(c_title or "", "") or None,
            "support_group": r.get(c_group or "", "") or None,
            "filed": r.get(c_filed or "", "") or None,
            "edited": r.get(c_edited or "", "") or None,
            "costs_total": amount(r.get(c_costs or "")),
            "funding_total": amount(r.get(c_funding or "")),
            "costs": [[h.strip(), v] for h in cost_cols if (v := amount(r.get(h))) not in (None, 0)],
            "funding": [[re.sub(r"\s+", " ", h).strip(), v] for h in fund_cols if (v := amount(r.get(h))) not in (None, 0)],
        })
    return out


def parse_donors(rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Itemised donors. The layout of this file is less settled, so we keep the candidate
    number, the donor's name, the amount and the funding category if we can find them."""
    if not rows:
        return []
    head = list(rows[0].keys())
    c_num = _col(head, "ehdokasnumero")
    c_first, c_last = _col(head, "etunim"), _col(head, "sukunimi")
    c_donor = (_col(head, "tukija", "nimi") or _col(head, "antaja") or _col(head, "rahoittaja")
               or _col(head, "nimi", exclude=("etunim", "sukunim", "tukiryhma")))
    c_amount = _col(head, "summa") or _col(head, "maara") or _col(head, "euro")
    c_kind = _col(head, "rahoituslaji") or _col(head, "laji") or _col(head, "tyyppi") or _col(head, "kohta")
    out = []
    for r in rows:
        donor = r.get(c_donor or "", "")
        if not donor:
            continue
        out.append({
            "number": r.get(c_num or "") or None,
            "candidate": f"{r.get(c_first or '', '')} {r.get(c_last or '', '')}".strip() or None,
            "donor": donor, "amount": amount(r.get(c_amount or "")),
            "kind": r.get(c_kind or "", "") or None,
        })
    return out


def region_of(area: str, regions: dict[str, dict[str, Any]]) -> str | None:
    """County id for a name such as 'Pohjois-Pohjanmaan hyvinvointialue'. An exact match wins;
    otherwise the longest county name contained in the text, so that 'Pohjois-Pohjanmaan'
    is not taken for 'Pohjanmaan'."""
    a = fold(area)
    names = [(fold(cfg.get("name", {}).get(k, "")), rid) for rid, cfg in regions.items() for k in ("fi", "sv")]
    names = [(n, rid) for n, rid in names if n]
    for n, rid in names:
        if n == a:
            return rid
    inside = [(len(n), rid) for n, rid in names if n in a]
    if inside:
        return max(inside)[1]
    stem = a.split(" ")[0]
    hits = [rid for n, rid in names if stem and n.split(" ")[0] == stem]
    return hits[0] if hits else None


def _links(fetcher: Fetcher) -> dict[str, str]:
    """Current download links. They carry a ?dl= stamp that changes with each update."""
    urls = {k: DIR + f for k, f in FILES.items()}
    try:
        html = fetcher.get(PAGE).text
        for href in re.findall(r'href="([^"]*aluevaalit2025/[^"]+\.csv[^"]*)"', html):
            name = href.split("/")[-1].split("?")[0]
            for k, f in FILES.items():
                if name == f:
                    urls[k] = urljoin(PAGE, href.replace("&amp;", "&"))
    except Exception as e:  # noqa: BLE001 - the bare file names work too
        log.warning("could not read %s: %s", PAGE, e)
    return urls


def fetch_funding(data_dir: Path, regions: dict[str, dict[str, Any]], fetcher: Fetcher | None = None) -> dict[str, str]:
    """Write data/funding/aluevaalit-2025.json."""
    fetcher = fetcher or Fetcher(delay=2.0, timeout=60)
    urls = _links(fetcher)
    texts: dict[str, str] = {}
    results: dict[str, str] = {}
    for k, u in urls.items():
        try:
            r = fetcher.get(u)
            texts[k] = decode(r.content)
            results[k] = "ok"
        except Exception as e:  # noqa: BLE001 - late files may not exist
            status = getattr(getattr(e, "response", None), "status_code", None)
            results[k] = "none published" if k.startswith("late") and status == 404 else f"error: {e!r}"
    if "final" not in texts:
        raise RuntimeError(f"funding disclosures not available: {results}")
    people: dict[tuple[str, str], dict[str, Any]] = {}
    for kind in ("final", "late"):
        for d in parse_disclosures(read_csv(texts.get(kind, ""))):
            d["region"] = region_of(d["area"], regions)
            d["late"] = kind == "late"
            people[(d["region"] or d["area"], fold(d["name"]))] = d   # a late filing replaces the earlier one
    donors = parse_donors(read_csv(texts.get("donors", ""))) + parse_donors(read_csv(texts.get("late_donors", "")))
    by_num: dict[str, list[dict[str, Any]]] = {}
    for d in donors:
        by_num.setdefault(d["number"] or d["candidate"] or "", []).append(d)
    for p in people.values():
        p["donors"] = [{k: d[k] for k in ("donor", "amount", "kind")} for d in by_num.get(p["number"] or p["name"], [])]
    doc = {
        "election": ELECTION, "source": PAGE, "files": urls,
        "fetched_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "people": sorted(people.values(), key=lambda p: (p["region"] or "", p["surname"], p["first_names"])),
    }
    out = data_dir / "funding"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{ELECTION}.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    unmatched = sum(1 for p in people.values() if not p["region"])
    results["people"] = f"ok ({len(people)} disclosures, {unmatched} without county, {len(donors)} donor rows)"
    return results
