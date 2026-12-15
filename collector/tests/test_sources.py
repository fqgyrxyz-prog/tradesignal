"""CSMS, CIT and CROSS adapters, template summaries, and the isolated source runner.

Fixtures are small hand-built samples in each source's format. CSMS titles and CIT rows are taken
from the public pages as seen on 2026-12-14 (U.S. government works); CROSS shapes are assumptions
until the first GitHub run confirms the real response.
"""
import json

import pytest

from tradesignal import main_sources
from tradesignal.sources import cit, cross, csms
from tradesignal.summaries import fr_summary

CSMS_FEED = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>U.S. Customs and Border Protection updates (100 bulletins)</title>
<item><title>CSMS # 70652318 - Flexibility for Initial Implementation of the Interim Final Rule (IFR) for Heightened Requirements for Foreign Importers of Record</title>
<link>https://content.govdelivery.com/accounts/USDHSCBP/bulletins/436119e</link>
<pubDate>Fri, 11 Dec 2026 14:54:24 -0500</pubDate><guid>70652318</guid>
<description>&lt;p&gt;CBP is providing flexibility for importers of record.&lt;/p&gt;</description></item>
<item><title>CSMS # 70641518 - Information: Quota Bulletin 27-208 2027 Cheddar Cheese</title>
<link>https://content.govdelivery.com/accounts/USDHSCBP/bulletins/435e76e</link>
<pubDate>Thu, 10 Dec 2026 13:16:24 -0500</pubDate><guid>70641518</guid><description>Quota</description></item>
<item><title>CSMS # 70639503 - ACE Production Standard Invasive Maintenance Window on Saturday, December 12, 2026</title>
<link>https://content.govdelivery.com/accounts/USDHSCBP/bulletins/435df8f</link>
<pubDate>Thu, 10 Dec 2026 11:05:49 -0500</pubDate><guid>70639503</guid><description>ACE</description></item>
<item><title>CSMS # 70000001 - GUIDANCE: Section 232 Duties on Imports of Batteries, new HTS 9903 provisions</title>
<link>https://content.govdelivery.com/accounts/USDHSCBP/bulletins/4000001</link>
<pubDate>Mon, 14 Dec 2026 09:00:00 -0500</pubDate><guid>70000001</guid>
<description>&lt;p&gt;Effective for entries on or after... products of Vietnam and China.&lt;/p&gt;</description></item>
<item><title>CBP Newsroom: something else</title><link>https://example.test/x</link><guid>abc</guid></item>
</channel></rss>"""

CIT_HTML = """<html><body><table>
<tr><th>Number</th><th>Caption</th><th>Date</th><th>Court No.</th><th>Judge</th><th>Jurisdiction</th></tr>
<tr><td>26-148</td><td>Coal. for Fair Trade in Ceramic Tile v. United States<br><em>Confidential version issued.</em></td>
<td>12/09/2026</td><td>25-00095</td><td>Laroski</td><td>1581(c)</td></tr>
<tr><td><a href="/sites/cit/files/26-147.pdf">26-147</a></td><td>Kaptan Demir Celik Endustrisi ve Ticaret A.S. v. United States</td>
<td>12/08/2026</td><td>24-00096</td><td>Katzmann</td><td>1581(c)</td></tr>
<tr><td><a href="https://www.cit.uscourts.gov/sites/cit/files/26-146.pdf">26-146</a></td>
<td>Comm. Overseeing Action for Lumber Int'l Trade Investigations or Negots. v. United States</td>
<td>12/04/2026</td><td>Consol. 19-00122</td><td>Barnett</td><td>1581(i)</td></tr>
</table></body></html>"""


# --- CSMS ---------------------------------------------------------------------------------------

def test_csms_parse_and_classify():
    items = {i.key: i for i in csms.parse_feed(CSMS_FEED)}
    assert set(items) == {"70652318", "70641518", "70639503", "70000001"}           # non-CSMS item skipped
    assert items["70639503"].relevance < 0.5 and items["70641518"].relevance < 0.5  # maintenance, quota bulletin
    assert items["70652318"].relevance >= 0.5                                         # importer of record
    hot = items["70000001"]
    assert hot.relevance == 1.0 and "section 232" in hot.relevance_hits
    assert hot.published_at == "2026-12-14T14:00:00Z"
    assert "Section 232" in hot.tags
    assert {e.value for e in hot.entities if e.type == "country"} == {"CN", "VN"}
    assert hot.summary.startswith("Effective for entries")                           # HTML stripped
    assert hot.summaries["summary_zh"].startswith("CBP 执行通知（CSMS） #70000001")
    assert "Thông báo CSMS" in hot.summaries["summary_vi"]


def test_csms_ids_are_stable():
    a = csms.parse_feed(CSMS_FEED)[0]
    b = csms.parse_feed(CSMS_FEED)[0]
    assert a.item_id == b.item_id


# --- CIT ----------------------------------------------------------------------------------------

def test_cit_table():
    items = {i.key: i for i in cit.parse_page(CIT_HTML)}
    assert set(items) == {"26-148", "26-147", "26-146"}
    k = items["26-147"]
    assert k.canonical_url == "https://www.cit.uscourts.gov/sites/cit/files/26-147.pdf"
    assert k.published_at == "2026-12-08" and k.extra["judge"] == "Katzmann" and k.tags == ["1581(c)"]
    assert items["26-148"].extra["public_version_pending"] is True                   # no PDF yet
    assert "Confidential version issued." in items["26-148"].title
    assert items["26-146"].extra["court_no"] == "Consol. 19-00122"
    assert "双反行政决定" in k.summaries["summary_zh"]
    assert "AD/CVD" in k.summaries["summary_en"]


def test_cit_missing_table_raises():
    with pytest.raises(ValueError):
        cit.parse_page("<html><p>maintenance</p></html>")


# --- CROSS --------------------------------------------------------------------------------------

def test_cross_shapes():
    from datetime import date
    rows = [{"rulingNumber": "N350001", "rulingDate": "2026-12-01T00:00:00", "subject": "The country of origin of a "
             "steel chair frame assembled in Vietnam", "categories": [{"name": "Origin"}, {"name": "Marking"}],
             "tariffs": ["9401.71.0011"], "isRevoked": False},
            {"rulingNumber": "N350002", "rulingDate": "12/02/2026", "subject": "Tariff classification of a toy",
             "categories": "Classification", "tariffs": "9503.00.0073"},
            {"rulingNumber": "H300000", "rulingDate": "2025-01-01", "subject": "old"}]
    for payload in ({"rulings": rows}, rows, {"data": {"content": rows}}):
        items = {i.key: i for i in cross.parse_search(json.dumps(payload).encode(), today=date(2026, 12, 14))}
        assert set(items) == {"N350001", "N350002"}                                   # older than 60 days dropped
        o = items["N350001"]
        assert o.relevance == 1.0 and o.tags == ["Origin", "Marking"] and o.published_at == "2026-12-01"
        assert o.canonical_url == "https://rulings.cbp.gov/ruling/N350001"
        assert "越南" in o.summaries["summary_zh"]
        assert items["N350002"].relevance < 0.5


def test_cross_unknown_shape_explains_itself():
    with pytest.raises(ValueError, match="dict keys=status,message"):
        cross.parse_search(b'{"status": 500, "message": "error"}')


# --- summaries ----------------------------------------------------------------------------------

def test_fr_summary_three_languages():
    s = fr_summary({"agencies": ["International Trade Administration"],
                    "subject": "Carbon and Certain Alloy Steel Wire Rod from Mexico",
                    "stage_detail": "admin_review:preliminary", "case_numbers": ["A-201-830"],
                    "countries": ["MX"], "products": ["steel"], "effective_on": "on_publication"})
    assert s["summary_zh"] == ("FR 预公开文件（商务部国际贸易管理局（ITA））：Carbon and Certain Alloy Steel Wire Rod from "
                               "Mexico；程序：行政复审 · 初裁/初步结果；案号：A-201-830；涉及国家：墨西哥；产品类别：钢；"
                               "适用日期：刊登当日")
    assert "administrative review · preliminary" in s["summary_en"] and "Case: A-201-830" in s["summary_en"]
    assert "rà soát hành chính" in s["summary_vi"] and "Mexico" in s["summary_vi"]


# --- runner -------------------------------------------------------------------------------------

def test_runner_isolates_failures_and_skips_known():
    feeds = {csms.FEED_URL: CSMS_FEED, cit.PAGE_URL: CIT_HTML.encode()}

    def get(url):
        if url in feeds:
            return feeds[url]
        raise RuntimeError("HTTP 403")                                               # CROSS blocked

    known_csms = csms.parse_feed(CSMS_FEED)[0].item_id
    known_cit_pending = [i for i in cit.parse_page(CIT_HTML) if i.key == "26-148"][0].item_id
    posted = []

    def api_post(path, body):
        posted.append((path, body))
        if path == "/api/collector/known":
            return json.dumps({"known": [i for i in body["item_ids"] if i in (known_csms, known_cit_pending)]}).encode()
        return b"{}"

    report = main_sources.run("https://api.test", "tok", get=get, api_post=api_post, adapters=[a for a in main_sources.ALL_ADAPTERS if a[0] not in ("GL-GDELT", "US-ITC-IDS", "US-ITC-FR", "US-WH", "US-USTR-PRESS")])
    assert report["US-CBP-CSMS"] == {"read": 4, "sent": 3}
    assert report["US-CIT-SLIP"] == {"read": 3, "sent": 3}                            # pending one is re-sent
    assert "RuntimeError" in report["US-CBP-CROSS"]["error"]
    runs = [r for p, b in posted if p == "/api/ingest" for r in b["runs"]]
    cross_run = [r for r in runs if r["source_id"] == "US-CBP-CROSS"][0]
    assert cross_run["error_type"] == "RuntimeError"
    ok_run = [r for r in runs if r["source_id"] == "US-CBP-CSMS"][0]
    assert ok_run["new_count"] == 3 and ok_run.get("error_type") is None


def test_cross_disabled_by_default():
    ids = [sid for sid, _ in main_sources.enabled_adapters()]
    assert ids == ["US-CBP-CSMS", "US-CIT-SLIP", "US-CBP-BULLETIN", "GL-GDELT", "US-ITC-FR", "US-WH", "US-USTR-PRESS"]
