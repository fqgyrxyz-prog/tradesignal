from tradesignal import zh
from tradesignal.sources import ustr, whitehouse

# Synthetic feed/page in the published formats (not real releases).
FEED = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel><title>Presidential Actions</title>
<item><title>Adjusting Imports of Widgets Into the United States</title>
<link>https://www.whitehouse.gov/presidential-actions/2099/01/adjusting-imports-of-widgets-into-the-united-states/</link>
<pubDate>Fri, 02 Jan 2099 21:37:30 +0000</pubDate><category><![CDATA[Presidential Actions]]></category><category><![CDATA[Proclamations]]></category>
<content:encoded><![CDATA[<p>By the authority vested in me ... section 232 of the Trade Expansion Act of 1962 ...</p>]]></content:encoded></item>
<item><title>Honoring Service Members on Active Duty</title>
<link>https://www.whitehouse.gov/presidential-actions/2099/01/honoring-service-members/</link>
<pubDate>Fri, 02 Jan 2099 20:00:00 +0000</pubDate><category>Proclamations</category>
<content:encoded><![CDATA[<p>Our troops ...</p>]]></content:encoded></item>
<item><title>Establishing a Widget Council</title>
<link>https://www.whitehouse.gov/presidential-actions/2099/01/establishing-a-widget-council/</link>
<pubDate>Thu, 01 Jan 2099 16:14:28 +0000</pubDate><category>Executive Orders</category>
<content:encoded><![CDATA[<p>The Council shall review tariffs and customs enforcement affecting imports ...</p>]]></content:encoded></item>
</channel></rss>"""

PAGE = """<ul class="listing">
<li>2099-01-14<br><a href="https://ustr.gov/about/policy-offices/press-office/press-releases/2099/january/ambassador-issues-statement-widget-trade-agreement">Ambassador Issues Statement on the Widget Trade Agreement</a></li>
<li>2099-01-11<br><a href="/about/policy-offices/press-office/press-releases/2099/january/ustr-makes-determinations-section-301-investigation-widgetland">USTR Makes Determinations in Section 301 Investigation of Widgetland</a></li>
<li>2099-01-07<br><a href="/about/policy-offices/press-office/press-releases/2099/january/road-widgetville">On the Road in Widgetville: Ambassador Tours Hubs</a></li>
</ul><a href="/about/policy-offices/press-office/press-releases/2099">2099</a>"""


def test_whitehouse_feed():
    items = {i.title: i for i in whitehouse.parse_feed(FEED)}
    assert set(items) == {"Adjusting Imports of Widgets Into the United States", "Establishing a Widget Council"}
    a = items["Adjusting Imports of Widgets Into the United States"]
    assert a.relevance == 1.0 and a.extra["wh_type"] == "Proclamations" and a.credibility == "A1"
    assert a.published_at == "2099-01-02T21:37:30Z" and a.key == "presidential-actions/2099/01/adjusting-imports-of-widgets-into-the-united-states"
    assert items["Establishing a Widget Council"].relevance == 0.6
    assert "总统公告" in a.summaries["summary_zh"]


def test_whitehouse_one_feed_failing():
    def get(url):
        if "fact-sheets" in url:
            raise RuntimeError("HTTP 403")
        return FEED
    assert len(whitehouse.fetch(get)) == 2


def test_ustr_page():
    items = ustr.parse_page(PAGE)
    assert [i.published_at for i in items] == ["2099-01-14", "2099-01-11", "2099-01-07"]
    assert items[1].canonical_url.startswith("https://ustr.gov/about/policy-offices/")
    assert items[2].relevance == 0.4 and items[0].relevance == 1.0


def test_ustr_layout_change_fails_with_diag():
    import pytest
    seen = {}
    with pytest.raises(ValueError):
        ustr.fetch(lambda url: b"<html>new layout</html>", diag=lambda n, d: seen.update({n: d}))
    assert "new layout" in seen["ustr_page.json"]["head"]


def test_zh_editor():
    r = zh.for_item({"item_id": "x", "doc_kind": "ustr_press", "title": "USTR Makes Determinations", "summary": None})
    assert r["zh_method"] == "editor" and r["title_zh"] is None
