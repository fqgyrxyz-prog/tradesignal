"""Global trade news via the free GDELT DOC 2.0 API (https://api.gdeltproject.org/api/v2/doc/doc).

GDELT indexes world news in many languages. For each topic query we ask for the articles seen in the
last two hours (runs are every 30 minutes, so windows overlap and the known-id check drops repeats).

What is stored: title, link, outlet domain, outlet country, language and time only. Third-party article
text is never fetched or stored. Credibility is B2 (single media report) by definition.

Relevance: an article is shown (relevance 1.0) only when its title names both a trade measure and the
United States (in English, Chinese or Vietnamese). Trade titles without a U.S. link (e.g. India's own
antidumping duties) are stored hidden (0.4). Titles with neither are dropped.
"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from urllib.parse import urlencode

from ..entities import extract_entities
from ..normalize import canonical_url, title_similarity
from ..summaries import news_summary
from . import Item

SOURCE_ID = "GL-GDELT"
API = "https://api.gdeltproject.org/api/v2/doc/doc"
PAUSE_S = 6                      # GDELT asks for at most one request every 5 seconds
TIMESPAN = "2h"
MAX_RECORDS = 75

TOPICS: list[tuple[str, str]] = [
    ("tariffs", '(tariff OR tariffs OR "reciprocal tariffs" OR "section 232" OR "section 301" OR IEEPA)'),
    ("trade_remedies", '(antidumping OR "anti-dumping" OR countervailing OR "dumping margin" OR "anti-circumvention")'),
    ("customs_origin", '("country of origin" OR transshipment OR "duty evasion" OR "customs fraud" OR UFLPA OR "Customs and Border Protection")'),
    ("export_controls", '("export controls" OR "entity list" OR "Bureau of Industry and Security" OR OFAC)'),
    ("trade_deals", '("trade deal" OR "trade agreement" OR "trade talks" OR USMCA OR USTR)'),
]

_TRADE = {
    "en": re.compile(r"(?i)\b(tariffs?|duties|duty|anti-?dumping|countervailing|section 232|section 301|ieepa|customs|"
                     r"import ban|imports?|exports? controls?|export controls?|entity list|sanctions?|trade (?:deal|war|talks|"
                     r"agreement|pact|truce|policy|deficit|probe)|usmca|transshipment|country of origin|forced labor|uflpa|"
                     r"de minimis|levies|levy)\b"),
    "zh": re.compile(r"关税|反倾销|反补贴|出口管制|实体清单|原产地|转运|制裁|贸易协议|贸易谈判|贸易战|进口|海关"),
    "vi": re.compile(r"(?i)thuế|chống bán phá giá|chống trợ cấp|xuất xứ|lẩn tránh|kiểm soát xuất khẩu|hiệp định thương mại|"
                     r"đàm phán thương mại|trừng phạt|hải quan"),
}
_US = {
    "en": re.compile(r"\b(U\.S\.|US|USA|United States|America|American|Americans|Trump|Washington|USTR|CBP|White House|"
                     r"Commerce Department|Department of Commerce|Lutnick|Greer|Bessent|Congress|Senate)\b"),
    "zh": re.compile(r"美国|美方|美國|特朗普|川普|白宫|美商务部|美贸易代表"),
    "vi": re.compile(r"(?i)\bMỹ\b|Hoa Kỳ|Trump|Washington"),
}
_LANG = {"English": "en", "Chinese": "zh", "Vietnamese": "vi"}


def query_url(query: str, timespan: str = TIMESPAN) -> str:
    return API + "?" + urlencode({"query": query, "mode": "artlist", "format": "json", "maxrecords": MAX_RECORDS,
                                  "timespan": timespan, "sort": "datedesc"})


def parse_articles(raw: bytes) -> list[dict]:
    """GDELT answers errors (rate limit, bad query) with plain text, not JSON; surface them."""
    text = raw.decode("utf-8", "replace").strip()
    if not text:
        return []
    if not text.startswith("{"):
        raise ValueError(f"GDELT: {text[:160]}")
    return json.loads(text).get("articles", []) or []


def seen_iso(seendate: str | None) -> str | None:
    """'20261215T014500Z' -> '2026-12-15T01:45:00Z'."""
    try:
        return datetime.strptime(seendate or "", "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return None


def score(title: str, language: str | None) -> tuple[float, list[str]] | None:
    """(relevance, matched words) or None to drop. Languages other than en/zh/vi are kept only when the
    title carries English trade and US words (GDELT returns original-language titles)."""
    lang = _LANG.get(language or "", "en")
    trade = _TRADE[lang].findall(title) or (_TRADE["en"].findall(title) if lang != "en" else [])
    if not trade:
        return None
    us = _US[lang].findall(title) or (_US["en"].findall(title) if lang != "en" else [])
    hits = sorted({w.lower() if isinstance(w, str) else w for w in trade})[:6]
    return (1.0, hits) if us else (0.4, hits)


def clean_title(title: str) -> str:
    return re.sub(r"\s+", " ", title or "").strip()


def _norm_for_dupe(title: str) -> str:
    t = re.sub(r"\bU\.S\.(?=\W|$)", "US", title)
    return re.sub(r"\s+[-|–]\s+[^-|–]{2,40}$", "", t)          # drop " - Outlet Name"


def build_items(articles_by_topic: list[tuple[str, list[dict]]]) -> list[Item]:
    items: list[Item] = []
    kept_titles: list[str] = []
    seen_urls: set[str] = set()
    for topic, articles in articles_by_topic:
        for a in articles:
            url, title = a.get("url") or "", clean_title(a.get("title") or "")
            if not url or not title:
                continue
            curl = canonical_url(url)
            if curl in seen_urls:
                continue
            sc = score(title, a.get("language"))
            if sc is None:
                continue
            # the same wire story republished by many outlets: keep the first copy of a near-identical title
            norm = _norm_for_dupe(title)
            if any(title_similarity(norm, t) >= 0.8 for t in kept_titles):
                continue
            seen_urls.add(curl)
            kept_titles.append(norm)
            rel, hits = sc
            domain, country, lang = a.get("domain") or "", a.get("sourcecountry") or "", a.get("language") or ""
            it = Item(source_id=SOURCE_ID, doc_kind="news", key=curl, canonical_url=curl, title=title,
                      published_at=seen_iso(a.get("seendate")), credibility="B2", relevance=rel, relevance_hits=hits,
                      tags=[topic], extra={"domain": domain, "sourcecountry": country, "language": lang, "topic": topic},
                      summary=None)
            it.entities = extract_entities(title)
            it.summaries = news_summary(domain, country, lang)
            items.append(it)
    return items


def fetch(get, *, pause=time.sleep) -> list[Item]:
    results: list[tuple[str, list[dict]]] = []
    errors: list[str] = []
    for n, (topic, query) in enumerate(TOPICS):
        if n:
            pause(PAUSE_S)
        try:
            results.append((topic, parse_articles(get(query_url(query)))))
        except Exception as e:  # one topic failing must not lose the others
            errors.append(f"{topic}: {type(e).__name__}: {e}"[:200])
    if errors and not results:
        raise ValueError("GDELT: all topic queries failed; " + " | ".join(errors))
    items = build_items(results)
    if errors:
        for it in items[:1]:
            it.extra["partial_errors"] = errors
    return items
