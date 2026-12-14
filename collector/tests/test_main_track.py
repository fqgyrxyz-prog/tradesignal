"""Main track: PDF header parsing and published/withdrawn resolution.

The notice texts below are SYNTHETIC, written in the Federal Register's standard header layout
(including its en-dash case numbers). They are not copies of real notices.
"""
import json

import pymupdf
import pytest

from tradesignal import main_fr
from tradesignal.fr_pdf import parse_effective, parse_notice_text, pdf_to_text

ITA_FINAL = """This document is scheduled to be published in the Federal Register on 12/15/2026
DEPARTMENT OF COMMERCE
International Trade Administration
[A–201–830]
Carbon and Certain Alloy Steel Wire Rod From Mexico: Final Results of Antidumping Duty
Administrative Review; 2024–2025
AGENCY: Enforcement and Compliance, International Trade Administration, Department of Commerce.
SUMMARY: On June 3, 2026, Commerce published the preliminary results of this review and an
invitation to comment on a circumvention inquiry concerning another product.
DATES: Applicable December 15, 2026.
"""

ITA_INIT = """DEPARTMENT OF COMMERCE
International Trade Administration
Initiation of Antidumping and Countervailing Duty Administrative Reviews
AGENCY: Enforcement and Compliance, International Trade Administration, Commerce.
SUMMARY: The Department of Commerce has received requests to conduct administrative reviews.
DATES: Applicable December 15, 2026.
"""

ITC_SUNSET = """INTERNATIONAL TRADE COMMISSION
[Investigation Nos. 701–TA–563 and 731–TA–1329 (Review)]
Forged Steel Fittings From India and Korea; Institution of Five-Year Reviews
AGENCY: United States International Trade Commission.
SUMMARY: The Commission hereby gives notice that it has instituted reviews.
DATES: Effective December 1, 2026.
"""

BIS_232 = """DEPARTMENT OF COMMERCE
Bureau of Industry and Security
Section 232 National Security Investigation of Imports of Batteries and their Derivatives
AGENCY: Bureau of Industry and Security, Commerce.
SUMMARY: The Secretary of Commerce initiated an investigation.
"""


def test_ita_final_results_from_header_only():
    f = parse_notice_text(ITA_FINAL)
    assert (f.proceeding, f.phase) == ("admin_review", "final")      # "preliminary" in SUMMARY is ignored
    assert f.case_numbers == ["A-201-830"]                            # en dashes normalised
    assert f.countries == ["MX"] and "steel" in f.products
    assert f.effective_on == "2026-12-15"
    assert f.stage_detail == "admin_review:final"


def test_ita_initiation_and_itc_sunset():
    assert parse_notice_text(ITA_INIT).stage_detail == "admin_review:initiation"
    itc = parse_notice_text(ITC_SUNSET)
    assert itc.stage_detail == "sunset:initiation"
    assert itc.case_numbers == ["701-TA-563", "731-TA-1329"]
    assert itc.countries == ["IN", "KR"]
    assert itc.effective_on == "2026-12-01"


def test_section_232_has_no_false_phase():
    f = parse_notice_text(BIS_232)
    assert f.proceeding == "section_232" and f.phase is None and f.case_numbers == []


def test_parse_effective_variants():
    assert parse_effective("DATES: Effective on January 5, 2027.") == "2027-01-05"
    assert parse_effective("DATES: Applicable: March 31, 2027") == "2027-03-31"
    assert parse_effective("DATES: Comments due by May 1, 2027") is None
    assert parse_effective("DATES: Applicable February 30, 2027.") is None


def make_pdf(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    y = 50
    for line in text.splitlines():
        page.insert_text((40, y), line.replace("–", "-"), fontsize=8)  # base-14 font has no en dash glyph
        y += 11
    return doc.tobytes()


def test_pdf_roundtrip():
    f = parse_notice_text(pdf_to_text(make_pdf(ITA_FINAL)))
    assert f.stage_detail == "admin_review:final" and f.case_numbers == ["A-201-830"]


# --- process_document / run with fake HTTP ---------------------------------------------------

def fake_get(routes: dict):
    def get(url: str) -> bytes:
        for prefix, val in routes.items():
            if url.startswith(prefix):
                if isinstance(val, Exception):
                    raise val
                return val
        raise main_fr.NotFound(url)
    return get


def test_pdf_read_for_new_pi_document():
    get = fake_get({"https://public-inspection.federalregister.gov/2026-25274.pdf": make_pdf(ITA_FINAL)})
    u = main_fr.process_document({"document_number": "2026-25274", "status": "pi_regular"}, get, "2026-12-14")
    assert u["stage_detail"] == "admin_review:final" and u["case_numbers"] == ["A-201-830"]
    assert u["pdf_checked_at"] and "status" not in u and "pdf_error" not in u


def test_missing_document_published_uses_fr_api_and_fallback_pdf():
    fr = {"publication_date": "2026-12-15", "html_url": "https://www.federalregister.gov/d/2026-25398",
          "title": "Forged Steel Fittings From India and Korea; Institution of Five-Year Reviews",
          "pdf_url": "https://www.govinfo.gov/x/2026-25398.pdf"}
    get = fake_get({"https://www.federalregister.gov/api/v1/documents/2026-25398.json": json.dumps(fr).encode(),
                    "https://www.govinfo.gov/x/2026-25398.pdf": make_pdf(ITC_SUNSET)})
    doc = {"document_number": "2026-25398", "status": "missing_check", "scheduled_pub_date": "2026-12-15"}
    u = main_fr.process_document(doc, get, "2026-12-15")
    assert u["status"] == "published" and u["published_at"] == "2026-12-15"
    assert u["stage_detail"] == "sunset:initiation"           # PI PDF gone (404) -> published PDF used
    assert u["resolve_checked_at"]


def test_missing_document_withdrawn_after_grace():
    doc = {"document_number": "2026-99999", "status": "missing_check", "scheduled_pub_date": "2026-12-15",
           "pdf_checked_at": "2026-12-14T04:00:00Z"}
    u = main_fr.process_document(doc, fake_get({}), "2026-12-19")
    assert u["status"] == "withdrawn"
    u2 = main_fr.process_document(doc, fake_get({}), "2026-12-17")
    assert "status" not in u2                                 # still inside the 3-day grace period


def test_transient_error_leaves_pdf_unchecked():
    get = fake_get({"https://public-inspection.federalregister.gov/": RuntimeError("timeout")})
    u = main_fr.process_document({"document_number": "2026-25275", "status": "pi_regular"}, get, "2026-12-14")
    assert "pdf_checked_at" not in u and u["pdf_error"].startswith("RuntimeError")


def test_run_posts_updates_and_run_record():
    work = {"results": [{"document_number": "2026-25274", "status": "pi_regular"}]}
    posted = []
    summary = main_fr.run(
        "https://api.test", "tok", pause=0,
        api_get=lambda path: json.dumps(work).encode(),
        get=fake_get({"https://public-inspection.federalregister.gov/2026-25274.pdf": make_pdf(ITA_FINAL)}),
        post=lambda path, body: posted.append((path, body)) or b"{}",
    )
    assert summary == {"work": 1, "updated": 1, "errors": 0}
    path, body = posted[0]
    assert path == "/api/collector/fr-update"
    assert body["updates"][0]["stage_detail"] == "admin_review:final"
    assert body["runs"][0]["source_id"] == "US-FR-DOCS" and body["runs"][0]["error_type"] is None


def test_run_with_no_work_still_reports_health():
    posted = []
    main_fr.run("https://api.test", "tok", pause=0, api_get=lambda p: b'{"results": []}',
                get=fake_get({}), post=lambda p, b: posted.append(b) or b"{}")
    assert posted and posted[0]["updates"] == [] and posted[0]["runs"][0]["read_count"] == 0


# --- parser v2: fixes found on the first live PDFs (2026-12-14) ------------------------------

LTFV_SPLIT = """DEPARTMENT OF COMMERCE
International Trade Administration
[A–570–999]
Certain Widgets From the People's Republic of China: Initiation of Less-Than-Fair-
Value Investigation
AGENCY: Enforcement and Compliance, International Trade Administration, Commerce.
SUMMARY: ...
DATES: Applicable December 8, 2026.
"""

ITC_SCHEDULING = """INTERNATIONAL TRADE COMMISSION
[Investigation Nos. 701–TA–999 and 731–TA–9998–9999 (Second Review)]
Certain Fittings From India and Korea; Scheduling of Full Five-Year Reviews
AGENCY: United States International Trade Commission.
ACTION: Notice. The reviews concern the countervailing duty order and antidumping duty orders.
SUMMARY: ...
"""

PI_PLACEHOLDER = """DEPARTMENT OF COMMERCE
International Trade Administration
[A–201–999]
Certain Pipe From Mexico: Final Results of Antidumping Duty Administrative Review
AGENCY: Enforcement and Compliance, International Trade Administration, Commerce.
SUMMARY: ...
DATES: Applicable [INSERT DATE OF PUBLICATION IN THE FEDERAL REGISTER].
"""


def test_line_break_hyphen_rejoined():
    f = parse_notice_text(LTFV_SPLIT)
    assert f.stage_detail == "investigation:initiation" and f.effective_on == "2026-12-08"


def test_itc_scheduling_beats_order_mention():
    f = parse_notice_text(ITC_SCHEDULING)
    assert f.stage_detail == "sunset:scheduling"
    assert f.case_numbers == ["701-TA-999", "731-TA-9998-9999"]


def test_pi_placeholder_date():
    assert parse_notice_text(PI_PLACEHOLDER).effective_on == "on_publication"


def test_reparse_when_parser_version_is_newer():
    get = fake_get({"https://public-inspection.federalregister.gov/2026-25277.pdf": make_pdf(LTFV_SPLIT)})
    old = {"document_number": "2026-25277", "status": "pi_regular", "pdf_checked_at": "2026-12-14T04:00:00Z",
           "pdf_parser_version": 1}
    u = main_fr.process_document(old, get, "2026-12-14")
    assert u["pdf_parsed"] is True and u["pdf_parser_version"] == main_fr.parser_version_now() >= 2
    assert u["stage_detail"] == "investigation:initiation"
    current = dict(old, pdf_parser_version=main_fr.parser_version_now())
    assert "stage_detail" not in main_fr.process_document(current, get, "2026-12-14")


def test_publication_fills_placeholder_date():
    fr = {"publication_date": "2026-12-15", "html_url": "https://www.federalregister.gov/d/2026-25373", "title": "x"}
    get = fake_get({"https://www.federalregister.gov/api/v1/documents/2026-25373.json": json.dumps(fr).encode()})
    doc = {"document_number": "2026-25373", "status": "missing_check", "scheduled_pub_date": "2026-12-15",
           "effective_on": "on_publication", "pdf_checked_at": "x", "pdf_parser_version": main_fr.parser_version_now()}
    u = main_fr.process_document(doc, get, "2026-12-15")
    assert u["status"] == "published" and u["effective_on"] == "2026-12-15"


# --- parser v3: USITC determinations (first live check of 2026-25398) -------------------------
# Header lines as printed on the public-inspection PDF of FR Doc. 2026-25398 (U.S. government work).

ITC_DETERMINATION_25398 = """This document is scheduled to be published in the
Federal Register on 2026-12-14 and available online at
https://www.federalregister.gov/d/2026-25398, and on https://govinfo.gov
7020-02
INTERNATIONAL TRADE COMMISSION
[Investigation Nos. 701-TA-631 and 731-TA-1463-1464 (Review)]
Forged Steel Fittings from India and South Korea; Determinations
On the basis of the record developed in the subject five-year reviews, the United
States International Trade Commission ("Commission") determines ... that revocation of the
countervailing duty order ... would be likely to lead to continuation or recurrence of material injury.
BACKGROUND
The Commission instituted these reviews on November 3, 2025 ... Notice of the scheduling of the
Commission's reviews and of a public hearing ...
"""


def test_itc_sunset_determination_live_25398():
    f = parse_notice_text(ITC_DETERMINATION_25398)
    assert f.stage_detail == "sunset:determination"      # not "order" (v1) nor "scheduling" (v2)
    assert f.case_numbers == ["701-TA-631", "731-TA-1463-1464"]
    assert f.countries == ["IN", "KR"]


def test_itc_investigation_final_and_preliminary_brackets():
    fin = parse_notice_text("INTERNATIONAL TRADE COMMISSION\n[Investigation Nos. 701-TA-700 and 731-TA-1600 (Final)]\n"
                            "Certain Widgets from Vietnam; Determinations\nOn the basis of the record ...")
    assert fin.stage_detail == "investigation:final"
    pre = parse_notice_text("INTERNATIONAL TRADE COMMISSION\n[Investigation Nos. 701-TA-701 and 731-TA-1601 (Preliminary)]\n"
                            "Certain Gadgets from China; Determinations\nOn the basis of the record ...")
    assert pre.stage_detail == "investigation:preliminary"


def test_amended_final_and_order_proceeding():
    f = parse_notice_text("DEPARTMENT OF COMMERCE\n[A-201-856]\nCertain Oil Country Tubular Goods From Mexico: "
                          "Amended Final Results of Antidumping Duty Administrative Review\nAGENCY: ...")
    assert f.stage_detail == "admin_review:amended_final"
    o = parse_notice_text("DEPARTMENT OF COMMERCE\n[C-570-224]\nTruck Bed Covers From the People's Republic of China: "
                          "Countervailing Duty Order\nAGENCY: ...")
    assert o.stage_detail == "investigation:order"
