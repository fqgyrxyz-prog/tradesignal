"""USTR press releases, from the public press-release list on ustr.gov (no RSS is offered; U.S. Government work).

Each entry on the list is a date (YYYY-MM-DD) followed by a link to
/about/policy-offices/press-office/press-releases/<year>/<month>/<slug>. The parser looks for those links and
takes the nearest date before each; if the page layout changes and nothing is found, it fails loudly and leaves
a diagnostics sample instead of storing anything wrong.
"""
from __future__ import annotations

import html
import re

from ..entities import extract_entities
from ..summaries import ustr_summary
from . import Item

SOURCE_ID = "US-USTR-PRESS"
PAGE_URL = "https://ustr.gov/about-us/policy-offices/press-office/press-releases"
_LINK = re.compile(r'<a[^>]+href="((?:https://ustr\.gov)?/about(?:-us)?/policy-offices/press-office/press-releases/'
                   r'(\d{4})/([a-z]+)/([a-z0-9-]+))"[^>]*>(.*?)</a>', re.S | re.I)
_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_LOW = ("on the road", "op-ed", "celebrates", "congratulates")


def parse_page(text: str) -> list[Item]:
    items: dict[str, Item] = {}
    for m in _LINK.finditer(text):
        url = m.group(1) if m.group(1).startswith("http") else "https://ustr.gov" + m.group(1)
        title = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", m.group(5)))).strip()
        if not title or m.group(4) in items:
            continue
        before = text[max(0, m.start() - 400):m.start()]
        dates = list(_DATE.finditer(before))
        date = dates[-1].group(0) if dates and dates[-1].group(1) == m.group(2) else None
        low = title.lower()
        rel = 0.4 if low.startswith(_LOW) or any(x in low for x in ("op-ed", "on the road")) else 1.0
        it = Item(source_id=SOURCE_ID, doc_kind="ustr_press", key=m.group(4), canonical_url=url, title=title,
                  published_at=date, credibility="A2", relevance=rel, tags=[], extra={"year": m.group(2), "month": m.group(3)})
        it.entities = extract_entities(title)
        it.summaries = ustr_summary(date or "")
        items[m.group(4)] = it
    return list(items.values())


def fetch(get, diag=None) -> list[Item]:
    text = get(PAGE_URL).decode("utf-8", "replace")
    items = parse_page(text)
    if not items:
        if diag:
            diag("ustr_page.json", {"bytes": len(text), "head": text[:1500],
                                    "press_links": re.findall(r'href="[^"]*press-releases[^"]*"', text)[:30]})
        raise ValueError("USTR: no press releases recognised on the list page (layout changed? see diagnostics/ustr_page.json)")
    return items
