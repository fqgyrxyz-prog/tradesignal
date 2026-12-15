"""Customs Bulletin adapter. The PDF here is SYNTHETIC (built in the test) to mimic the layout of a
real issue: running header, '◆' separators, capitals headings followed by AGENCY:/ACTION:/SUMMARY:,
PRA notices, and a reprinted CIT slip opinion. It is not a real CBP document."""
import json

import pymupdf

from tradesignal import main_sources
from tradesignal.sources import bulletin

HDR = "CUSTOMS BULLETIN AND DECISIONS, VOL. 60, NO. 49, DECEMBER 9, 2026"
PAGES = [
    [HDR, "U.S. Customs and Border Protection", "◆", "19 CFR PART 177",
     "PROPOSED REVOCATION OF ONE RULING LETTER AND",
     "PROPOSED REVOCATION OF TREATMENT RELATING TO",
     "THE TARIFF CLASSIFICATION OF CERTAIN LED LAMPS",
     "AGENCY: U.S. Customs and Border Protection (CBP), Department of",
     "Homeland Security.",
     "ACTION: Notice of proposed revocation of one ruling letter, and",
     "proposed revocation of treatment relating to the tariff classifica-",
     "tion of certain LED lamps.",
     "SUMMARY: Pursuant to section 625(c), Tariff Act of 1930 (19 U.S.C.",
     "1625(c)), CBP intends to revoke New York Ruling Letter (NY) N312345",
     "concerning the tariff classification of certain LED lamps under",
     "heading 9405, HTSUS.",
     "DATE: Comments must be received on or before January 8, 2027."],
    ["2", HDR, "◆",
     "AGENCY INFORMATION COLLECTION ACTIVITIES:",
     "EXTENSION; ENTRY OF ARTICLES FOR EXHIBITION",
     "AGENCY: U.S. Customs and Border Protection (CBP), Department of",
     "Homeland Security.",
     "ACTION: 60-Day notice and request for comments; extension of an",
     "existing collection of information.",
     "SUMMARY: The Department of Homeland Security will be submitting",
     "the following information collection request.",
     "DATES: Comments are encouraged and must be submitted no later",
     "than February 9, 2027."],
    [HDR, "U.S. Court of International Trade", "◆", "Slip Op. 26-140",
     "OMAN ALUMINIUM ROLLING CO. SPC, Plaintiff, v. UNITED STATES,",
     "Defendant.", "OPINION", "The court sustains Commerce's remand redetermination."],
]


def make_pdf() -> bytes:
    doc = pymupdf.open()
    for lines in PAGES:
        page = doc.new_page()
        page.insert_text((40, 50), "\n".join(lines), fontsize=9)
    return doc.tobytes()


LISTING = """<html><body><h1>Customs Bulletin and Decisions</h1><ul>
<li><a href="/sites/default/files/2026-12/vol_60_no_49_complete.pdf">Vol. 60, No. 49, December 9, 2026</a></li>
<li><a href="/sites/default/files/2026-12/vol_60_no_48_complete.pdf">Vol. 60, No. 48, December 2, 2026</a></li>
<li><a href="/sites/default/files/2026-11/Vol_60_No_47_Complete.pdf">Vol 60 No 47</a></li>
<li><a href="/trade/rulings">Rulings</a></li></ul></body></html>"""


def test_listing():
    issues = bulletin.parse_listing(LISTING)
    assert [i["key"] for i in issues] == ["60-49", "60-48", "60-47"]
    assert issues[0]["pdf"] == "https://www.cbp.gov/sites/default/files/2026-12/vol_60_no_49_complete.pdf"


def test_parse_issue():
    parsed = bulletin.parse_issue_pages(bulletin.pdf_pages(make_pdf()))
    assert (parsed["vol"], parsed["no"], parsed["date"]) == (60, 49, "2026-12-09")
    heads = [n["heading"] for n in parsed["notices"]]
    assert heads == ["PROPOSED REVOCATION OF ONE RULING LETTER AND PROPOSED REVOCATION OF TREATMENT RELATING TO "
                     "THE TARIFF CLASSIFICATION OF CERTAIN LED LAMPS",
                     "AGENCY INFORMATION COLLECTION ACTIVITIES: EXTENSION; ENTRY OF ARTICLES FOR EXHIBITION"]
    first = parsed["notices"][0]
    assert first["page"] == 1
    assert first["action"].startswith("Notice of proposed revocation of one ruling letter") and "classification" in first["action"]
    assert "N312345" in first["summary"] and "9405" in first["summary"] and "DATE" not in first["summary"]
    assert parsed["slip_ops"] == ["26-140"]                    # court decision is not a notice


def test_build_items_and_relevance():
    parsed = bulletin.parse_issue_pages(bulletin.pdf_pages(make_pdf()))
    meta = bulletin.parse_listing(LISTING)[0]
    items = bulletin.build_items(meta, parsed)
    issue, led, pra = items
    assert issue.key == "60-49" and issue.title == "Customs Bulletin and Decisions Vol. 60, No. 49 (2026-12-09)"
    assert issue.item_id == bulletin.issue_item_id("60-49")
    assert led.title.startswith("CB 60-49: Proposed Revocation of One Ruling Letter and") and "LED Lamps" in led.title
    assert led.relevance == 1.0 and led.tags == ["ruling_revocation"] and led.canonical_url.endswith("#page=1")
    assert pra.relevance == 0.3                                 # routine PRA notice: stored but hidden
    assert "第 60 卷第 49 期" in led.summaries["summary_zh"] and "页码：1" in led.summaries["summary_zh"]


def test_fetch_downloads_only_new_issues():
    pdf = make_pdf()
    fetched = []
    get = lambda url: LISTING.encode()
    get_pdf = lambda url: fetched.append(url) or pdf
    known = lambda ids: {bulletin.issue_item_id("60-49")}       # newest already stored
    items = main_sources.fetch_bulletin(get, known=known, get_pdf=get_pdf)
    assert fetched == ["https://www.cbp.gov/sites/default/files/2026-12/vol_60_no_48_complete.pdf",
                       "https://www.cbp.gov/sites/default/files/2026-11/Vol_60_No_47_Complete.pdf"]
    assert len(items) == 6


def test_run_passes_known_to_bulletin_only():
    calls = []

    def api_post(path, body):
        calls.append(path)
        return json.dumps({"known": []}).encode()
    seen = {}
    def fake_bulletin(get, known=None):
        seen["known"] = known(["x"])
        return []
    rep = main_sources.run("", "", get=lambda u: b"", api_post=api_post,
                           adapters=[(bulletin.SOURCE_ID, fake_bulletin)])
    assert seen["known"] == set() and rep[bulletin.SOURCE_ID] == {"read": 0, "sent": 0}


def test_heading_ignores_section_labels_and_docket_lines():
    pages = [["\n".join([HDR, "GENERAL NOTICES", "19 CFR PART 177", "[USCBP-2026-0101]",
                         "MODIFICATION OF ONE RULING LETTER RELATING TO THE",
                         "TARIFF CLASSIFICATION OF STEEL WHEELS",
                         "AGENCY: U.S. Customs and Border Protection (CBP).",
                         "ACTION: Notice of modification of one ruling letter."])]]
    parsed = bulletin.parse_issue_pages(["\n".join(p) for p in pages])
    assert [n["heading"] for n in parsed["notices"]] == [
        "MODIFICATION OF ONE RULING LETTER RELATING TO THE TARIFF CLASSIFICATION OF STEEL WHEELS"]


def test_unreadable_pdf_is_recorded_not_retried():
    get = lambda url: LISTING.encode()
    def get_pdf(url):
        raise ValueError("response too large")
    items = main_sources.fetch_bulletin(get, known=lambda ids: set(), get_pdf=get_pdf)
    assert [i.key for i in items] == ["60-49", "60-48"] and all("unread" in i.tags for i in items)
    assert items[0].item_id == bulletin.issue_item_id("60-49")


def test_listing_skips_index_pdfs_and_old_volumes():
    html = """<a href="/sites/default/files/assets/documents/2019-Feb/Vol_53_No_3_Index_0.pdf">Vol 53 No 3</a>
              <a href="/sites/default/files/2026-12/vol_60_no_49_complete.pdf">Vol. 60, No. 49</a>
              <a href="/sites/default/files/2025-12/vol_59_no_50_complete.pdf">Vol. 59, No. 50</a>
              <a href="/sites/default/files/2024-12/vol_58_no_49_complete.pdf">Vol. 58, No. 49</a>"""
    assert [i["key"] for i in bulletin.parse_listing(html, min_vol=59)] == ["60-49", "59-50"]


def test_follows_current_volume_page_when_main_page_has_no_issue_pdfs(tmp_path, monkeypatch):
    from datetime import datetime
    monkeypatch.setattr(main_sources, "DIAG_DIR", str(tmp_path))
    main = """<a href="/sites/default/files/assets/documents/2019-Feb/Vol_53_No_3_Index_0.pdf">Index</a>
              <a href="https://www.cbp.gov/trade/rulings/bulletin-decisions/bulletin-decisions-2026">Customs Bulletin and Decisions 2026</a>
              <a href="https://www.cbp.gov/trade/rulings/bulletin-decisions/bulletin-decisions-2025">Customs Bulletin and Decisions 2025</a>"""
    pages = {bulletin.PAGE_URL: main,
             "https://www.cbp.gov/trade/rulings/bulletin-decisions/bulletin-decisions-2026": LISTING}
    get = lambda url: pages[url].encode()
    items = main_sources.fetch_bulletin(get, known=lambda ids: set(bulletin.issue_item_id(k) for k in ("60-48", "60-47")),
                                        get_pdf=lambda url: make_pdf(), today=datetime(2026, 12, 15))
    assert {i.key for i in items} == {"60-49", "60-49-1", "60-49-2"}
    diag = json.loads((tmp_path / "bulletin_links.json").read_text(encoding="utf-8"))
    assert diag["followed"] == ["https://www.cbp.gov/trade/rulings/bulletin-decisions/bulletin-decisions-2026"]


def test_no_current_issues_fails_visibly(tmp_path, monkeypatch):
    import pytest
    monkeypatch.setattr(main_sources, "DIAG_DIR", str(tmp_path))
    get = lambda url: b'<a href="/x/Vol_53_No_3_Index_0.pdf">old</a>'
    with pytest.raises(ValueError, match="no Vol"):
        main_sources.fetch_bulletin(get, known=lambda ids: set())
    assert (tmp_path / "bulletin_links.json").exists()


# Link layout of the real listing page as captured by the diagnostics file on 2026-12-15 (public page)
REAL_MAIN = """
<a href="https://www.cbp.gov/document/bulletins/customs-bulletin-weekly-vol-60-december-9-2026-no-40">Customs Bulletin Weekly Vol 60, December 9, 2026, No. 40</a>
<a href="https://www.cbp.gov/document/bulletins/customs-bulletin-weekly-vol-60-december-2-2026-no-39">Customs Bulletin Weekly Vol 60, December 2, 2026, No. 39</a>
<a href="https://www.cbp.gov/document/bulletins/customs-bulletin-weekly-vol-59-july-16-2024-no-29">Customs Bulletin Weekly, Vol. 59, July 16, 2025, No. 29</a>
<a href="https://www.cbp.gov/document/bulletins/customs-bulletin-weekly-vol-57-january-3-2024-no-49">Customs Bulletin Weekly, Vol. 57, January 3, 2024, No. 49</a>
<a href="/sites/default/files/assets/documents/2019-Feb/Vol_53_No_3_Index_0.pdf">Vol 53 No 3 Index</a>"""


def test_issue_links_from_real_layout():
    issues = bulletin.parse_issue_links(bulletin.page_links(REAL_MAIN), min_vol=59)
    assert [(i["key"], i["date"]) for i in issues] == [("60-40", "2026-12-09"), ("60-39", "2026-12-02"), ("59-29", "2025-07-16")]


def test_fetch_via_issue_document_pages(tmp_path, monkeypatch):
    from datetime import datetime
    monkeypatch.setattr(main_sources, "DIAG_DIR", str(tmp_path))
    p40 = "https://www.cbp.gov/document/bulletins/customs-bulletin-weekly-vol-60-december-9-2026-no-40"
    p39 = "https://www.cbp.gov/document/bulletins/customs-bulletin-weekly-vol-60-december-2-2026-no-39"
    pages = {bulletin.PAGE_URL: REAL_MAIN,
             p40: '<a href="/sites/default/files/2026-12/vol_60_no_40_complete.pdf">Download</a>',
             p39: '<p>no file yet</p>'}
    got_pdf = []
    items = main_sources.fetch_bulletin(lambda u: pages[u].encode(), known=lambda ids: set(),
                                        get_pdf=lambda u: got_pdf.append(u) or make_pdf(), today=datetime(2026, 12, 15))
    assert got_pdf == ["https://www.cbp.gov/sites/default/files/2026-12/vol_60_no_40_complete.pdf"]
    keys = [i.key for i in items]
    assert keys == ["60-40", "60-40-1", "60-40-2"]      # 60-39 has no PDF yet: skipped, retried next run


def test_smart_title_parentheses_and_states():
    assert bulletin.smart_title("ACCREDITATION AND APPROVAL OF INTERTEK USA, INC. (TEXAS CITY, TX), AS A COMMERCIAL "
                                "GAUGER AND LABORATORY") == \
        "Accreditation and Approval of Intertek USA, Inc. (Texas City, TX), as a Commercial Gauger and Laboratory"


def test_issue_without_notices_leaves_diagnostics(tmp_path, monkeypatch):
    import pymupdf
    from datetime import datetime
    monkeypatch.setattr(main_sources, "DIAG_DIR", str(tmp_path))
    doc = pymupdf.open(); doc.new_page().insert_text((40, 50), "U.S. Court of International Trade\nSlip Op. 26-150", fontsize=9)
    pdf = doc.tobytes()
    p40 = "https://www.cbp.gov/document/bulletins/customs-bulletin-weekly-vol-60-december-9-2026-no-40"
    pages = {bulletin.PAGE_URL: REAL_MAIN, p40: '<a href="/sites/default/files/2026-12/26_1209_bulletin_vol_60_no_40.pdf">PDF</a>'}
    known = {bulletin.issue_item_id("60-39"), bulletin.issue_item_id("59-29")}
    items = main_sources.fetch_bulletin(lambda u: pages[u].encode(), known=lambda ids: known, get_pdf=lambda u: pdf,
                                        today=datetime(2026, 12, 15))
    assert [i.key for i in items] == ["60-40"]
    d = json.loads((tmp_path / "bulletin_issue_60-40.json").read_text(encoding="utf-8"))
    assert d["agency_lines"] == 0 and d["slip_ops"] == ["26-150"] and "Slip Op. 26-150" in d["first_pages"][0]


def test_smart_title_keeps_acronyms_in_parentheses():
    assert bulletin.smart_title("DOCUMENT IMAGE SYSTEM (DIS) PILOT FOR USED SELF-PROPELLED VEHICLES") == \
        "Document Image System (DIS) Pilot for Used Self-propelled Vehicles"
    assert bulletin.smart_title("ANNOUNCEMENT OF THE CLIENT REPRESENTATIVE TECHNICAL ASSISTANCE PORTAL (CRTAP) TEST") == \
        "Announcement of the Client Representative Technical Assistance Portal (CRTAP) Test"


def test_ligatures_normalised():
    import unicodedata
    assert unicodedata.normalize("NFKC", "Interim \ufb01nal rule") == "Interim final rule"   # what pdf_pages applies


def test_cafc_caption():
    page = ("U.S. Court of Appeals for the\nFederal Circuit\n◆\nKAPTAN DEMIR CELIK ENDUSTRISI VE TICARET A.S., Plaintiff-Appellant\n"
            "ICDAS CELIK, Plaintiff v.\nUNITED \nSTATES, REBAR \nTRADE ACTION \nCOALITION, Defendants-\nAppellees\nAppeal No. 2025–1559\n")
    assert bulletin.cafc_cases([page]) == ["Appeal No. 2025-1559 (KAPTAN DEMIR CELIK ENDUSTRISI VE TICARET A.S. v. United States)"]
