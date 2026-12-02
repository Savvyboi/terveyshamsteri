"""Health and welfare indicators per county from THL's Sotkanet REST API.

Sotkanet publishes thousands of indicators; since 2023 many of them have figures for each
wellbeing services county (region category HYVINVOINTIALUE). We pick a short list that helps
a reader judge how services work: waiting times, morbidity, home care, child welfare and
income support. Indicators are listed by id below.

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

# (key, Sotkanet indicator id, topic), in the order shown on the site. Ids checked against
# Sotkanet's indicator list in December 2026; each has figures per county.
WANTED: list[tuple[str, int, str]] = [
    ("gp_wait_7", 6411, "access"),          # doctor, non-urgent: waited over 7 days, % of visits
    ("nurse_wait_7", 6412, "access"),       # nurse, non-urgent: waited over 7 days, %
    ("gp_wait_3m", 6410, "access"),         # doctor, non-urgent: waited over 3 months, %
    ("dental_wait_3m", 6414, "access"),     # dentist, non-urgent: waited over 3 months, %
    ("specialist_wait", 5083, "access"),    # specialist care: median wait of those waiting on 31.12.
    ("referral_21", 5033, "access"),        # specialist referrals handled after 21 days, %
    ("psych_wait_young", 5510, "access"),   # under-23s waiting over 3 months for psychiatric care, %
    ("morbidity", 5641, "health"),          # morbidity index, age-standardised
    ("mental_sickness", 2345, "health"),    # sickness allowance on mental health grounds, 25-64
    ("gp_visits", 1552, "use"),             # primary care doctor visits / 1 000 residents
    ("home_care_80", 3315, "elderly"),      # regular home care, 80+, % of age group
    ("round_clock_75", 3261, "elderly"),    # 24-hour assisted living, 75+, % of age group
    ("child_welfare", 1245, "families"),    # child welfare open-care clients 0-17, %
    ("placed_children", 191, "families"),   # children placed outside the home 0-17, %
    ("income_support", 493, "income"),      # people in households on income support, % of residents
]
FIRST_YEAR = 2019


def pick_indicators(indicators: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Metadata for each wanted key; an indicator Sotkanet no longer lists is left out."""
    by_id = {i.get("id"): i for i in indicators}
    return {key: by_id[iid] for key, iid, _ in WANTED if iid in by_id}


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
    for key, iid, _ in WANTED:
        ind = picked.get(key)
        if not ind:
            results[key] = f"not listed ({iid})"
            continue
        try:
            rows = fetcher.get(f"{API}/json?indicator={iid}&{years}&genders=total").json()
        except Exception as e:  # noqa: BLE001 - one indicator's failure must not stop the rest
            log.warning("sotkanet indicator %s failed: %s", iid, e)
            results[key] = f"error: {e!r}"
            continue
        data = series(rows, by_region)
        if len(data) < 10:
            results[key] = f"not found per county ({iid}, {len(data)} counties)"
            continue
        items.append({
            "key": key, "id": ind["id"], "topic": topics[key],
            "title": {k: v for k, v in (ind.get("title") or {}).items() if k in ("fi", "sv", "en")},
            "organization": ((ind.get("organization") or {}).get("title") or {}).get("fi"),
            "decimals": ind.get("decimals"),
            "url": f"https://sotkanet.fi/sotkanet/fi/taulukko?indicator={ind['id']}",
            "data": data,
        })
        results[key] = f"ok ({iid}, {len(data)} counties)"
    if not items:
        raise RuntimeError(f"no indicators with county figures: {results}")
    out = data_dir / "indicators"
    out.mkdir(parents=True, exist_ok=True)
    doc = {"source": SOURCE, "api": API, "license": "CC BY 4.0, Sotkanet / THL",
           "fetched_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(), "indicators": items}
    (out / "sotkanet.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return results


__all__ = ["fetch_indicators", "pick_indicators", "county_regions", "series", "fold"]
