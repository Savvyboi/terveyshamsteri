"""Procurement notices of each county: Hilma (Finland's notice service) and TED (the EU's).

Hilma lists every procurement a county announces, national and EU-sized. Its read API
(AVP-Read, CC BY 4.0, run by Hansel) needs a free subscription key; we read it from the
HILMA_API_KEY environment variable and skip Hilma when it is not set. TED repeats the
EU-sized notices and needs no key, so a county always has at least those.

Neither API documents its field names in a way we could pin down from here, so both are
read defensively: we look for the fields we need by name and keep what we find. The weekly
log says how many notices each source gave per county, which shows quickly if a field moved.
"""

from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .finances import YTUNNUS
from .http import Fetcher

log = logging.getLogger(__name__)

HILMA = "https://api.hankintailmoitukset.fi/avp"
HILMA_SOURCE = "https://www.hankintailmoitukset.fi"
TED = "https://api.ted.europa.eu/v3/notices/search"
TED_SOURCE = "https://ted.europa.eu"
SINCE = "2023-01-01"   # the counties started on 1.1.2023

TED_FIELDS = ["publication-number", "publication-date", "notice-title", "buyer-name", "notice-type"]
TED_QUERIES = [
    'buyer-name ~ "{name}" AND publication-date >= {since}',
    'organisation-name-buyer ~ "{name}" AND publication-date >= {since}',
    'buyer-name ~ "{name}"',
]


def _first_text(v: Any, langs: tuple[str, ...] = ("fin", "fi", "swe", "sv", "eng", "en")) -> str | None:
    """TED gives text as {lang: str | [str]}; Hilma as plain strings or lists."""
    if v is None:
        return None
    if isinstance(v, str):
        return v
    if isinstance(v, list):
        return next((t for x in v if (t := _first_text(x, langs))), None)
    if isinstance(v, dict):
        for lang in langs:
            if lang in v and (t := _first_text(v[lang], langs)):
                return t
        return next((t for x in v.values() if (t := _first_text(x, langs))), None)
    return str(v)


def ted_notice(n: dict[str, Any]) -> dict[str, Any] | None:
    num = n.get("publication-number")
    if not num:
        return None
    date = (_first_text(n.get("publication-date")) or "")[:10]
    return {
        "source": "ted", "id": num, "date": date,
        "title": _first_text(n.get("notice-title")) or "",
        "buyer": _first_text(n.get("buyer-name")),
        "type": _first_text(n.get("notice-type")),
        "url": f"https://ted.europa.eu/fi/notice/-/detail/{num}",
    }


def fetch_ted(fetcher: Fetcher, name: str, since: str = SINCE, max_pages: int = 20) -> list[dict[str, Any]]:
    d = since.replace("-", "")
    last_err: Exception | None = None
    for template in TED_QUERIES:
        query = template.format(name=name, since=d)
        out: list[dict[str, Any]] = []
        try:
            for page in range(1, max_pages + 1):
                fetcher._wait("api.ted.europa.eu")
                r = fetcher.session.post(TED, json={"query": query, "fields": TED_FIELDS, "page": page, "limit": 250,
                                                    "scope": "ALL", "paginationMode": "PAGE_NUMBER"},
                                         timeout=fetcher.timeout)
                if r.status_code == 400:
                    raise ValueError(f"TED rejected query {query!r}: {r.text[:300]}")
                r.raise_for_status()
                notices = r.json().get("notices") or []
                out += [x for n in notices if (x := ted_notice(n)) and (not x["date"] or x["date"] >= since)]
                if len(notices) < 250:
                    break
            return out
        except Exception as e:  # noqa: BLE001 - try the next query form
            last_err = e
            log.warning("TED query failed: %s", e)
    raise RuntimeError(f"TED: no query form worked: {last_err!r}")


# ------------------------------------------------------------------ Hilma
def _find(fields: list[str], *patterns: str) -> str | None:
    for p in patterns:
        for f in fields:
            if re.search(p, f, re.I):
                return f
    return None


def hilma_notice(n: dict[str, Any], fields: list[str]) -> dict[str, Any] | None:
    f_id = _find(fields, r"^noticeId$", r"notice.?id", r"^id$")
    f_proc = _find(fields, r"^procedureId$", r"procedure.?id")
    f_date = _find(fields, r"date.?publish", r"publish.*date", r"datePublished")
    f_title = _find(fields, r"^titleFi$", r"title.?fi", r"^title$", r"name")
    f_type = _find(fields, r"notice.?type", r"formType", r"type")
    f_value = _find(fields, r"estimatedValue", r"total.?value", r"value")
    f_cpv = _find(fields, r"cpv")
    f_deadline = _find(fields, r"deadline", r"tender.*date")
    f_winner = _find(fields, r"winner", r"contractor", r"supplier")
    nid = n.get(f_id) if f_id else None
    if not nid:
        return None
    proc = n.get(f_proc) if f_proc else None
    url = (f"{HILMA_SOURCE}/fi/public/procedure/{proc}/enotice/{nid}/" if proc else f"{HILMA_SOURCE}/fi/")
    value = n.get(f_value) if f_value else None
    return {
        "source": "hilma", "id": str(nid), "date": (_first_text(n.get(f_date)) or "")[:10] if f_date else "",
        "title": _first_text(n.get(f_title)) or "" if f_title else "",
        "type": _first_text(n.get(f_type)) if f_type else None,
        "value": value if isinstance(value, (int, float)) else None,
        "cpv": _first_text(n.get(f_cpv)) if f_cpv else None,
        "deadline": (_first_text(n.get(f_deadline)) or "")[:10] or None if f_deadline else None,
        "winner": _first_text(n.get(f_winner)) if f_winner else None,
        "url": url,
    }


def fetch_hilma(fetcher: Fetcher, key: str, ytunnus: str, name: str, since: str = SINCE) -> list[dict[str, Any]]:
    headers = {"Ocp-Apim-Subscription-Key": key}
    fetcher._wait("api.hankintailmoitukset.fi")
    meta = fetcher.session.get(f"{HILMA}/notices", headers=headers, timeout=fetcher.timeout)
    meta.raise_for_status()
    fields = [f["name"] if isinstance(f, dict) else str(f) for f in (meta.json().get("fields") or [])]
    f_date = _find(fields, r"date.?publish", r"publish.*date")
    out: list[dict[str, Any]] = []
    skip = 0
    while True:
        body: dict[str, Any] = {"search": f'"{ytunnus}" | "{name}"', "count": True, "top": 1000, "skip": skip}
        if f_date:
            body["orderby"] = f"{f_date} desc"
            body["filter"] = f"{f_date} ge {since}T00:00:00Z"
        fetcher._wait("api.hankintailmoitukset.fi")
        r = fetcher.session.post(f"{HILMA}/notices/docs/search", json=body, headers=headers, timeout=fetcher.timeout)
        if r.status_code == 400 and "filter" in body:
            body.pop("filter")
            r = fetcher.session.post(f"{HILMA}/notices/docs/search", json=body, headers=headers, timeout=fetcher.timeout)
        r.raise_for_status()
        rows = r.json().get("value") or []
        out += [x for n in rows if (x := hilma_notice(n, fields or list(n.keys()))) and (not x["date"] or x["date"] >= since)]
        skip += len(rows)
        if len(rows) < 1000 or skip >= 10000:
            break
    return out


def fetch_procurement(data_dir: Path, regions: dict[str, dict[str, Any]], only: list[str] | None = None,
                      fetcher: Fetcher | None = None) -> dict[str, str]:
    """Write data/procurement/{region}.json."""
    fetcher = fetcher or Fetcher(delay=2.0, timeout=60)
    key = os.environ.get("HILMA_API_KEY", "").strip()
    out_dir = data_dir / "procurement"
    out_dir.mkdir(parents=True, exist_ok=True)
    results: dict[str, str] = {}
    for rid, ytunnus in YTUNNUS.items():
        if only and rid not in only:
            continue
        name = regions.get(rid, {}).get("name", {}).get("fi") or rid
        path = out_dir / f"{rid}.json"
        old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        notices: dict[str, dict[str, Any]] = {}
        sources: dict[str, str] = {}
        for src, fn in (("hilma", (lambda: fetch_hilma(fetcher, key, ytunnus, name)) if key else None),
                        ("ted", lambda: fetch_ted(fetcher, name))):
            if fn is None:
                sources[src] = "skipped (no HILMA_API_KEY)"
                continue
            try:
                got = fn()
                for n in got:
                    notices[f"{n['source']}:{n['id']}"] = n
                sources[src] = f"ok ({len(got)})"
            except Exception as e:  # noqa: BLE001 - keep last week's notices from a failed source
                log.exception("%s for %s failed", src, rid)
                sources[src] = f"error: {e!r}"
                for n in old.get("notices", []):
                    if n.get("source") == src:
                        notices[f"{src}:{n['id']}"] = n
        doc = {"region": rid, "ytunnus": ytunnus, "sources": {"hilma": HILMA_SOURCE, "ted": TED_SOURCE},
               "status": sources, "fetched_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
               "notices": sorted(notices.values(), key=lambda n: (n.get("date") or "", n["id"]), reverse=True)}
        path.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        results[rid] = f"{len(notices)} notices; " + ", ".join(f"{k}: {v}" for k, v in sources.items())
    return results
