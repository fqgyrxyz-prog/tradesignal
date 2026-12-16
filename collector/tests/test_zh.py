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


def test_fr_title_rule():
    assert zh.fr_title_rule("Certain Oil Country Tubular Goods From Mexico") == "来自墨西哥的石油专用管材（OCTG）"
    assert zh.fr_title_rule("Forged Steel Fittings From India and the Republic of Korea") == "来自印度、韩国的锻钢制管件"
    assert zh.fr_title_rule("Unknown Widgets From Mexico") is None
    assert zh.fr_title_rule("Forged Steel Fittings From Atlantis") is None


def test_protect_restore_roundtrip():
    src, m = zh.protect("Commerce amends the final results of the administrative review of the antidumping duty order "
                        "on certain oil country tubular goods (OCTG) from Mexico to correct ministerial errors.")
    assert "OCTG" not in src and src.count("XQZ") == len(m)
    fake_mt = src.replace("XQZA", "XQZ A")              # models sometimes insert a space
    out = zh.restore(fake_mt, m)
    assert "石油专用管材（OCTG）" in out and "行政复审" in out and "XQZ" not in out
    assert out.count("石油专用管材") == 1
    assert zh.restore(src.replace("XQZB", ""), m) is None   # dropped placeholder -> rejected


def test_fr_with_mt_mocked(monkeypatch):
    from tradesignal import translate
    monkeypatch.setattr(translate, "available", lambda: True)
    monkeypatch.setattr(translate, "translate", lambda t, **k: "【译】" + t)   # identity-like fake model
    u = zh.for_fr({"document_number": "2026-25373", "subject": "Certain Oil Country Tubular Goods From Mexico",
                   "abstract_en": "The period of review is November 1, 2023, through October 31, 2024."})
    assert u["title_zh"] == "来自墨西哥的石油专用管材（OCTG）"
    assert u["zh_method"] == "rule" and u["zh_version"] == zh.ZH_VERSION


def test_fr_abstract_templates():
    a = ("The U.S. Department of Commerce (Commerce) preliminarily determines that countervailable subsidies were provided to "
         "producers and exporters of certain hot-rolled steel flat products from the Republic of Korea during the period of review "
         "(POR), January 1, 2024, through December 31, 2024. In addition, Commerce is partially rescinding this review with respect "
         "to 13 companies. Interested parties are invited to comment on these preliminary results.")
    assert zh.fr_abstract_rule(a, "来自韩国的热轧扁平钢材") == (
        "美国商务部初步认定，来自韩国的热轧扁平钢材的生产商和出口商获得了可抵消补贴，复审期为2024年1月1日至2024年12月31日。"
        "商务部同时部分撤销对 13 家公司的复审。欢迎利害关系方就上述结果提交评论。")
    assert zh.fr_abstract_rule("Something the patterns do not know.", "X") is None


def test_fr_title_partial_keeps_english_product(monkeypatch):
    from tradesignal import translate
    monkeypatch.setattr(translate, "available", lambda: True)
    monkeypatch.setattr(translate, "translate", lambda t, **k: "塑料球阀")
    assert zh.fr_title_partial("Certain Plastic Ball Valves From Mexico") == "来自墨西哥的塑料球阀（Plastic Ball Valves）"
    assert zh.fr_title_rule("Forged Steel Fittings from India and South Korea") == "来自印度、韩国的锻钢制管件"


def test_segment_retry_and_failure_log(monkeypatch):
    from tradesignal import translate
    monkeypatch.setattr(translate, "available", lambda: True)
    # fake model: fails on the whole title, succeeds on each part
    monkeypatch.setattr(translate, "translate", lambda t, **k: None if ":" in t else "【译】" + t)
    assert zh._mt("Status Call: Next Steps Planned") == "【译】Status Call：【译】Next Steps Planned"
    zh.FAILURES.clear()
    monkeypatch.setattr(translate, "translate", lambda t, **k: None)
    assert zh._mt("Guidance: X", "item-1") is None
    assert zh.FAILURES[0]["ref"] == "item-1" and "empty" in zh.FAILURES[0]["reason"]


def test_all_glossary_text_skips_model(monkeypatch):
    from tradesignal import translate
    monkeypatch.setattr(translate, "available", lambda: True)
    monkeypatch.setattr(translate, "translate", lambda t, **k: "garbage")
    assert zh._mt("Softwood Lumber Assessment Rate") == "软木木材评估费率"


def test_codes_protected():
    src, m = zh.protect("Mail Processing (INT-057) and Test (CBP-290)")
    assert "INT-057" in m.values() and "CBP-290" in m.values() and "057" not in src


def test_csms_rules():
    assert zh.maintenance_title("ACE Production out of cycle Invasive Maintenance on Wednesday, December 09, 2026, "
                                "from 3:00 a.m. to 5:00 a.m. ET") == \
        "ACE 生产环境非例行停机维护：2026年12月9日（星期三） 上午3:00 至 上午5:00（美国东部时间）"
    assert zh.csms_title_rule("Quota Bulletin 27-216 2027 Chocolate") == "配额公告 27-216：2027 年度 巧克力（Chocolate）"
    assert zh.quota_abstract("Quota Bulletin 27-501 2027 Animal Feed has been published on our webpage at the following link.") \
        .startswith("CBP 已在其网站发布配额公告 27-501：2027 年度 动物饲料（Animal Feed）")
    assert zh.csms_title_rule("Harmonized System Update (HSU) 2629") == "协调制度更新（HSU）2629"


def test_bulletin_titles(monkeypatch):
    from tradesignal import translate
    monkeypatch.setattr(translate, "available", lambda: False)
    assert zh.bulletin_heading_zh("PROPOSED REVOCATION OF ONE RULING LETTER AND PROPOSED REVOCATION OF TREATMENT RELATING TO "
                                  "THE TARIFF CLASSIFICATION OF CERTAIN LED LAMPS") == \
        "拟撤销一份裁定函及拟撤销相关待遇（Certain LED Lamps的税则归类）"
    assert zh.bulletin_heading_zh("PROPOSED MODIFICATION OF ONE RULING LETTER, PROPOSED REVOCATION OF ONE RULING LETTER, AND "
                                  "PROPOSED REVOCATION OF TREATMENT RELATING TO THE COUNTRY OF ORIGIN OF STEEL WHEELS") == \
        "拟修改一份裁定函、拟撤销一份裁定函及拟撤销相关待遇（钢制车轮的原产国认定）"
    assert zh.bulletin_heading_zh('GRANT OF "LEVER-RULE" PROTECTION') is None
    u = zh.for_item({"item_id": "i", "doc_kind": "customs_bulletin", "title": "Customs Bulletin and Decisions Vol. 60, No. 49 (2026-12-09)"})
    assert u["title_zh"] == "海关公报 第 60 卷第 49 期（2026年12月9日）" and u["zh_method"] == "rule"
    u = zh.for_item({"item_id": "j", "doc_kind": "customs_bulletin",
                     "title": "CB 60-49: Modification of Two Ruling Letters and Revocation of Treatment Relating to the Tariff Classification of Hardwood Plywood"})
    assert u["title_zh"] == "海关公报 60-49：修改两份裁定函及撤销相关待遇（硬木胶合板的税则归类）" and u["zh_method"] == "rule"
    assert zh.for_item({"item_id": "k", "doc_kind": "customs_bulletin", "title": 'CB 60-49: Grant of "Lever-Rule" Protection'})["zh_method"] == "editor"


def test_news_titles(monkeypatch):
    from tradesignal import translate
    monkeypatch.setattr(translate, "available", lambda: False)
    zh_row = {"item_id": "n1", "doc_kind": "news", "title": "美国对越南钢材加征关税", "extra": '{"language": "Chinese"}'}
    assert zh.for_item(zh_row)["title_zh"] == "美国对越南钢材加征关税"
    vi_row = {"item_id": "n2", "doc_kind": "news", "title": "Mỹ áp thuế", "extra": '{"language": "Vietnamese"}'}
    assert zh.for_item(vi_row)["zh_method"] == "editor" and zh.for_item(vi_row)["title_zh"] is None
    en_row = {"item_id": "n3", "doc_kind": "news", "title": "US raises tariffs", "extra": '{"language": "English"}'}
    assert zh.for_item(en_row)["zh_method"] == "editor"      # no machine translation for headlines


def test_itc_titles():
    assert zh.itc_title_zh("USITC 701-TA-808 and 731-TA-1809 (Preliminary): Amine Compounds from China") == \
        "USITC 新立案 701-TA-808、731-TA-1809（初步调查阶段）：来自中国的 Amine Compounds"
    assert zh.itc_title_zh("USITC 731-TA-1900 (Preliminary): Hardwood Plywood from Vietnam") == \
        "USITC 新立案 731-TA-1900（初步调查阶段）：来自越南的硬木胶合板"
    assert zh.itc_title_zh("USITC 337-TA-1520: Certain Vehicle Space Guards") == \
        "USITC 新立案 337-TA-1520：Certain Vehicle Space Guards"


def test_court_confidential_marker():
    assert zh.court_title_zh("CIT Slip Op. 26-148: Coal. for Fair Trade in Ceramic Tile v. United States (confidential; public version pending)") == \
        "国际贸易法院判决 Slip Op. 26-148：Coal. for Fair Trade in Ceramic Tile 诉 美国（判决书暂为保密版本，公开版本待发布）"


def test_bulletin_never_machine_translated():
    r = zh.for_item({"item_id": "b1", "doc_kind": "customs_bulletin", "title": "CB 60-35: Accreditation of Widget Labs, Inc. (Reserve, LA), as a Commercial Laboratory", "summary": None})
    assert r["zh_method"] in ("rule", "editor") and "保留地" not in (r["title_zh"] or "")
