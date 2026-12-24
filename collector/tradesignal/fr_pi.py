"""Federal Register Public Inspection: parse, filter for trade relevance, and diff against stored state.

API: https://www.federalregister.gov/api/v1/public-inspection-documents/current.json (no key).
Field names are read defensively with .get(); verify them on the first live run (see README, M1 checklist).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from .entities import Entity, detect_stage, extract_entities
from .rules import Rules, load_rules

PI_CURRENT_URL = "https://www.federalregister.gov/api/v1/public-inspection-documents/current.json"
FR_DOCUMENT_URL = "https://www.federalregister.gov/api/v1/documents/{number}.json"
# A document that left PI is only called "withdrawn" if it is still unpublished this many
# calendar days after its scheduled publication date (late publications do happen).
WITHDRAWN_GRACE_DAYS = 3


@dataclass
class PIDocument:
    document_number: str
    title: str
    doc_type: str | None
    agencies: list[str]
    filing_type: str | None          # "regular" | "special"
    filed_at: str | None
    scheduled_pub_date: str | None
    pdf_url: str | None
    html_url: str | None
    relevance: str = "none"          # "agency" | "keyword" | "low" | "none"
    heading: str | None = None       # fixed FR category heading, if the title starts with one
    heading_kind: str | None = None  # "adcvd" | "itc" | "noise"
    subject: str = ""                # title without the heading
    keyword_hits: list[str] = field(default_factory=list)
    stage: dict = field(default_factory=dict)
    entities: list[Entity] = field(default_factory=list)

    @property
    def status(self) -> str:
        return "pi_special" if (self.filing_type or "").lower() == "special" else "pi_regular"


def _agency_names(raw: dict) -> list[str]:
    names = [a.get("name") or a.get("raw_name") for a in raw.get("agencies") or [] if isinstance(a, dict)]
    names = [n for n in names if n]
    return names or [n for n in raw.get("agency_names") or [] if n]


def parse_document(raw: dict) -> PIDocument | None:
    number = (raw.get("document_number") or "").strip()
    title = (raw.get("title") or "").strip()
    if not number or not title:
        return None
    return PIDocument(
        document_number=number,
        title=title,
        doc_type=raw.get("type"),
        agencies=_agency_names(raw),
        filing_type=raw.get("filing_type"),
        filed_at=raw.get("filed_at"),
        scheduled_pub_date=raw.get("publication_date"),
        pdf_url=raw.get("pdf_url"),
        html_url=raw.get("html_url"),
    )


def split_heading(title: str, rules: Rules | None = None) -> tuple[str | None, str | None, str]:
    """'Antidumping ... or Reviews: Steel Wire Rod from Mexico' -> (heading, 'adcvd', 'Steel Wire Rod from Mexico')."""
    rules = rules or load_rules()
    low = title.lower()
    for heading, kind in rules.headings:
        if low.startswith(heading.lower()):
            rest = title[len(heading):].lstrip()
            if rest.startswith(":") or rest.startswith(";") or not rest:
                return heading, kind, rest.lstrip(":; ").strip()
    return None, None, title


def classify(doc: PIDocument, rules: Rules | None = None) -> PIDocument:
    rules = rules or load_rules()
    doc.heading, doc.heading_kind, doc.subject = split_heading(doc.title, rules)
    agencies_l = {a.lower() for a in doc.agencies}
    subject_l = doc.subject.lower()
    hits = [k for k in rules.title_keywords if re.search(r"(?<![a-z])" + re.escape(k) + r"(?![a-z])", subject_l)]
    if agencies_l & rules.trade_agencies:
        doc.relevance = "agency"
    elif hits and not agencies_l & {a.lower() for a in rules.raw.get("fr_keyword_excluded_agencies", [])}:
        doc.relevance = "keyword"
    if doc.relevance != "none" and doc.heading_kind == "noise":
        doc.relevance = "low"   # routine paperwork / meeting notices: stored, hidden by default
    doc.keyword_hits = hits
    if doc.relevance != "none":
        stage = detect_stage(doc.subject, rules)
        if stage["proceeding"] is None and doc.heading_kind == "adcvd":
            stage["proceeding"] = "adcvd"   # PI titles carry no phase; the PDF does (main track)
        doc.stage = stage
        doc.entities = extract_entities(doc.subject, rules)
    return doc


def parse_current(payload: dict, rules: Rules | None = None) -> list[PIDocument]:
    """Parse the /current.json payload; returns ALL documents, each classified."""
    rules = rules or load_rules()
    docs = []
    for raw in payload.get("results") or []:
        d = parse_document(raw)
        if d:
            docs.append(classify(d, rules))
    return docs


@dataclass
class Change:
    document_number: str
    kind: str          # "new" | "revised" | "missing_check"
    detail: str = ""


def diff_against_state(current: list[PIDocument], stored: dict[str, dict]) -> list[Change]:
    """Compare today's PI list with stored rows (document_number -> {title, pdf_url, status}).

    - new: on PI now, never stored.
    - revised: title or filing type changed while still on PI (PDF URL query strings are ignored).
    - missing_check: stored as on-PI but absent now. The main track then asks the FR documents API
      whether it was published; only if it was NOT published by its scheduled date is it marked withdrawn.
    """
    changes: list[Change] = []
    now_numbers = {d.document_number for d in current}
    for d in current:
        old = stored.get(d.document_number)
        if old is None:
            changes.append(Change(d.document_number, "new", d.status))
            continue
        diffs = []
        if (old.get("title") or "").strip() != d.title:
            diffs.append("title")
        if old.get("status") in ("pi_regular", "pi_special") and old.get("status") != d.status:
            diffs.append("filing_type")
        if diffs:
            changes.append(Change(d.document_number, "revised", ",".join(diffs)))
    for number, old in stored.items():
        if old.get("status") in ("pi_regular", "pi_special") and number not in now_numbers:
            changes.append(Change(number, "missing_check", "left public inspection"))
    return changes


def resolve_missing(fr_document: dict | None, scheduled_pub_date: str | None, today: str) -> str:
    """Decide the status of a document that left PI.

    fr_document: response of FR_DOCUMENT_URL (None if 404).
    Returns 'published', 'missing_check' (keep waiting) or 'withdrawn'.
    """
    if fr_document and fr_document.get("publication_date"):
        return "published"
    if scheduled_pub_date:
        grace = date.fromisoformat(scheduled_pub_date) + timedelta(days=WITHDRAWN_GRACE_DAYS)
        if date.fromisoformat(today) > grace:
            return "withdrawn"
    return "missing_check"
