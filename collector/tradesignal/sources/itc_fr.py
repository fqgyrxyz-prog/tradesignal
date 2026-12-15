"""New USITC cases from the Federal Register (official, free API; the main track already reaches it).

The USITC IDS open-data file answers HTTP 403 to GitHub Actions (2026-12-15); that block is respected.
Every new USITC case is announced in the Federal Register, so this adapter reads USITC notices published
in the last LOOKBACK_DAYS and keeps only those whose title announces a new case:
  - "...; Institution of Anti-Dumping [and Countervailing] Duty Investigations and Scheduling of Preliminary Phase..."
  - "Certain ...; Institution of Investigation"                       (Section 337)
  - "Certain ...; Notice of Receipt of Complaint; Solicitation of Comments..."  (337 complaint, not yet instituted)
  - "...; Institution of Five-Year Review(s)"                         (sunset review)
  - "...; Institution of Investigation and Scheduling of Public Hearing" (332 factfinding, hidden by default)
Determinations, schedules and other notices are skipped (they stay in the FR views).
Investigation numbers are taken from the title/abstract only when they appear there; nothing is inferred.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

from ..entities import extract_entities
from ..summaries import itc_summary
from . import Item

SOURCE_ID = "US-ITC-FR"
LOOKBACK_DAYS = 45
API = "https://www.federalregister.gov/api/v1/documents.json"
_INV = re.compile(r"\b(701|731|337|332|201|TA-201)-TA-(\d{2,5})(?:\s*[-–]\s*(\d{2,5}))?", re.I)


def api_url(today: datetime | None = None, page: int = 1) -> str:
    today = today or datetime.now(timezone.utc)
    since = (today - timedelta(days=LOOKBACK_DAYS)).strftime("%Y-%m-%d")
    q = [("conditions[agencies][]", "international-trade-commission"), ("conditions[publication_date][gte]", since),
         ("order", "newest"), ("per_page", "100"), ("page", str(page))]
    q += [("fields[]", f) for f in ("title", "document_number", "publication_date", "html_url", "pdf_url", "abstract", "type")]
    return API + "?" + urlencode(q)


def classify(title: str, abstract: str = "") -> tuple[str, str] | None:
    """-> (kind, phase label) for a notice that announces a new case, else None.
    The notice type is the part of the title after the first ';'. When the title carries none, the abstract
    must say the case was instituted."""
    parts = re.split(r";\s*", title, maxsplit=1)
    t, ntype = title.lower(), (parts[1] if len(parts) > 1 else "").lower()
    a = (abstract or "").lower()
    if "receipt of complaint" in ntype:
        return "section_337", "Section 337 complaint"
    if ntype:
        if "institution of" not in ntype:
            return None                                   # determinations, schedules, revocations, etc.
    elif "institut" not in a[:600]:
        return None
    probe = ntype or a[:600]
    if "five-year review" in probe:
        return "sunset", "Five-year review"
    if re.search(r"anti-?dumping|countervailing|preliminary phase", probe):
        return "adcvd", "Preliminary"
    if t.startswith("certain "):
        return "section_337", "Section 337"
    if "safeguard" in probe or "section 201" in probe:
        return "safeguard", "Safeguard"
    if "investigation" in probe:
        return "factfinding", "Factfinding"
    return None


def numbers(text: str) -> list[str]:
    out: list[str] = []
    for m in _INV.finditer(text or ""):
        base = f"{m.group(1).upper()}-TA-{m.group(2)}" + (f"-{m.group(3)}" if m.group(3) else "")
        if base not in out:
            out.append(base)
    return out


def build_items(results: list[dict]) -> list[Item]:
    items: list[Item] = []
    for r in results:
        title, abstract = (r.get("title") or "").strip(), (r.get("abstract") or "").strip()
        c = classify(title, abstract)
        if not c or not r.get("document_number"):
            continue
        kind, phase = c
        subject = re.split(r";\s*", title)[0].strip()
        nums = numbers(title + " " + abstract)
        label = " and ".join(nums) if nums else "new case"
        it = Item(source_id=SOURCE_ID, doc_kind="itc_case", key=r["document_number"],
                  canonical_url=r.get("html_url") or f"https://www.federalregister.gov/d/{r['document_number']}",
                  title=f"USITC {label} ({phase}): {subject}", published_at=r.get("publication_date"),
                  credibility="A1", relevance=0.4 if kind == "factfinding" else 1.0,
                  relevance_hits=[kind], tags=[kind],
                  extra={"fr_document_number": r["document_number"], "inv_numbers": nums, "phase": phase,
                         "inv_kind": kind, "fr_title": title, "pdf_url": r.get("pdf_url")},
                  summary=abstract[:2400] or None)
        it.entities = extract_entities(f"{title} {abstract}")
        it.summaries = itc_summary(", ".join(nums), phase, r.get("publication_date") or "", kind)
        items.append(it)
    return items


def fetch(get, today: datetime | None = None) -> list[Item]:
    results: list[dict] = []
    for page in range(1, 6):
        data = json.loads(get(api_url(today, page)).decode("utf-8", "replace"))
        results.extend(data.get("results") or [])
        if page >= int(data.get("total_pages") or 1):
            break
    return build_items(results)
