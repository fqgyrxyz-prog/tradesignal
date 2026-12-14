"""Read the first page(s) of a Federal Register document PDF and pull out what the short
public-inspection title does not carry: case numbers, proceeding and phase, and the applicable date.

Federal Register notices open with a fixed header block, e.g.

    DEPARTMENT OF COMMERCE
    International Trade Administration
    [A–201–830]
    Carbon and Certain Alloy Steel Wire Rod From Mexico: Final Results of Antidumping Duty
    Administrative Review; 2023–2024
    AGENCY: Enforcement and Compliance, International Trade Administration, Commerce.
    ACTION: Notice.
    SUMMARY: ...
    DATES: Applicable December 15, 2026.

Only this header (text before "SUMMARY:") is used for stage detection, so that background
paragraphs that mention other proceedings cannot mislabel the document.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from .entities import detect_stage, extract_entities, normalize_dashes
from .rules import Rules, load_rules

MAX_PDF_BYTES = 15 * 1024 * 1024
MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], start=1)}
_ON_PUBLICATION = re.compile(r"DATES?:\s*(?:Applicable|Effective)\b[^.\n]{0,40}\[\s*INSERT\s+DATE\s+OF\s+PUBLICATION", re.I)
ON_PUBLICATION = "on_publication"   # PI version: date is filled in when the FR prints the document
_DATES = re.compile(
    r"DATES?:\s*(?:This\s+\w+\s+is\s+)?(Applicable|Effective)\s*(?:on\s+)?:?\s*([A-Z][a-z]+)\s+(\d{1,2}),\s*(\d{4})")


@dataclass
class NoticeFacts:
    header: str = ""
    proceeding: str | None = None
    phase: str | None = None
    case_numbers: list[str] = field(default_factory=list)
    countries: list[str] = field(default_factory=list)
    products: list[str] = field(default_factory=list)
    effective_on: str | None = None
    abstract: str | None = None          # the notice's own SUMMARY: paragraph (English), if it has one

    @property
    def stage_detail(self) -> str | None:
        joined = ":".join(x for x in (self.proceeding, self.phase) if x)
        return joined or None


def pdf_to_text(data: bytes, max_pages: int = 3) -> str:
    if len(data) > MAX_PDF_BYTES:
        raise ValueError(f"PDF too large ({len(data)} bytes)")
    import pymupdf  # imported lazily so the rest of the package works without it

    with pymupdf.open(stream=data, filetype="pdf") as doc:
        return "\n".join(doc[i].get_text() for i in range(min(max_pages, doc.page_count)))


DEFAULT_END_MARKERS = ("SUMMARY:", "AGENCY:", "ACTION:", "BACKGROUND", "On the basis of the record")


def header_block(text: str, limit: int = 1500, markers: tuple[str, ...] | None = None) -> str:
    """Agency line, case-number bracket and title: everything before the first body marker.

    USITC determinations have no SUMMARY section (first live check, 2026-25398), so several
    markers are tried and the earliest wins; their BACKGROUND paragraph would otherwise leak
    words like "instituted" or "scheduling" into the stage detection."""
    t = normalize_dashes(text)
    markers = markers or tuple(load_rules().raw.get("pdf_header_end_markers") or DEFAULT_END_MARKERS)
    cuts = [i for i in (t.find(m) for m in markers) if i > 0]
    end = min(cuts + [limit])
    head = t[:end]
    head = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1-\2", head)   # re-join words split by a line-break hyphen
    return re.sub(r"\s+", " ", head).strip()


def parse_effective(text: str) -> str | None:
    """'YYYY-MM-DD', 'on_publication' (PI placeholder) or None."""
    flat = re.sub(r"\s+", " ", text)
    if _ON_PUBLICATION.search(flat):
        return ON_PUBLICATION
    m = _DATES.search(flat)
    if not m or m.group(2).lower() not in MONTHS:
        return None
    try:
        return date(int(m.group(4)), MONTHS[m.group(2).lower()], int(m.group(3))).isoformat()
    except ValueError:
        return None


_SUMMARY = re.compile(r"SUMMARY:\s*(.+?)(?=\n\s*(?:DATES?|EFFECTIVE DATES?|FOR FURTHER INFORMATION|SUPPLEMENTARY INFORMATION|ADDRESSES)\s*:|$)", re.S)


def extract_abstract(text: str, limit: int = 1200) -> str | None:
    """The SUMMARY: paragraph of a Federal Register notice, whitespace-normalised.
    USITC notices have none (they start with BACKGROUND), so None is a normal answer."""
    m = _SUMMARY.search(normalize_dashes(text[:12000]))
    if not m:
        return None
    para = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", m.group(1))      # re-join words hyphenated at line ends
    para = re.sub(r"\s+", " ", para).strip()
    if len(para) < 40:
        return None
    if len(para) > limit:                                           # cut at a sentence end
        cut = para.rfind(". ", 0, limit)
        para = para[: cut + 1] if cut > 200 else para[:limit].rstrip() + "…"
    return para


def parse_notice_text(text: str, rules: Rules | None = None) -> NoticeFacts:
    rules = rules or load_rules()
    head = header_block(text)
    stage = detect_stage(head, rules)
    if stage["phase"] == "order" and stage["proceeding"] is None:
        stage["proceeding"] = "investigation"   # an AD/CVD order concludes the original investigation
    ents = extract_entities(head, rules)
    return NoticeFacts(
        header=head[:600],
        proceeding=stage["proceeding"],
        phase=stage["phase"],
        case_numbers=sorted({e.value for e in ents if e.type in ("adcvd_case", "itc_case", "eapa_case")}),
        countries=sorted({e.value for e in ents if e.type == "country"}),
        products=sorted({e.value for e in ents if e.type == "product"}),
        effective_on=parse_effective(text[:6000]),
        abstract=extract_abstract(text),
    )
