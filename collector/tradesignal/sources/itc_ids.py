"""USITC new investigations from the Investigations Database System (IDS) open-data file.

Official, public, updated daily: https://ids.usitc.gov/investigations.json (listed in usitc.gov/data.json).
It covers import injury (AD/CVD 701/731, safeguards 201), Section 337 and factfinding (332) investigations.

The exact JSON layout is not documented on a page we can read, so the parser is deliberately tolerant:
it walks the file, treats every object that carries an investigation number as an investigation (or
phase), and looks for an institution / start date and a title under several likely key names. Every run
writes a small schema sample to diagnostics/itc_ids_schema.json so the mapping can be tightened from
real data. Records are produced only for investigations instituted in the last LOOKBACK_DAYS.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone

from ..entities import extract_entities
from ..summaries import itc_summary
from . import Item

SOURCE_ID = "US-ITC-IDS"
URL = "https://ids.usitc.gov/investigations.json"
MAX_BYTES = 120 * 1024 * 1024
LOOKBACK_DAYS = 45

_INV_NO = re.compile(r"\b(?:(701|731)-TA-\d{3,4}[A-Z]?(?:-\d{1,4})?|337-TA-\d{3,4}|TA-201-\d{2,3}|201-\d{2,3}|332-\d{3,4}|"
                     r"731-TA-\d{3,4}|751-TA-\d{1,3}|103-\d{2,3}|131-\d{2,3}|332-[A-Z0-9]+)\b")
_NUM_KEYS = ("investigationNumber", "investigation_number", "invNumber", "investigationNo", "fullInvestigationNumber",
             "investigationNumberFull", "number", "invNo")
_DATE_KEYS = ("institutionDate", "institution_date", "dateInstituted", "instituted", "startDate", "investigationStartDate",
              "noticeOfInstitutionDate", "petitionDate", "complaintDate", "filedDate", "dateFiled", "receivedDate")
_TITLE_KEYS = ("investigationTitle", "title", "caseTitle", "name", "investigationName", "caseName", "shortTitle")
_PHASE_KEYS = ("phase", "phaseType", "investigationPhase", "phaseName", "investigationPhaseType")
_TYPE_KEYS = ("investigationType", "practiceArea", "type", "caseType", "statute")
_ID_KEYS = ("caseId", "case_id", "investigationId", "investigation_id", "id")


def _first(d: dict, keys) -> object | None:
    low = {k.lower(): v for k, v in d.items()}
    for k in keys:
        v = low.get(k.lower())
        if v not in (None, "", [], {}):
            return v
    return None


def _date(v) -> str | None:
    if not isinstance(v, str):
        return None
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", v) or None
    if m:
        return m.group(0)
    for fmt in ("%m/%d/%Y", "%B %d, %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(v.strip()[:20], fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def walk_records(node, parent: dict | None = None, out: list | None = None) -> list[dict]:
    """Flatten: every dict that has an investigation number becomes a record; dates/titles missing on a
    child (a phase) are inherited from its parent (the investigation)."""
    out = [] if out is None else out
    if isinstance(node, list):
        for x in node:
            walk_records(x, parent, out)
    elif isinstance(node, dict):
        num = _first(node, _NUM_KEYS)
        if not (isinstance(num, str) and _INV_NO.search(num)):
            num = None
        rec = None
        if num or (parent and _first(node, _DATE_KEYS)):
            rec = {
                "number": num or (parent or {}).get("number"),
                "date": _date(_first(node, _DATE_KEYS)) or (parent or {}).get("date"),
                "title": _first(node, _TITLE_KEYS) if isinstance(_first(node, _TITLE_KEYS), str) else (parent or {}).get("title"),
                "phase": _first(node, _PHASE_KEYS) if isinstance(_first(node, _PHASE_KEYS), str) else (parent or {}).get("phase"),
                "type": _first(node, _TYPE_KEYS) if isinstance(_first(node, _TYPE_KEYS), str) else (parent or {}).get("type"),
                "case_id": _first(node, _ID_KEYS) if isinstance(_first(node, _ID_KEYS), (int, str)) else (parent or {}).get("case_id"),
            }
            if rec["number"]:
                out.append(rec)
        for v in node.values():
            if isinstance(v, (list, dict)):
                walk_records(v, rec or parent, out)
    return out


def schema_sample(data, limit: int = 3) -> dict:
    """Keys and a few truncated example records, for diagnostics (public data)."""
    first_list = data if isinstance(data, list) else next((v for v in data.values() if isinstance(v, list)), []) \
        if isinstance(data, dict) else []

    def trunc(x, depth=0):
        if isinstance(x, dict):
            return {k: trunc(v, depth + 1) for k, v in list(x.items())[:40]} if depth < 3 else "{…}"
        if isinstance(x, list):
            return [trunc(v, depth + 1) for v in x[:2]] + (["…"] if len(x) > 2 else []) if depth < 3 else "[…]"
        return x[:160] if isinstance(x, str) else x
    return {"top_type": type(data).__name__,
            "top_keys": list(data.keys())[:40] if isinstance(data, dict) else None,
            "records": len(first_list), "examples": [trunc(r) for r in first_list[:limit]]}


def kind_of(number: str) -> str:
    if number.startswith("337"):
        return "section_337"
    if number.startswith(("701", "731")):
        return "adcvd"
    if number.startswith(("201", "TA-201")):
        return "safeguard"
    if number.startswith("332"):
        return "factfinding"
    return "other"


def build_items(records: list[dict], today: datetime | None = None) -> list[Item]:
    today = today or datetime.now(timezone.utc)
    cutoff = (today - timedelta(days=LOOKBACK_DAYS)).strftime("%Y-%m-%d")
    seen: set[str] = set()
    items: list[Item] = []
    for r in sorted(records, key=lambda x: x.get("date") or "", reverse=True):
        if not r.get("date") or r["date"] < cutoff or r["date"] > today.strftime("%Y-%m-%d"):
            continue
        phase = (r.get("phase") or "").strip()
        key = f"{r['number']}|{phase}"
        if key in seen:
            continue
        seen.add(key)
        title = re.sub(r"\s+", " ", r.get("title") or "").strip()
        kind = kind_of(r["number"])
        label = f"{r['number']}" + (f" ({phase})" if phase and phase.lower() not in r["number"].lower() else "")
        url = f"https://ids.usitc.gov/#{r['number']}"          # IDS case links need ids not yet mapped (see diagnostics)
        it = Item(source_id=SOURCE_ID, doc_kind="itc_case", key=key, canonical_url=url,
                  title=f"USITC {label}: {title}" if title else f"USITC {label}", published_at=r["date"],
                  credibility="A1", relevance=0.4 if kind == "factfinding" else 1.0, relevance_hits=[kind],
                  tags=[kind], extra={"number": r["number"], "phase": phase, "type": r.get("type"), "instituted": r["date"]},
                  summary=None)
        it.entities = extract_entities(f"{r['number']} {title}")
        it.summaries = itc_summary(r["number"], phase, r["date"], kind)
        items.append(it)
    return items


def fetch(get_big, today: datetime | None = None, diag=None) -> list[Item]:
    raw = b""
    try:
        raw = get_big(URL)
        data = json.loads(raw.decode("utf-8", "replace"))
    except Exception as e:                       # record what came back (status / first bytes), then fail loudly
        if diag:
            diag("itc_ids_schema.json", {"error": f"{type(e).__name__}: {e}"[:600], "bytes": len(raw),
                                         "head": raw[:600].decode("utf-8", "replace")})
        raise
    records = walk_records(data)
    if diag:
        dated = sorted((r for r in records if r.get("date")), key=lambda r: r["date"], reverse=True)
        diag("itc_ids_schema.json", {**schema_sample(data), "parsed_records": len(records), "with_date": len(dated),
                                     "newest_parsed": dated[:15]})
    if not records:
        raise ValueError("USITC IDS: no investigation records recognised (layout changed? see diagnostics/itc_ids_schema.json)")
    return build_items(records, today)
