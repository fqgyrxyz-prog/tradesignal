"""White House: presidential actions (executive orders, proclamations, memoranda) and fact sheets,
from the official WordPress RSS feeds of whitehouse.gov (public domain, U.S. Government work).

Only trade-related releases are kept: a trade term in the title (relevance 1.0), or at least two distinct
trade terms in the first part of the text (0.6). Everything else (crime, holidays, nominations...) is dropped.
"""
from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from datetime import timezone
from email.utils import parsedate_to_datetime

from ..entities import extract_entities
from ..summaries import wh_summary
from . import Item
from .csms import strip_html

SOURCE_ID = "US-WH"
FEEDS = ["https://www.whitehouse.gov/presidential-actions/feed/", "https://www.whitehouse.gov/fact-sheets/feed/"]
MAX_BYTES = 8 * 1024 * 1024
_CONTENT = "{http://purl.org/rss/1.0/modules/content/}encoded"
TRADE_TERMS = ["tariff", "tariffs", "duties", "duty-free", "import", "imports", "importation", "export", "exports",
               "trade", "trading partner", "section 232", "section 301", "section 201", "section 122", "ieepa",
               "customs", "harmonized tariff schedule", "htsus", "usmca", "de minimis", "reciprocal", "quota",
               "antidumping", "countervailing", "trade agreement", "trade deal", "port of entry", "supply chain",
               "steel", "aluminum", "semiconductor", "critical minerals", "export control", "sanctions", "forced labor"]
_TYPES = ("Executive Orders", "Proclamations", "Presidential Memoranda", "Nominations & Withdrawals", "Fact Sheets")


def trade_hits(text: str) -> list[str]:
    low = text.lower()
    return [k for k in TRADE_TERMS if re.search(r"(?<![a-z0-9])" + re.escape(k) + r"(?![a-z0-9])", low)]


def _text(node, tag: str) -> str:
    el = node.find(tag)
    return (el.text or "").strip() if el is not None and el.text else ""


def parse_feed(data: bytes) -> list[Item]:
    root = ET.fromstring(data)
    items: list[Item] = []
    for node in root.iter("item"):
        title = html.unescape(_text(node, "title"))
        link = _text(node, "link")
        if not title or not link:
            continue
        cats = [html.unescape((c.text or "").strip()) for c in node.findall("category")]
        wh_type = next((c for c in cats if c in _TYPES), "")
        body = strip_html(_text(node, _CONTENT) or _text(node, "description"))
        title_hits = trade_hits(title)
        body_hits = trade_hits(body[:6000])
        if title_hits:
            rel = 1.0
        elif len(set(body_hits) - {"trade", "supply chain"}) >= 2:
            rel = 0.6
        else:
            continue
        published = None
        try:
            published = parsedate_to_datetime(_text(node, "pubDate")).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except (TypeError, ValueError):
            pass
        m = re.search(r"whitehouse\.gov/([a-z-]+)/(\d{4})/(\d{2})/([^/?#]+)", link)
        key = f"{m.group(1)}/{m.group(2)}/{m.group(3)}/{m.group(4)}" if m else link
        it = Item(source_id=SOURCE_ID, doc_kind="wh_action", key=key, canonical_url=link, title=title,
                  published_at=published, credibility="A2" if wh_type == "Fact Sheets" else "A1", relevance=rel,
                  relevance_hits=title_hits or body_hits, tags=[wh_type] if wh_type else [],
                  extra={"wh_type": wh_type, "categories": cats}, summary=body[:2400] or None)
        it.entities = extract_entities(f"{title} {body[:3000]}")
        it.summaries = wh_summary(wh_type, (published or "")[:10])
        items.append(it)
    return items


def fetch(get, diag=None) -> list[Item]:
    seen: dict[str, Item] = {}
    errors = []
    for url in FEEDS:
        try:
            for it in parse_feed(get(url)):
                seen.setdefault(it.key, it)
        except Exception as e:                       # one feed failing does not hide the other
            errors.append(f"{url}: {type(e).__name__}: {e}"[:200])
    if errors and len(errors) == len(FEEDS):
        raise RuntimeError("; ".join(errors))
    if errors and diag:                          # one feed down: keep the other, but leave a trace (monitor 2026-12-24)
        diag("whitehouse_feed_errors.json", {"errors": errors})
    return list(seen.values())
