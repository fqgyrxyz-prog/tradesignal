"""GDELT adapter. The article list below is SYNTHETIC: realistic GDELT artlist fields
(url, title, seendate, domain, language, sourcecountry), invented headlines and example.* domains."""
import json

import pytest

from tradesignal.sources import gdelt

ARTICLES = {"articles": [
    {"url": "https://news.example.com/us-raises-tariffs-on-steel?utm_source=x", "title": "US raises tariffs on steel imports from Vietnam",
     "seendate": "20261215T014500Z", "domain": "news.example.com", "language": "English", "sourcecountry": "United States"},
    {"url": "https://wire.example.org/a1", "title": "U.S. raises tariffs on steel imports from Vietnam - Example Wire",
     "seendate": "20261215T015000Z", "domain": "wire.example.org", "language": "English", "sourcecountry": "United Kingdom"},
    {"url": "https://in.example.net/b", "title": "India imposes anti-dumping duty on Chinese glass",
     "seendate": "20261215T012000Z", "domain": "in.example.net", "language": "English", "sourcecountry": "India"},
    {"url": "https://cn.example.cn/c", "title": "美国对越南钢材加征关税",
     "seendate": "20261215T010000Z", "domain": "cn.example.cn", "language": "Chinese", "sourcecountry": "China"},
    {"url": "https://vn.example.vn/d", "title": "Mỹ áp thuế chống bán phá giá với tôm Việt Nam",
     "seendate": "20261215T005500Z", "domain": "vn.example.vn", "language": "Vietnamese", "sourcecountry": "Vietnam"},
    {"url": "https://sport.example.com/e", "title": "Local team wins the cup",
     "seendate": "20261215T005000Z", "domain": "sport.example.com", "language": "English", "sourcecountry": "United States"},
]}


def test_query_url():
    u = gdelt.query_url(gdelt.TOPICS[0][1])
    assert u.startswith(gdelt.API + "?query=") and "mode=artlist" in u and "format=json" in u and "timespan=2h" in u


def test_parse_errors_surface():
    assert gdelt.parse_articles(b"") == []
    with pytest.raises(ValueError, match="limit requests"):
        gdelt.parse_articles(b"Please limit requests to one every 5 seconds")


def test_build_items_filters_and_dedupes():
    items = gdelt.build_items([("tariffs", ARTICLES["articles"])])
    titles = [i.title for i in items]
    assert "Local team wins the cup" not in titles                     # no trade word: dropped
    assert sum("raises tariffs on steel" in t for t in titles) == 1     # wire copy collapsed
    by = {i.title: i for i in items}
    assert by["US raises tariffs on steel imports from Vietnam"].relevance == 1.0
    assert by["India imposes anti-dumping duty on Chinese glass"].relevance == 0.4   # no US link: hidden
    assert by["美国对越南钢材加征关税"].relevance == 1.0
    assert by["Mỹ áp thuế chống bán phá giá với tôm Việt Nam"].relevance == 1.0
    us = by["US raises tariffs on steel imports from Vietnam"]
    assert us.canonical_url == "https://news.example.com/us-raises-tariffs-on-steel"   # tracking parameter removed
    assert us.published_at == "2026-12-15T01:45:00Z" and us.credibility == "B2" and us.summary is None
    assert us.extra["domain"] == "news.example.com" and "媒体：news.example.com" in us.summaries["summary_zh"]


def test_fetch_keeps_other_topics_when_one_fails():
    calls = []

    def get(url):
        calls.append(url)
        if len(calls) == 2:
            return b"Please limit requests to one every 5 seconds"
        return json.dumps(ARTICLES).encode()
    items = gdelt.fetch(get, pause=lambda s: None)
    assert len(calls) == len(gdelt.TOPICS) and items
    assert any("partial_errors" in i.extra for i in items)


def test_fetch_all_failing_raises():
    with pytest.raises(ValueError, match="all topic queries failed"):
        gdelt.fetch(lambda u: b"error", pause=lambda s: None)
