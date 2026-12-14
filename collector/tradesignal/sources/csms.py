"""CBP Cargo Systems Messaging Service, via the GovDelivery RSS feed behind the CSMS page."""
from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from datetime import timezone
from email.utils import parsedate_to_datetime

from ..entities import extract_entities
from ..rules import load_rules
from ..summaries import csms_summary
from . import Item

SOURCE_ID = "US-CBP-CSMS"
FEED_URL = "https://content.govdelivery.com/accounts/USDHSCBP/widgets/USDHSCBP_WIDGET_2.rss"
_NUM = re.compile(r"CSMS\s*#\s*(\d{6,9})", re.I)


def _text(node, tag: str) -> str:
    el = node.find(tag)
    return (el.text or "").strip() if el is not None and el.text else ""


def strip_html(raw: str) -> str:
    raw = re.sub(r"(?is)<(style|script)[^>]*>.*?</\1>", " ", raw)
    raw = re.sub(r"(?s)<[^>]+>", " ", raw)
    return re.sub(r"\s+", " ", html.unescape(raw)).strip()


def classify(title: str) -> tuple[float, list[str]]:
    cfg = load_rules().raw["csms"]
    low = title.lower()
    if any(re.search(p, low) for p in cfg["low_patterns"]):
        return 0.2, []
    hits = [k for k in cfg["high_keywords"] if re.search(r"(?<![a-z0-9])" + re.escape(k) + r"(?![a-z0-9])", low)]
    return (1.0 if hits else 0.6), hits


def parse_feed(data: bytes) -> list[Item]:
    root = ET.fromstring(data)
    items: list[Item] = []
    for node in root.iter("item"):
        title = html.unescape(_text(node, "title"))
        m = _NUM.search(title) or _NUM.search(_text(node, "guid"))
        if not m:
            continue                                   # non-CSMS bulletin
        number = m.group(1)
        clean_title = re.sub(r"^\s*CSMS\s*#\s*\d+\s*-\s*", "", title).strip()
        published = None
        if _text(node, "pubDate"):
            try:
                published = parsedate_to_datetime(_text(node, "pubDate")).astimezone(timezone.utc) \
                    .strftime("%Y-%m-%dT%H:%M:%SZ")
            except (TypeError, ValueError):
                published = None
        body = strip_html(_text(node, "description"))[:4000]
        relevance, hits = classify(clean_title)
        ents = extract_entities(clean_title + " " + body[:3000])
        legal = sorted({e.value for e in ents if e.type == "legal_basis"})
        it = Item(
            source_id=SOURCE_ID, doc_kind="csms", key=number,
            canonical_url=_text(node, "link") or f"https://content.govdelivery.com/accounts/USDHSCBP/bulletins/{number}",
            title=f"CSMS #{number} - {clean_title}", published_at=published, credibility="A2",
            relevance=relevance, relevance_hits=hits, tags=legal, extra={"csms_number": number},
            summary=body[:1500] or None, entities=ents,
        )
        it.summaries = csms_summary(number, (published or "")[:10], clean_title, legal)
        items.append(it)
    return items
