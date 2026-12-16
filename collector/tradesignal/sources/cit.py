"""U.S. Court of International Trade slip opinions (current-year table on cit.uscourts.gov)."""
from __future__ import annotations

import re
from datetime import datetime
from html.parser import HTMLParser
from urllib.parse import urljoin

from ..entities import extract_entities
from ..summaries import court_summary
from . import Item

SOURCE_ID = "US-CIT-SLIP"
PAGE_URL = "https://www.cit.uscourts.gov/content/slip-opinions"
_SLIP = re.compile(r"^\d{2}-\d{1,3}$")


class _TableParser(HTMLParser):
    """Collects every table row as a list of (cell_text, first_href)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows: list[list[tuple[str, str | None]]] = []
        self._row = None
        self._cell = None
        self._href = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell, self._href = [], None
        elif tag == "a" and self._cell is not None and self._href is None:
            self._href = dict(attrs).get("href")
        elif tag == "br" and self._cell is not None:
            self._cell.append(" ")

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._row is not None and self._cell is not None:
            self._row.append((re.sub(r"\s+", " ", "".join(self._cell)).strip(), self._href))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if self._row:
                self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


_CONF_NOTE = re.compile(r"\s*This opinion is confidential\.?(?:\s*The public version will be posted as soon as it is available\.?)?", re.I)


def _iso(us_date: str) -> str | None:
    try:
        return datetime.strptime(us_date.strip(), "%m/%d/%Y").strftime("%Y-%m-%d")
    except ValueError:
        return None


def parse_page(html_text: str, base_url: str = PAGE_URL) -> list[Item]:
    p = _TableParser()
    p.feed(html_text)
    header_idx, cols = None, {}
    for i, row in enumerate(p.rows):
        names = [c[0].lower() for c in row]
        if "number" in names and "caption" in names:
            header_idx, cols = i, {n: j for j, n in enumerate(names)}
            break
    if header_idx is None:
        raise ValueError("CIT page: slip-opinion table header not found")
    items: list[Item] = []
    for row in p.rows[header_idx + 1:]:
        get = lambda name: row[cols[name]] if name in cols and cols[name] < len(row) else ("", None)
        number, href = get("number")
        number = number.split()[0] if number else ""
        if not _SLIP.match(number):
            continue
        caption = get("caption")[0]
        # the court appends a status note to the caption cell; keep it out of the title (monitor 2026-12-16)
        confidential = bool(_CONF_NOTE.search(caption))
        caption = _CONF_NOTE.sub("", caption).strip()
        date = _iso(get("date")[0])
        judge = get("judge")[0]
        jurisdiction = get("jurisdiction")[0].replace(" ", "")
        court_no = get("court no.")[0] or get("court no")[0]
        pdf = urljoin(base_url, href) if href else None
        ents = extract_entities(caption)
        it = Item(
            source_id=SOURCE_ID, doc_kind="court_opinion", key=number,
            canonical_url=pdf or f"{base_url}#{number}",
            title=f"CIT Slip Op. {number}: {caption}" + (" (confidential; public version pending)" if confidential else ""),
            published_at=date, credibility="A1",
            relevance=1.0 if jurisdiction.startswith(("1581(c)", "1581(i)", "1581(a)")) else 0.8,
            tags=[jurisdiction] if jurisdiction else [],
            extra={"slip_op": number, "court_no": court_no, "judge": judge, "jurisdiction": jurisdiction,
                   "pdf": pdf, "public_version_pending": pdf is None or confidential, "confidential": confidential},
            entities=ents,
        )
        it.summaries = court_summary(number, date or "", caption, judge, jurisdiction, court_no)
        items.append(it)
    return items
