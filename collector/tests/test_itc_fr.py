from datetime import datetime, timezone

from tradesignal import zh
from tradesignal.sources import itc_fr

# Titles in the form USITC uses in the Federal Register (synthetic records, not real cases).
RESULTS = [
    {"document_number": "2099-00001", "publication_date": "2099-01-05", "html_url": "https://www.federalregister.gov/d/2099-00001",
     "title": "Gas Powered Widgets From Thailand; Institution of Anti-Dumping Duty and Countervailing Duty Investigations and Scheduling of Preliminary Phase Investigations",
     "abstract": "The Commission hereby gives notice of the institution of investigations and commencement of preliminary phase antidumping and countervailing duty investigation Nos. 701-TA-913 and 731-TA-1915 (Preliminary)."},
    {"document_number": "2099-00002", "publication_date": "2099-01-05",
     "title": "Certain Electronic Control Units and Products Containing the Same; Institution of Investigation", "abstract": ""},
    {"document_number": "2099-00003", "publication_date": "2099-01-04",
     "title": "Certain Widgets; Notice of Receipt of Complaint; Solicitation of Comments Relating to the Public Interest", "abstract": ""},
    {"document_number": "2099-00004", "publication_date": "2099-01-04",
     "title": "Railway Widgets From Mexico; Determinations", "abstract": "The Commission instituted these investigations ... determines"},
    {"document_number": "2099-00005", "publication_date": "2099-01-03",
     "title": "Widget Bricks From China; Scheduling of Expedited Five-Year Reviews", "abstract": "instituted five-year reviews"},
    {"document_number": "2099-00006", "publication_date": "2099-01-03",
     "title": "Seamless Widgets From Georgia and India", "abstract": "The Commission hereby gives notice of the institution of investigations Nos. 701-TA-910 and 731-TA-1911-1912 (Preliminary) antidumping"},
    {"document_number": "2099-00007", "publication_date": "2099-01-02",
     "title": "Steel Widgets From Japan; Institution of a Five-Year Review", "abstract": ""},
]


def test_classify_and_build():
    items = {i.key: i for i in itc_fr.build_items(RESULTS)}
    assert set(items) == {"2099-00001", "2099-00002", "2099-00003", "2099-00006", "2099-00007"}
    assert items["2099-00001"].title == "USITC 701-TA-913 and 731-TA-1915 (Preliminary): Gas Powered Widgets From Thailand"
    assert items["2099-00002"].title.startswith("USITC new case (Section 337): Certain Electronic Control Units")
    assert items["2099-00003"].extra["inv_kind"] == "section_337"
    assert items["2099-00006"].extra["inv_numbers"] == ["701-TA-910", "731-TA-1911-1912"]
    assert items["2099-00007"].extra["inv_kind"] == "sunset"
    assert items["2099-00001"].canonical_url.endswith("2099-00001")


def test_zh_titles():
    assert zh.itc_title_zh("USITC 701-TA-913 and 731-TA-1915 (Preliminary): Hardwood Plywood From Vietnam") == \
        "USITC 新立案 701-TA-913、731-TA-1915（初步调查阶段）：来自越南的硬木胶合板"
    assert zh.itc_title_zh("USITC new case (Section 337 complaint): Certain Widgets") == \
        "USITC 收到 337 申诉（尚未立案）：Certain Widgets"
    assert zh.itc_title_zh("USITC new case (Five-year review): Steel Widgets From Japan").startswith("USITC 新立案（日落复审启动）：来自日本的")


def test_api_url():
    u = itc_fr.api_url(datetime(2099, 2, 15, tzinfo=timezone.utc))
    assert "international-trade-commission" in u and "2099-01-01" in u


def test_real_title_shapes():
    # shapes seen in the Federal Register in Nov-Dec 2026 (synthetic product names)
    res = [
        {"document_number": "2099-1", "publication_date": "2099-01-03",
         "title": "Gas Powered Widgets From Thailand, Institution of Antidumping and Countervailing Duty Investigations and Scheduling of Preliminary Phase Investigations",
         "abstract": "", "docket_ids": ["Investigation Nos. 701-TA-913 and 731-TA-1915 (Preliminary)"]},
        {"document_number": "2099-2", "publication_date": "2099-01-03",
         "title": "Seamless Widget Pipe From Georgia and India", "abstract": None,
         "docket_ids": ["Investigation Nos. 701-TA-910 and 731-TA-1911-1912 (Preliminary)"]},
        {"document_number": "2099-3", "publication_date": "2099-01-15",
         "title": "Notice of Receipt of Complaint; Solicitation of Comments Relating to the Public Interest",
         "abstract": "Notice is hereby given that the U.S. International Trade Commission has received a complaint entitled Certain 3D Widget Chips and Products Containing the Same, DN 3960; the Commission is soliciting comments on any public interest issues raised by the complaint.",
         "docket_ids": []},
        {"document_number": "2099-4", "publication_date": "2099-01-11",
         "title": "Certain Electronic Widgets; Notice of Institution of Investigation", "abstract": "",
         "docket_ids": ["Investigation No. 337-TA-1475"]},
        {"document_number": "2099-5", "publication_date": "2099-01-09",
         "title": "Railway Widgets From Mexico; Determinations", "abstract": None,
         "docket_ids": ["Investigation Nos. 701-TA-909 and 731-TA-1910 (Preliminary)"]},
    ]
    items = {i.key: i for i in itc_fr.build_items(res)}
    assert set(items) == {"2099-1", "2099-2", "2099-3", "2099-4"}
    assert items["2099-1"].title == "USITC 701-TA-913 and 731-TA-1915 (Preliminary): Gas Powered Widgets From Thailand"
    assert items["2099-2"].title == "USITC 701-TA-910 and 731-TA-1911-1912 (Preliminary): Seamless Widget Pipe From Georgia and India"
    assert items["2099-3"].title == "USITC DN 3960 (Section 337 complaint): Certain 3D Widget Chips and Products Containing the Same"
    assert items["2099-4"].title == "USITC 337-TA-1475 (Section 337): Certain Electronic Widgets"
    assert zh.itc_title_zh(items["2099-3"].title) == "USITC 收到 337 申诉 DN 3960（尚未立案）：Certain 3D Widget Chips and Products Containing the Same"
