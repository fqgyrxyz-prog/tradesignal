"""CBP CROSS rulings on country of origin and marking (experimental).

The search endpoint is not officially documented. The parser accepts several response shapes and,
when it cannot find rulings, raises an error describing the shape it got, which shows up in the
GitHub run log and in the source-health page, so the adapter can be corrected from real data.
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from urllib.parse import quote

from ..entities import extract_entities
from ..rules import load_rules
from ..summaries import ruling_summary
from . import Item

SOURCE_ID = "US-CBP-CROSS"


def _first(d: dict, *keys, default=None):
    for k in keys:
        if k in d and d[k] not in (None, ""):
            return d[k]
    return default


def _as_list(v) -> list[str]:
    if v is None:
        return []
    if isinstance(v, str):
        return [x.strip() for x in re.split(r"[;,]", v) if x.strip()]
    if isinstance(v, list):
        out = []
        for x in v:
            out.append(str(_first(x, "name", "value", "description", default=x)) if isinstance(x, dict) else str(x))
        return [x for x in out if x]
    return [str(v)]


def _rulings_list(payload):
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for k in ("rulings", "results", "content", "items", "data", "hits"):
            v = payload.get(k)
            if isinstance(v, list):
                return v
            if isinstance(v, dict):
                inner = _rulings_list(v)
                if inner:
                    return inner
    return None


def _iso(v) -> str | None:
    if not v:
        return None
    s = str(v)
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return m.group(0)
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)
    if m:
        return f"{m.group(3)}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"
    return None


def describe_shape(payload) -> str:
    if isinstance(payload, dict):
        return "dict keys=" + ",".join(list(payload.keys())[:15])
    if isinstance(payload, list):
        return f"list len={len(payload)} first={type(payload[0]).__name__ if payload else None}"
    return type(payload).__name__


def parse_search(raw: bytes, today: date | None = None) -> list[Item]:
    cfg = load_rules().raw["cross"]
    payload = json.loads(raw)
    rows = _rulings_list(payload)
    if rows is None:
        raise ValueError(f"CROSS: no ruling list in response ({describe_shape(payload)})")
    cutoff = (today or date.today()) - timedelta(days=cfg["max_age_days"])
    items: list[Item] = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        number = str(_first(r, "rulingNumber", "ruling_number", "number", "id", default="")).strip()
        if not re.match(r"^[A-Z]{0,2}\d{5,7}$", number):
            continue
        rdate = _iso(_first(r, "rulingDate", "ruling_date", "date", "issueDate"))
        if rdate and date.fromisoformat(rdate) < cutoff:
            continue
        subject = re.sub(r"\s+", " ", str(_first(r, "subject", "title", "rulingSubject", default=""))).strip()
        categories = _as_list(_first(r, "categories", "category", "rulingCategories"))
        tariffs = _as_list(_first(r, "tariffs", "tariffNumbers", "tariffNumber", "htsNumbers"))
        revoked = bool(_first(r, "isRevoked", "revoked", default=False))
        text = f"{subject} {' '.join(categories)}"
        cats_l = " ".join(categories).lower()
        origin = any(c in cats_l for c in cfg["origin_categories"]) or \
            any(k in subject.lower() for k in cfg["origin_keywords"])
        ents = extract_entities(text)
        countries = sorted({e.value for e in ents if e.type == "country"})
        it = Item(
            source_id=SOURCE_ID, doc_kind="customs_ruling", key=number,
            canonical_url=cfg["ruling_url"].format(number=number),
            title=f"CBP ruling {number}: {subject}" if subject else f"CBP ruling {number}",
            published_at=rdate, credibility="A1", relevance=1.0 if origin else 0.4,
            relevance_hits=["origin"] if origin else [], tags=categories,
            extra={"ruling_number": number, "tariffs": tariffs, "collection": _first(r, "collection"),
                   "revoked": revoked},
            entities=ents,
        )
        it.summaries = ruling_summary(number, rdate or "", subject, categories, tariffs, countries)
        items.append(it)
    return items


def search_urls() -> list[str]:
    cfg = load_rules().raw["cross"]
    return [cfg["search_url"].format(term=quote(q)) for q in cfg["queries"]]
