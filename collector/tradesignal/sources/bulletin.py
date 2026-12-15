"""CBP Customs Bulletin and Decisions (weekly; www.cbp.gov/trade/rulings/bulletin-decisions).

Each weekly issue is one PDF. CBP's general notices in it matter most for import compliance:
proposed and final revocations / modifications of ruling letters (tariff classification, country of
origin, marking), lever-rule protection, broker notices. Court decisions reprinted in the issue are
skipped (the CIT source already covers them) and routine Paperwork Reduction Act notices are kept
but hidden (relevance < 0.5).

Records produced per issue:
  * one issue record   (key "60-49")      - title, date, list of notices; also the "already seen" marker;
  * one record per CBP notice (key "60-49-n") - notice heading, ACTION / SUMMARY excerpt, link to its page.

The listing page and PDFs are public U.S. government publications. If the site refuses automated
requests (HTTP 403), the adapter fails visibly and must be disabled, never worked around.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urljoin

from ..entities import extract_entities
from ..summaries import bulletin_summary
from . import Item

SOURCE_ID = "US-CBP-BULLETIN"
PAGE_URL = "https://www.cbp.gov/trade/rulings/bulletin-decisions"
MAX_PDF_BYTES = 40 * 1024 * 1024
NEW_ISSUES_PER_RUN = 2          # weekly publication: two per run is plenty and bounds the work
CONSIDER_LATEST = 6             # never back-fill further than the six newest issues

_VOLNO = re.compile(r"(?i)vol(?:ume)?[\s_.%20-]*(\d{1,3})[\s_.,%20-]*n(?:o|umber)[\s_.%20-]*(\d{1,3})")
_HEADER = re.compile(r"CUSTOMS BULLETIN AND DECISIONS,\s*VOL\.\s*(\d+),\s*NO\.\s*(\d+),\s*([A-Z]+\s+\d{1,2},\s*\d{4})")
_LABEL_LINE = re.compile(r"^(AGENCY|ACTION|SUMMARY|DATES?|EFFECTIVE DATES?|ADDRESSES|FOR FURTHER INFORMATION CONTACT|SUPPLEMENTARY INFORMATION|BACKGROUND)\s*:")
# capitals lines that sit above a notice heading but are not part of it
_NOT_HEADING = re.compile(r"^(\d+\s+CFR\s+PARTS?\b.*|\[.*\]|CBP DEC\..*|GENERAL NOTICES?|CBP DECISIONS?|"
                          r"DEPARTMENT OF HOMELAND SECURITY|DEPARTMENT OF THE TREASURY|U\.S\. CUSTOMS AND BORDER PROTECTION|"
                          r"BUREAU OF CUSTOMS AND BORDER PROTECTION|RIN\s+\d.*|DOCKET NO\..*|BILLING CODE.*)$", re.I)
_SMALL = {"a", "an", "and", "as", "at", "by", "for", "from", "in", "of", "on", "or", "the", "to", "with", "under", "into"}
_STATES = set("AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC PR".split())
_KEEP_UPPER = {"USA", "LLC", "LED", "LCD", "OLED", "USB", "PVC", "HDPE", "PET", "GPS", "AC", "DC", "TV", "UAS", "EV", "NY", "HQ", "CBP", "COAC", "CTPAT", "ACE", "HTSUS", "U.S.", "USMCA", "NAFTA", "CF", "TSR", "CFR", "UFLPA", "EAPA", "II", "III"}


class _Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, str]] = []
        self._href, self._text = None, []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href, self._text = dict(attrs).get("href"), []

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            self.links.append((self._href, re.sub(r"\s+", " ", "".join(self._text)).strip()))
            self._href = None


def current_volume(today: datetime | None = None) -> int:
    """Vol. 60 is 2026 (the bulletin started in 1967)."""
    return (today or datetime.now(timezone.utc)).year - 1966


def page_links(html_text: str, base_url: str = PAGE_URL) -> list[tuple[str, str]]:
    p = _Links()
    p.feed(html_text)
    return [(urljoin(base_url, h), t) for h, t in p.links if h]


def parse_listing(html_text: str, base_url: str = PAGE_URL, min_vol: int = 0) -> list[dict]:
    """Issue PDFs linked from a page, newest first: [{vol, no, key, pdf, label}].
    Index PDFs (yearly indexes such as Vol_53_No_3_Index_0.pdf) and volumes older than min_vol are skipped:
    the first live run on 2026-12-15 picked up two 2019 index PDFs from the page."""
    p = _Links()
    p.feed(html_text)
    seen: dict[str, dict] = {}
    for href, text in p.links:
        if not href or ".pdf" not in href.lower() or "index" in href.lower() or "index" in text.lower():
            continue
        m = _VOLNO.search(href) or _VOLNO.search(text)
        if not m:
            continue
        vol, no = int(m.group(1)), int(m.group(2))
        if vol < min_vol:
            continue
        key = f"{vol}-{no}"
        seen.setdefault(key, {"vol": vol, "no": no, "key": key, "pdf": urljoin(base_url, href), "label": text})
    return sorted(seen.values(), key=lambda d: (d["vol"], d["no"]), reverse=True)


_ISSUE_HREF = re.compile(r"customs-bulletin-weekly-vol-(\d+)-.*?-no-(\d+)", re.I)
_ISSUE_TEXT = re.compile(r"Vol\.?\s*(\d+).*?No\.?\s*(\d+)", re.I)
_TEXT_DATE = re.compile(r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2}),\s*(\d{4})", re.I)


def parse_issue_links(links: list[tuple[str, str]], min_vol: int = 0) -> list[dict]:
    """Per-issue document pages listed on the main page (layout seen 2026-12-15), e.g.
    /document/bulletins/customs-bulletin-weekly-vol-60-december-9-2026-no-40
    'Customs Bulletin Weekly Vol 60, December 9, 2026, No. 40'. The link text wins over the URL slug,
    because some slugs carry the wrong year (e.g. '...-vol-59-july-16-2024-no-29' for a 2025 issue)."""
    seen: dict[str, dict] = {}
    for href, text in links:
        mh = _ISSUE_HREF.search(href)
        if not mh:
            continue
        mt = _ISSUE_TEXT.search(text)
        vol, no = (int(mt.group(1)), int(mt.group(2))) if mt else (int(mh.group(1)), int(mh.group(2)))
        if vol < min_vol:
            continue
        md = _TEXT_DATE.search(text)
        date = _iso(f"{md.group(1)} {md.group(2)}, {md.group(3)}") if md else None
        key = f"{vol}-{no}"
        seen.setdefault(key, {"vol": vol, "no": no, "key": key, "page": href.split("#")[0], "label": text, "date": date})
    return sorted(seen.values(), key=lambda d: (d["vol"], d["no"]), reverse=True)


def pdf_from_issue_page(html_text: str, base_url: str, key: str) -> str | None:
    """The issue PDF on its document page: the link whose vol/no matches, else the only '.pdf' link."""
    pdfs = [(urljoin(base_url, h), t) for h, t in page_links(html_text, base_url) if ".pdf" in h.lower()]
    for h, t in pdfs:
        m = _VOLNO.search(h) or _VOLNO.search(t)
        if m and f"{int(m.group(1))}-{int(m.group(2))}" == key:
            return h
    return pdfs[0][0] if len(pdfs) == 1 else None


def subpage_candidates(links: list[tuple[str, str]], vol: int, year: int) -> list[str]:
    """Non-PDF links that look like the page for the current volume or year (e.g. 'Volume 60, 2026')."""
    out = []
    for href, text in links:
        h, t = href.lower(), text.lower()
        if ".pdf" in h or "cbp.gov" not in h:
            continue
        if ("bulletin" in h or "bulletin" in t or "vol" in t) and (
                str(year) in h or str(year) in t or re.search(rf"vol(?:ume)?[\s._-]*{vol}\b", h + " " + t)):
            if href not in out:
                out.append(href)
    return out[:3]


def smart_title(heading: str) -> str:
    """'PROPOSED REVOCATION OF ONE RULING LETTER ... OF CERTAIN LED LAMPS' -> readable title case."""
    words = heading.split()
    out = []
    for i, w in enumerate(words):
        core = w.strip("(),;:\"'")
        if core in _KEEP_UPPER or re.fullmatch(r"[A-Z]?\d[\dA-Z.\-/]*", core) or \
                (w.startswith("(") and w.rstrip(",;:").endswith(")") and re.fullmatch(r"[A-Z]{2,8}s?", core)):   # (DIS), (CRTAP)
            out.append(w)
        elif i and core.lower() in _SMALL:
            out.append(w.lower())
        elif core in _STATES and (w.endswith((")", ",")) or i == len(words) - 1):
            out.append(w)
        else:
            low = w.lower()
            k = next((n for n, c in enumerate(low) if c.isalpha()), 0)
            out.append(low[:k] + low[k:k + 1].upper() + low[k + 1:])
    return " ".join(out)


def _is_upper_line(line: str) -> bool:
    letters = [c for c in line if c.isalpha()]
    return len(letters) >= 4 and sum(c.isupper() for c in letters) / len(letters) >= 0.9


def _iso(us_date: str) -> str | None:
    try:
        return datetime.strptime(re.sub(r"\s+", " ", us_date.title()), "%B %d, %Y").strftime("%Y-%m-%d")
    except ValueError:
        return None


def _section(body: str, label: str, stops: str) -> str | None:
    m = re.search(rf"{label}:\s*(.+?)(?=\n?\s*(?:{stops}):|\Z)", body, re.S)
    if not m:
        return None
    return re.sub(r"\s+", " ", re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", m.group(1))).strip()


def parse_issue_pages(pages: list[str]) -> dict:
    """Split the issue text into CBP notices. A notice starts with an all-capitals heading that is
    followed within a few lines by 'AGENCY:'. Court decisions (no AGENCY: line) are not notices."""
    date, vol, no = None, None, None
    lines: list[tuple[int, str]] = []
    for pno, text in enumerate(pages, start=1):
        for raw in text.splitlines():
            line = raw.strip()
            h = _HEADER.search(line)
            if h:
                vol, no, date = vol or int(h.group(1)), no or int(h.group(2)), date or _iso(h.group(3))
                continue                                    # running header, not content
            if not line or re.fullmatch(r"[\W_]{1,3}|\d{1,4}", line):
                continue                                    # separators and page numbers
            lines.append((pno, line))
    notices = []
    i = 0
    while i < len(lines):
        if lines[i][1].startswith("AGENCY:"):
            j = i - 1                                       # walk back over the capitals heading
            head: list[str] = []
            while j >= 0 and _is_upper_line(lines[j][1]) and not _LABEL_LINE.match(lines[j][1]) and len(head) < 8:
                head.insert(0, lines[j][1])
                j -= 1
            head = [h for h in head if not _NOT_HEADING.match(h)]
            if head:
                notices.append({"start": i, "head_start": j + 1, "page": lines[j + 1][0] if j + 1 < len(lines) else lines[i][0],
                                "heading": re.sub(r"\s+", " ", " ".join(head)).strip()})
        i += 1
    for n, nxt in zip(notices, notices[1:] + [None]):
        end = nxt["head_start"] if nxt else len(lines)
        body = "\n".join(l for _, l in lines[n["start"]:max(end, n["start"] + 1)])
        n["action"] = _section(body, "ACTION", "SUMMARY|DATES?|ADDRESSES|FOR FURTHER INFORMATION CONTACT")
        n["summary"] = _section(body, "SUMMARY", "DATES?|EFFECTIVE DATES?|ADDRESSES|FOR FURTHER INFORMATION CONTACT|SUPPLEMENTARY INFORMATION|BACKGROUND")
        n.pop("start"), n.pop("head_start")
    slip_ops = sorted(set(re.findall(r"Slip Op\.\s*(\d{2}-\d{1,3})", "\n".join(pages))))
    return {"vol": vol, "no": no, "date": date, "notices": notices, "slip_ops": slip_ops, "cafc": cafc_cases(pages)}


def cafc_cases(pages: list[str]) -> list[str]:
    """Federal Circuit opinions reprinted in the issue: 'Appeal No. 2025-1559 (Kaptan Demir Celik ... v. United States)'.
    Only the first named appellant/plaintiff is kept; the caption is read from the text, nothing is inferred."""
    text = "\n".join(pages)
    out: list[str] = []
    for m in re.finditer(r"Court of Appeals for the\s+Federal Circuit\s+(.{0,900}?)Appeal No\.\s*(\d{4})\s*[\u2013\u2014-]\s*(\d{3,5})", text, re.S):
        caption = re.sub(r"\s+", " ", m.group(1).replace("\u25c6", " ")).strip()
        first = re.split(r",\s*(?:Plaintiffs?|Appellants?|Plaintiff-Appellants?|Petitioners?)\b", caption)[0].strip(" ,")
        num = f"{m.group(2)}-{m.group(3)}"
        label = f"Appeal No. {num}" + (f" ({first[:90]} v. United States)" if first and "UNITED STATES" in caption.upper() else
                                         (f" ({first[:90]})" if first else ""))
        if not any(num in o for o in out):
            out.append(label)
    return out


def relevance(heading: str) -> tuple[float, list[str]]:
    h = heading.upper()
    if "INFORMATION COLLECTION" in h:
        return 0.3, []
    hits = [k for k in ("RULING", "CLASSIFICATION", "COUNTRY OF ORIGIN", "ORIGIN", "MARKING", "LEVER-RULE",
                        "REVOCATION", "MODIFICATION", "BROKER", "VALUATION", "DRAWBACK", "FORCED LABOR",
                        "ANTIDUMPING", "COUNTERVAILING", "SECTION 232", "SECTION 301") if k in h]
    if hits:
        return 1.0, hits
    if "MEETING" in h or "COMMITTEE" in h:
        return 0.5, []
    return 0.7, []


def build_items(issue_meta: dict, parsed: dict) -> list[Item]:
    vol = parsed["vol"] or issue_meta["vol"]
    no = parsed["no"] or issue_meta["no"]
    key, date, pdf = issue_meta["key"], parsed["date"] or issue_meta.get("date"), issue_meta["pdf"]   # listing key = "already seen" marker
    label = f"Customs Bulletin and Decisions Vol. {vol}, No. {no}" + (f" ({date})" if date else "")
    items: list[Item] = []
    for idx, n in enumerate(parsed["notices"], start=1):
        title = smart_title(n["heading"])
        rel, hits = relevance(n["heading"])
        excerpt = " ".join(x for x in (f"ACTION: {n['action']}" if n.get("action") else "",
                                       f"SUMMARY: {n['summary']}" if n.get("summary") else "") if x)[:2400] or None
        it = Item(source_id=SOURCE_ID, doc_kind="customs_bulletin", key=f"{key}-{idx}",
                  canonical_url=f"{pdf}#page={n['page']}", title=f"CB {vol}-{no}: {title}", published_at=date,
                  credibility="A1", relevance=rel, relevance_hits=hits,
                  tags=["ruling_revocation"] if ("RULING" in n["heading"].upper() and
                                                 ("REVOCATION" in n["heading"].upper() or "MODIFICATION" in n["heading"].upper())) else [],
                  extra={"vol": vol, "no": no, "notice": idx, "page": n["page"], "issue_pdf": pdf, "heading": n["heading"]},
                  summary=excerpt)
        it.entities = extract_entities(f"{n['heading']} {excerpt or ''}")
        it.summaries = bulletin_summary(vol, no, date or "", page=n["page"])
        items.append(it)
    contents = "; ".join(smart_title(n["heading"]) for n in parsed["notices"])
    issue = Item(source_id=SOURCE_ID, doc_kind="customs_bulletin", key=key, canonical_url=pdf, title=label,
                 published_at=date, credibility="A1", relevance=0.6, tags=["issue"],
                 extra={"vol": vol, "no": no, "issue": True, "notices": len(parsed["notices"]),
                        "slip_ops": parsed["slip_ops"], "cafc": parsed.get("cafc", [])},
                 summary=(f"Notices: {contents}" if contents else "No CBP notices in this issue") +
                         (f". Court decisions reprinted: Slip Op. {', '.join(parsed['slip_ops'])}" if parsed["slip_ops"] else "") +
                         (f". Federal Circuit decisions reprinted: {'; '.join(parsed['cafc'])}" if parsed.get("cafc") else ""))
    issue.summaries = bulletin_summary(vol, no, date or "", notices=len(parsed["notices"]), slip_ops=parsed["slip_ops"])
    return [issue] + items


def pdf_pages(data: bytes) -> list[str]:
    import unicodedata

    import pymupdf
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        # NFKC turns typographic ligatures ("ﬁnal" with U+FB01) into plain letters
        return [unicodedata.normalize("NFKC", page.get_text()) for page in doc]


def issue_item_id(key: str) -> str:
    return Item(source_id=SOURCE_ID, doc_kind="customs_bulletin", key=key, canonical_url="", title="",
                published_at=None, credibility="A1", relevance=0).item_id


def unreadable_issue(issue_meta: dict, reason: str) -> Item:
    """Issue record for a PDF that could not be read; keeps the link so a person can open it."""
    it = Item(source_id=SOURCE_ID, doc_kind="customs_bulletin", key=issue_meta["key"], canonical_url=issue_meta["pdf"],
              title=f"Customs Bulletin and Decisions Vol. {issue_meta['vol']}, No. {issue_meta['no']}",
              published_at=None, credibility="A1", relevance=0.6, tags=["issue", "unread"],
              extra={"vol": issue_meta["vol"], "no": issue_meta["no"], "issue": True, "error": reason},
              summary=f"The issue PDF could not be read automatically ({reason}); open the original.")
    it.summaries = bulletin_summary(issue_meta["vol"], issue_meta["no"], "")
    return it
