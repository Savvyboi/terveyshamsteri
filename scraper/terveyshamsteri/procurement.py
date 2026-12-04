"""Procurement notices of each county: Hilma (Finland's notice service) and TED (the EU's).

Hilma lists every procurement a county announces, national and EU-sized. Its read API
(AVP-Read, CC BY 4.0, run by Hansel) needs a free subscription key; we read it from the
HILMA_API_KEY environment variable and skip Hilma when it is not set. TED repeats the
EU-sized notices and needs no key, so a county always has at least those.

Hilma's search index (POST /avp/eformnotices/docs/search, Azure Search syntax) is filtered
on the buyer's business ID, so a county gets exactly the notices it published itself. TED is
searched by name, which also finds joint procurements where another buyer names the county;
once Hilma works, only those are kept from TED, since the county's own EU notices are already
in Hilma. Each county file records which source and query worked, and the Hilma index
definition is saved beside them, so a renamed field shows up in the weekly diff.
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
# The search index is an Azure Cognitive Search index that holds eForms notices (since
# 2023), the older national notices and procurement plans side by side. Field names below
# are the ones the index uses; GET {HILMA_INDEX} lists them with their attributes.
HILMA_INDEX = f"{HILMA}/eformnotices"
HILMA_SEARCH = f"{HILMA_INDEX}/docs/search"
HILMA_PAGE = 500
HILMA_BUYER_FIELD = "organisationNationalRegistrationNumber"


def _lang(n: dict[str, Any], prefix: str, order: tuple[str, ...] = ("Fi", "Sv", "En", "Other")) -> str:
    return next((str(n[k]).strip() for k in (prefix + o for o in order) if n.get(k)), "")


def _num(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x >= 0 and x == x else None


def _names(v: Any) -> list[str]:
    if isinstance(v, list):
        return [str(x).strip() for x in v if x and str(x).strip()]
    return [x.strip() for x in re.split(r"[;\n]", str(v or "")) if x.strip()]


def _cpvs(*vs: Any) -> list[str]:
    out: list[str] = []
    for v in vs:
        for c in re.findall(r"\b\d{8}\b", json.dumps(v) if not isinstance(v, str) else v):
            if c not in out:
                out.append(c)
    return out


def _digits(s: Any) -> str:
    return re.sub(r"\D", "", str(s or ""))


def hilma_url(n: dict[str, Any]) -> str:
    if n.get("isPlan") and n.get("planId"):
        return f"{HILMA_SOURCE}/fi/public/plan/{n['planId']}"
    if n.get("procedureId") and n.get("noticeId") and n.get("isEForms", True):
        return f"{HILMA_SOURCE}/fi/public/procedure/{n['procedureId']}/enotice/{n['noticeId']}/"
    if n.get("oldProcurementProjectId") and n.get("noticeId"):
        return f"{HILMA_SOURCE}/fi/public/procurement/{n['oldProcurementProjectId']}/notice/{n['noticeId']}/overview"
    return f"{HILMA_SOURCE}/fi/"


def hilma_status(n: dict[str, Any], today: str) -> str:
    """open, closed, awarded, planned, cancelled or other: what a reader wants to know first."""
    t = str(n.get("mainType") or "")
    if n.get("isCancelled"):
        return "cancelled"
    if n.get("isPlan") or t in ("PlanNotices", "PriorInformationNotices"):
        return "planned"
    if t == "ContractAwardNotices":
        return "awarded"
    if t == "ContractNotices":
        dl = str(n.get("deadline") or "")[:10]
        return "closed" if dl and dl < today else "open"
    return "other"


def hilma_notice(n: dict[str, Any], today: str | None = None) -> dict[str, Any] | None:
    """One row of the search index, cut down to what the site shows."""
    nid = n.get("id") or n.get("noticeId")
    date = str(n.get("datePublished") or "")[:10]
    if not nid or not date:
        return None
    today = today or datetime.now(timezone.utc).date().isoformat()
    lots = n.get("lots") or []
    winners = list(dict.fromkeys(_names(n.get("winnerOrganisations"))
                                 + [w for lot in lots for w in _names(lot.get("winnerOrganisations"))]))
    cpvs = _cpvs(n.get("cpvCodes"), [lot.get("cpvCodes") for lot in lots])
    awarded = _num(n.get("noticeResultTotalAmount"))
    if awarded is None and lots:
        per_lot = [_num(lot.get("lotResultTotalAmount")) for lot in lots]
        awarded = sum(x for x in per_lot if x is not None) if any(x is not None for x in per_lot) else None
    value = _num(n.get("estimatedValue"))
    if value is None and lots:
        per_lot = [_num(lot.get("estimatedValue")) for lot in lots]
        value = sum(x for x in per_lot if x is not None) if any(x is not None for x in per_lot) else None
    bids = [b for lot in lots if (b := _num(lot.get("receivedTenderCount"))) is not None]
    title = _lang(n, "title") or (str(n["title"]) if n.get("title") else "")
    title_sv = _lang(n, "title", ("Sv",))
    deadline = str(n.get("deadline") or "")[:10] or None
    return {
        "source": "hilma", "id": str(nid), "number": n.get("noticeNumber"),
        "date": date, "modified": str(n.get("dateModified") or "")[:10] or None,
        "title": title, **({"title_sv": title_sv} if title_sv and title_sv != title else {}),
        "description": _lang(n, "description")[:400] or None,
        "type": n.get("mainType"), "status": hilma_status(n, today),
        "procedure": n.get("procedureType"),
        "buyer": _lang(n, "organisationName") or None,
        "value": value, "awarded": awarded,
        "currency": n.get("currency") or n.get("noticeResultTotalAmountCurrency") or None,
        "cpv": cpvs[0] if cpvs else None, "cpvs": cpvs,
        "deadline": deadline, "winner": "; ".join(winners) or None, "winners": winners,
        "lots": len(lots), "bids": int(min(bids)) if bids else None,
        "procedure_id": n.get("procedureId"), "related": [str(x) for x in (n.get("previousSearchIds") or [])],
        "url": hilma_url(n),
    }


def hilma_fields(fetcher: Fetcher, key: str) -> list[dict[str, Any]]:
    """The index definition: field names with their searchable/filterable/sortable flags."""
    fetcher._wait("api.hankintailmoitukset.fi")
    r = fetcher.session.get(HILMA_INDEX, headers={"Ocp-Apim-Subscription-Key": key}, timeout=fetcher.timeout)
    r.raise_for_status()
    keep = ("name", "type", "searchable", "filterable", "sortable")
    return [{k: f.get(k) for k in keep if k in f} if isinstance(f, dict) else {"name": str(f)}
            for f in (r.json().get("fields") or [])]


def _search(fetcher: Fetcher, key: str, body: dict[str, Any]) -> list[dict[str, Any]]:
    """Every row of one query, page by page. Raises on a rejected query (HTTP 400)."""
    headers = {"Ocp-Apim-Subscription-Key": key}
    rows: list[dict[str, Any]] = []
    total = None
    while True:
        fetcher._wait("api.hankintailmoitukset.fi")
        r = fetcher.session.post(HILMA_SEARCH, json={**body, "top": HILMA_PAGE, "skip": len(rows), "count": True},
                                 headers=headers, timeout=fetcher.timeout)
        if r.status_code == 400:
            raise ValueError(f"Hilma rejected {body}: {r.text[:300]}")
        r.raise_for_status()
        j = r.json()
        page = j.get("value")
        if not isinstance(page, list):
            raise ValueError(f"unexpected Hilma response: {str(j)[:300]}")
        total = j.get("@odata.count", total)
        rows += page
        if len(page) < HILMA_PAGE or (total is not None and len(rows) >= total) or len(rows) >= 100_000:
            return rows


def fetch_hilma(fetcher: Fetcher, key: str, ytunnus: str, since: str = SINCE) -> tuple[list[dict[str, Any]], str]:
    """A county's own notices (it is the buyer), published since `since`. Returns notices and the query used.

    Filtering on the buyer's business ID is exact. If the index will not filter on that field
    we fall back to a search limited to it, and then to a plain text search, and keep only
    rows whose business ID matches."""
    date = f"datePublished ge {since}T00:00:00Z"
    tries = [
        ("filter", {"search": "*", "filter": f"{HILMA_BUYER_FIELD} eq '{ytunnus}' and {date}",
                    "orderby": "datePublished asc, id asc"}),
        ("searchFields", {"search": f'"{ytunnus}"', "searchFields": HILMA_BUYER_FIELD, "filter": date}),
        ("text", {"search": f'"{ytunnus}"'}),
    ]
    errors = []
    for label, body in tries:
        try:
            rows = _search(fetcher, key, body)
        except ValueError as e:
            errors.append(str(e))
            log.warning("%s", e)
            continue
        rows = [x for x in rows if _digits(x.get(HILMA_BUYER_FIELD)) == _digits(ytunnus)]
        if rows or label == tries[-1][0]:
            today = datetime.now(timezone.utc).date().isoformat()
            got = [x for n in rows if (x := hilma_notice(n, today)) and x["date"] >= since]
            return drop_superseded(got), label
    raise RuntimeError("Hilma: no query form worked: " + " | ".join(errors))


def drop_superseded(notices: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A corrected notice lists the ones it replaces; show only the latest version."""
    old = {r for n in notices for r in n.get("related") or []}
    return [n for n in notices if n["id"] not in old]


def _same_buyer(a: str | None, b: str) -> bool:
    norm = lambda s: re.sub(r"[^a-zåäö]", "", (s or "").lower())  # noqa: E731
    return bool(a) and norm(a) == norm(b)


def fetch_procurement(data_dir: Path, regions: dict[str, dict[str, Any]], only: list[str] | None = None,
                      fetcher: Fetcher | None = None) -> dict[str, str]:
    """Write data/procurement/{region}.json."""
    fetcher = fetcher or Fetcher(delay=2.0, timeout=60)
    key = os.environ.get("HILMA_API_KEY", "").strip()
    out_dir = data_dir / "procurement"
    out_dir.mkdir(parents=True, exist_ok=True)
    results: dict[str, str] = {}
    if key:
        try:  # kept beside the data so a renamed field shows up in the weekly diff
            fields = hilma_fields(fetcher, key)
            (out_dir / "_hilma-index.json").write_text(json.dumps(fields, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            results["_hilma-index"] = f"{len(fields)} fields"
        except Exception as e:  # noqa: BLE001
            log.warning("Hilma index definition: %r", e)
            results["_hilma-index"] = f"error: {e!r}"
    for rid, ytunnus in YTUNNUS.items():
        if only and rid not in only:
            continue
        name = regions.get(rid, {}).get("name", {}).get("fi") or rid
        path = out_dir / f"{rid}.json"
        old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        notices: dict[str, dict[str, Any]] = {}
        sources: dict[str, str] = {}
        query = ""

        def hilma() -> list[dict[str, Any]]:
            nonlocal query
            got, query = fetch_hilma(fetcher, key, ytunnus)
            return got

        for src, fn in (("hilma", hilma if key else None), ("ted", lambda: fetch_ted(fetcher, name))):
            if fn is None:
                sources[src] = "skipped (no HILMA_API_KEY)"
                continue
            try:
                got = fn()
                for n in got:
                    notices[f"{n['source']}:{n['id']}"] = n
                sources[src] = f"ok ({len(got)}" + (f", {query}" if src == "hilma" else "") + ")"
            except Exception as e:  # noqa: BLE001 - keep last week's notices from a failed source
                log.exception("%s for %s failed", src, rid)
                sources[src] = f"error: {e!r}"
                for n in old.get("notices", []):
                    if n.get("source") == src:
                        notices[f"{src}:{n['id']}"] = n
        # Hilma also sends the county's EU-sized notices to TED, so once Hilma works, TED only
        # adds the notices of other buyers that name the county: mostly joint procurement units.
        if sources.get("hilma", "").startswith("ok") or any(n.get("source") == "hilma" for n in notices.values()):
            for k in [k for k, n in notices.items() if n["source"] == "ted" and (_same_buyer(n.get("buyer"), name) or not n.get("buyer"))]:
                del notices[k]
            for n in notices.values():
                if n["source"] == "ted":
                    n["joint"] = True
        doc = {"region": rid, "ytunnus": ytunnus, "sources": {"hilma": HILMA_SOURCE, "ted": TED_SOURCE},
               "status": sources, "fetched_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
               "notices": sorted(notices.values(), key=lambda n: (n.get("date") or "", n["id"]), reverse=True)}
        path.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        results[rid] = f"{len(notices)} notices; " + ", ".join(f"{k}: {v}" for k, v in sources.items())
    return results
