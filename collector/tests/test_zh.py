from tradesignal import translate, zh
from tradesignal.fr_pdf import extract_abstract


def test_court_title_rule():
    t = zh.court_title_zh("CIT Slip Op. 26-141: Acme Furniture Co. v. United States")
    assert t == "国际贸易法院判决 Slip Op. 26-141：Acme Furniture Co. 诉 美国"
    assert zh.court_title_zh("CIT Slip Op. 26-3: United States Steel Corp. v. United States").endswith(
        "United States Steel Corp. 诉 美国")
    assert zh.court_title_zh("something else") is None


def test_court_item_needs_no_mt():
    u = zh.for_item({"item_id": "x", "doc_kind": "court_opinion", "title": "CIT Slip Op. 26-1: A v. United States"})
    assert u["zh_method"] == "rule" and u["title_zh"].startswith("国际贸易法院判决")


def test_numbers_kept():
    assert translate.numbers_kept("Case A-552-801, rate 12.5%", "案件 A-552-801，税率 12.5%")
    assert not translate.numbers_kept("Case A-552-801", "案件 A-552-810")
    assert translate.numbers_kept("1,234 entries", "1234 个条目")


def test_soften_caps():
    assert zh._soften_caps("UPDATED GUIDANCE: IEEPA Section 232") == "Updated Guidance: IEEPA Section 232"


def test_csms_abstract_source_drops_wrapper_and_title():
    body = ("CSMS # 67123456 - GUIDANCE: New duties. You are subscribed to updates from CBP. "
            "GUIDANCE: New duties This message provides guidance on the new Section 232 duties effective December 15, 2026. "
            "Importers should use HTS 9903.81.90 for covered entries.")
    src = zh.csms_abstract_source(body, "CSMS #67123456 - GUIDANCE: New duties")
    assert "subscribed" not in src and src.startswith("This message provides guidance")
    assert "9903.81.90" in src


def test_extract_abstract():
    text = ("DEPARTMENT OF COMMERCE\nAGENCY: Enforcement and Compliance\nSUMMARY: The U.S. Department of Com-\n"
            "merce determines that revocation of the order would be likely to lead to continuation of dumping.\n"
            "DATES: Applicable December 15, 2026.\n")
    a = extract_abstract(text)
    assert a.startswith("The U.S. Department of Commerce determines") and a.endswith("dumping.")
    assert extract_abstract("BACKGROUND: no summary here") is None


def test_mt_unavailable_keeps_english(monkeypatch):
    monkeypatch.setattr(translate, "available", lambda: False)
    assert zh.for_item({"item_id": "y", "doc_kind": "csms", "title": "CSMS #1 - X", "summary": ""}) is None
    assert zh.for_fr({"document_number": "2026-1", "subject": "X"}) is None
