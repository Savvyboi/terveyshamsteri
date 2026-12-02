"""Health and welfare indicators per county from THL's Sotkanet REST API.

Sotkanet publishes thousands of indicators; since 2023 many of them have figures for each
wellbeing services county (region category HYVINVOINTIALUE). We pick a short list that helps
a reader judge how services work: waiting times, morbidity, home care, child welfare and
income support. Indicators are found by their Finnish title, because ids are not documented
in a stable list; each pattern takes the first indicator that actually has county figures.

The API is THL's open interface for programs (CC BY 4.0, credit Sotkanet). Its robots.txt
turns crawlers away from the site, so the host is fetched the gentle way: one request at a
time, slowly, once a week, with an honest User-Agent.
"""

from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .funding import fold, region_of
from .http import Fetcher

log = logging.getLogger(__name__)

API = "https://sotkanet.fi/rest/1.1"
SOURCE = "https://sotkanet.fi/sotkanet/fi/index"
HOST = "sotkanet.fi"

# (key, regex on the Finnish title, topic). Ordered as shown on the site.
WANTED: list[tuple[str, str, str]] = [
    ("morbidity", r"sairastavuusindeksi.*ikävakioitu", "health"),
    ("gp_wait_7", r"kiireettöm.*(lääkäri|avosairaanhoid).*(7|seitsem).*(vrk|päivä)", "access"),
    ("gp_wait_14", r"kiireettöm.*(lääkäri|avosairaanhoid).*(14|kahden viikon).*(vrk|päivä)", "access"),
    ("nurse_wait_7", r"kiireettöm.*(hoitaja|terveydenhoita).*(7|seitsem).*(vrk|päivä)", "access"),
    ("dental_wait", r"kiireettöm.*suun terveydenhuol.*(vrk|päivä|kuukau)", "access"),
    ("specialist_wait_180", r"erikoissairaanhoid.*odott.*(yli )?(180|6 kk|kuusi kuukautta)", "access"),
    ("gp_visits", r"perusterveydenhuollon avosairaanhoidon lääkärikäynnit.*1000 asukasta", "use"),
    ("home_care_75", r"säännöllisen kotihoidon piirissä.*75 vuotta täyttäneet.*% vastaavanikäisestä", "elderly"),
    ("round_clock_75", r"ympärivuorokautis.*75 vuotta täyttäneet.*% vastaavanikäisestä", "elderly"),
    ("child_welfare", r"lastensuojelun avohuollon asiakkaat.*0[-–]17", "families"),
    ("placed_children", r"kodin ulkopuolelle sijoitetut 0[-–]17", "families"),
    ("income_support", r"toimeentulotukea saaneet henkilöt.*% asukkaista", "income"),
    ("mental_sickness", r"mielenterveysperusteisesti sairauspäivärahaa saaneet.*25[-–]64", "health"),
]
FIRST_YEAR = 2019


DISCONTINUED = re.compile(r"\(\s*-\s*\d{4}\s*\)")   # "(-2019)": no longer updated


def pick_indicators(indicators: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Candidates for each wanted key, best first (THL's own indicators, then lowest id)."""
    out: dict[str, list[dict[str, Any]]] = {}
    for key, pattern, _ in WANTED:
        rx = re.compile(pattern, re.I)
        hits = [i for i in indicators if rx.search(t := (i.get("title") or {}).get("fi", "")) and not DISCONTINUED.search(t)]
        hits.sort(key=lambda i: ("THL" not in json.dumps(i.get("organization") or {}), i.get("id", 0)))
        if hits:
            out[key] = hits[:4]
    return out


def county_regions(regions_api: list[dict[str, Any]], regions: dict[str, dict[str, Any]]) -> dict[int, str]:
    """Sotkanet region id -> our county id."""
    out = {}
    for r in regions_api:
        if (r.get("category") or "").upper() != "HYVINVOINTIALUE":
            continue
        rid = region_of((r.get("title") or {}).get("fi", ""), regions)
        if rid:
            out[r["id"]] = rid
    return out


def series(rows: list[dict[str, Any]], by_region: dict[int, str]) -> dict[str, dict[str, float]]:
    """{county: {year: value}} for the gender total."""
    out: dict[str, dict[str, float]] = {}
    for row in rows:
        rid = by_region.get(row.get("region"))
        if not rid or (row.get("gender") or "total") != "total" or row.get("value") is None:
            continue
        out.setdefault(rid, {})[str(row["year"])] = row["value"]
    return out


def fetch_indicators(data_dir: Path, regions: dict[str, dict[str, Any]], fetcher: Fetcher | None = None,
                     last_year: int | None = None) -> dict[str, str]:
    """Write data/indicators/sotkanet.json."""
    fetcher = fetcher or Fetcher(delay=5.0, timeout=120, gentle_hosts=[HOST])
    last_year = last_year or datetime.now().year
    regions_api = fetcher.get(f"{API}/regions").json()
    by_region = county_regions(regions_api, regions)
    if not by_region:
        raise RuntimeError("no HYVINVOINTIALUE regions in Sotkanet's region list")
    all_ind = fetcher.get(f"{API}/indicators").json()
    picked = pick_indicators(all_ind)
    listing = os.environ.get("SOTKANET_LIST")
    if listing:   # debugging aid: print the titles that match a pattern
        rx = re.compile(listing, re.I)
        for i in all_ind:
            if rx.search((i.get("title") or {}).get("fi", "")):
                print(f"SOTKANET {i['id']}: {(i.get('title') or {}).get('fi')}")
    years = "&".join(f"years={y}" for y in range(FIRST_YEAR, last_year + 1))
    results: dict[str, str] = {}
    items = []
    topics = {k: t for k, _, t in WANTED}
    for key, _, _ in WANTED:
        for ind in picked.get(key, []):
            try:
                rows = fetcher.get(f"{API}/json?indicator={ind['id']}&{years}&genders=total").json()
            except Exception as e:  # noqa: BLE001 - try the next candidate
                log.warning("sotkanet indicator %s failed: %s", ind.get("id"), e)
                continue
            data = series(rows, by_region)
            if len(data) < 10 or max((int(y) for d in data.values() for y in d), default=0) < last_year - 3:
                continue    # not published per county
            items.append({
                "key": key, "id": ind["id"], "topic": topics[key],
                "title": {k: v for k, v in (ind.get("title") or {}).items() if k in ("fi", "sv", "en")},
                "organization": ((ind.get("organization") or {}).get("title") or {}).get("fi"),
                "decimals": ind.get("decimals"),
                "url": f"https://sotkanet.fi/sotkanet/fi/taulukko?indicator={ind['id']}",
                "data": data,
            })
            results[key] = f"ok ({ind['id']}, {len(data)} counties)"
            break
        else:
            results[key] = "not found"
    if not items:
        raise RuntimeError(f"no indicators with county figures: {results}")
    out = data_dir / "indicators"
    out.mkdir(parents=True, exist_ok=True)
    doc = {"source": SOURCE, "api": API, "license": "CC BY 4.0, Sotkanet / THL",
           "fetched_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(), "indicators": items}
    (out / "sotkanet.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return results


__all__ = ["fetch_indicators", "pick_indicators", "county_regions", "series", "fold"]
