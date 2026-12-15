"""Template summaries in Chinese, English and Vietnamese.

Built only from facts already extracted from the source (agency, case number, proceeding, phase,
dates, court data). Nothing is translated or paraphrased, so case numbers, dates and legal terms
cannot drift. Product names stay in the source's English. Full-sentence AI summaries are a later,
separate layer (annotations table) and never overwrite these.
"""
from __future__ import annotations

from .rules import load_rules

LANGS = ("zh", "en", "vi")

STAGE = {
    "adcvd": ("双反程序", "AD/CVD proceeding", "Thủ tục CBPG/CTC"),
    "investigation": ("原审调查", "investigation", "điều tra"),
    "admin_review": ("行政复审", "administrative review", "rà soát hành chính"),
    "sunset": ("日落复审", "sunset review", "rà soát cuối kỳ"),
    "circumvention": ("反规避调查", "circumvention inquiry", "điều tra chống lẩn tránh"),
    "scope": ("范围程序", "scope proceeding", "xác định phạm vi"),
    "changed_circumstances": ("情势变更复审", "changed circumstances review", "rà soát thay đổi hoàn cảnh"),
    "new_shipper": ("新出口商复审", "new shipper review", "rà soát nhà xuất khẩu mới"),
    "section_232": ("232 条款", "Section 232", "Mục 232"),
    "section_301": ("301 条款", "Section 301", "Mục 301"),
    "section_201": ("201 保障措施", "Section 201 safeguard", "tự vệ Mục 201"),
    "section_337": ("337 调查", "Section 337 investigation", "điều tra Mục 337"),
    "opportunity": ("复审申请机会", "opportunity to request review", "cơ hội yêu cầu rà soát"),
    "initiation": ("立案", "initiation", "khởi xướng"),
    "scheduling": ("排期", "scheduling", "lên lịch"),
    "preliminary": ("初裁/初步结果", "preliminary", "sơ bộ"),
    "amended_preliminary": ("修正初裁", "amended preliminary", "sơ bộ sửa đổi"),
    "amended_final": ("修正终裁", "amended final", "cuối cùng sửa đổi"),
    "final": ("终裁/最终结果", "final", "cuối cùng"),
    "rescission": ("撤销复审", "rescission", "hủy bỏ"),
    "revocation": ("撤销征税令", "revocation", "thu hồi lệnh"),
    "correction": ("更正", "correction", "đính chính"),
    "continuation": ("继续征税", "continuation", "tiếp tục áp thuế"),
    "determination": ("裁定", "determination", "quyết định"),
    "order": ("征税令", "order", "lệnh áp thuế"),
}

JURISDICTION = {  # 28 U.S.C. § 1581 subsections most often seen in CIT slip opinions
    "1581(a)": ("海关异议被驳回的诉讼（如归类、估价、原产地）", "denied customs protests (e.g. classification, valuation, origin)",
                "khiếu nại hải quan bị bác (ví dụ phân loại, trị giá, xuất xứ)"),
    "1581(c)": ("对双反行政决定的司法审查", "review of AD/CVD determinations", "xem xét quyết định CBPG/CTC"),
    "1581(h)": ("进口前裁定的司法审查", "review of pre-importation rulings", "xem xét quyết định trước nhập khẩu"),
    "1581(i)": ("剩余管辖（如关税措施、禁运）", "residual jurisdiction (e.g. tariff actions, embargoes)",
                "thẩm quyền còn lại (ví dụ biện pháp thuế quan)"),
}

SOURCE_KIND = {
    "fr_pi": ("FR 预公开文件", "Federal Register public-inspection document", "Văn bản công bố trước của Công báo Liên bang"),
    "csms": ("CBP 执行通知（CSMS）", "CBP CSMS message", "Thông báo CSMS của CBP"),
    "court_opinion": ("美国国际贸易法院判决", "U.S. Court of International Trade opinion", "Phán quyết của Tòa Thương mại Quốc tế Hoa Kỳ"),
    "customs_ruling": ("CBP 海关裁定", "CBP customs ruling", "Quyết định hải quan của CBP"),
    "itc_case": ("USITC 新立案（联邦公报公告）", "New USITC case (Federal Register notice)",
                 "Vụ việc mới của USITC (thông báo trên Công báo Liên bang)"),
    "wh_action": ("白宫发布", "White House release", "Thông cáo của Nhà Trắng"),
    "ustr_press": ("USTR 新闻稿", "USTR press release", "Thông cáo báo chí của USTR"),
    "news": ("媒体报道（经 GDELT 全球新闻库发现）", "Media report (found via the GDELT global news index)",
             "Bài báo (phát hiện qua cơ sở dữ liệu tin tức GDELT)"),
    "customs_bulletin": ("CBP 海关公报（Customs Bulletin and Decisions）", "CBP Customs Bulletin and Decisions",
                         "Công báo Hải quan CBP (Customs Bulletin and Decisions)"),
}

_SEP = {"zh": "；", "en": "; ", "vi": "; "}
_COLON = {"zh": "：", "en": ": ", "vi": ": "}
_LABEL = {
    "case": ("案号", "Case", "Số vụ việc"),
    "proc": ("程序", "Proceeding", "Thủ tục"),
    "country": ("涉及国家", "Countries", "Quốc gia"),
    "product": ("产品类别", "Product group", "Nhóm sản phẩm"),
    "effective": ("适用日期", "Applicable", "Ngày áp dụng"),
    "on_pub": ("刊登当日", "date of publication", "ngày đăng"),
    "published": ("正式刊登", "Published", "Đã đăng"),
    "date": ("日期", "Date", "Ngày"),
    "judge": ("法官", "Judge", "Thẩm phán"),
    "jurisdiction": ("管辖依据", "Jurisdiction", "Thẩm quyền"),
    "court_no": ("法院案号", "Court No.", "Số hồ sơ tòa"),
    "categories": ("裁定类别", "Categories", "Loại"),
    "tariffs": ("税号", "Tariff Nos.", "Mã số thuế"),
    "subject": ("标题", "Subject", "Tiêu đề"),
    "legal": ("涉及", "Concerns", "Liên quan"),
    "issue": ("期号", "Issue", "Số"),
    "outlet": ("媒体", "Outlet", "Cơ quan báo chí"),
    "inv_no": ("调查编号", "Investigation No.", "Số vụ điều tra"),
    "phase": ("阶段", "Phase", "Giai đoạn"),
    "instituted": ("立案日期", "Instituted", "Ngày khởi xướng"),
    "inv_kind": ("类别", "Type", "Loại"),
    "wh_type": ("文件类型", "Document type", "Loại văn bản"),
    "outlet_country": ("媒体所在国", "Outlet country", "Quốc gia"),
    "language": ("语言", "Language", "Ngôn ngữ"),
    "page": ("页码", "Page", "Trang"),
    "notices": ("通知数", "Notices", "Số thông báo"),
    "slip_ops": ("转载判决", "Court decisions reprinted", "Phán quyết đăng lại"),
}


def _i(lang: str) -> int:
    return LANGS.index(lang)


def _lab(key: str, lang: str) -> str:
    return _LABEL[key][_i(lang)]


def stage_text(stage: str | None, lang: str) -> str:
    if not stage:
        return ""
    return " · ".join(STAGE[k][_i(lang)] if k in STAGE else k for k in stage.split(":") if k)


def country_names(codes: list[str] | None, lang: str) -> str:
    table = load_rules().countries
    out = []
    for c in codes or []:
        names = table.get(c, {}).get(lang) or table.get(c, {}).get("en") or [c]
        out.append(names[0])
    return ("、" if lang == "zh" else ", ").join(out)


def product_names(keys: list[str] | None, lang: str) -> str:
    table = load_rules().products
    out = []
    for k in keys or []:
        names = table.get(k, {}).get(lang) or table.get(k, {}).get("en") or [k]
        out.append(names[0])
    return ("、" if lang == "zh" else ", ").join(out)


def agency_name(name: str, lang: str) -> str:
    return (load_rules().raw.get("agency_names", {}).get(name) or {}).get(lang, name)


def _join(parts: list[str], lang: str) -> str:
    return _SEP[lang].join(p for p in parts if p)


def _kv(key: str, value: str, lang: str) -> str:
    return f"{_lab(key, lang)}{_COLON[lang]}{value}" if value else ""


def fr_summary(doc: dict) -> dict:
    """doc: agencies(list), subject, stage_detail|stage, case_numbers, countries, products, effective_on, published_at."""
    out = {}
    for lang in LANGS:
        agencies = "、".join(agency_name(a, lang) for a in doc.get("agencies") or []) if lang == "zh" else \
            ", ".join(agency_name(a, lang) for a in doc.get("agencies") or [])
        eff = doc.get("effective_on") or ""
        if eff == "on_publication":
            eff = _lab("on_pub", lang)
        head = f"{SOURCE_KIND['fr_pi'][_i(lang)]}（{agencies}）" if lang == "zh" else \
            f"{SOURCE_KIND['fr_pi'][_i(lang)]} ({agencies})"
        out[f"summary_{lang}"] = _join([
            head + (_COLON[lang] + doc["subject"] if doc.get("subject") else ""),
            _kv("proc", stage_text(doc.get("stage_detail") or doc.get("stage"), lang), lang),
            _kv("case", ", ".join(doc.get("case_numbers") or []), lang),
            _kv("country", country_names(doc.get("countries"), lang), lang),
            _kv("product", product_names(doc.get("products"), lang), lang),
            _kv("effective", eff, lang),
            _kv("published", doc.get("published_at") or "", lang),
        ], lang)
    return out


def csms_summary(number: str, date: str, title: str, legal: list[str]) -> dict:
    out = {}
    for lang in LANGS:
        out[f"summary_{lang}"] = _join([
            f"{SOURCE_KIND['csms'][_i(lang)]} #{number}",
            _kv("date", date, lang),
            _kv("legal", ", ".join(legal), lang),
            _kv("subject", title, lang),
        ], lang)
    return out


def court_summary(number: str, date: str, caption: str, judge: str, jurisdiction: str, court_no: str) -> dict:
    out = {}
    for lang in LANGS:
        jur = jurisdiction
        if jurisdiction in JURISDICTION:
            jur = f"28 U.S.C. §{jurisdiction}（{JURISDICTION[jurisdiction][0]}）" if lang == "zh" else \
                f"28 U.S.C. §{jurisdiction} ({JURISDICTION[jurisdiction][_i(lang)]})"
        out[f"summary_{lang}"] = _join([
            f"{SOURCE_KIND['court_opinion'][_i(lang)]} Slip Op. {number}" + (_COLON[lang] + caption if caption else ""),
            _kv("date", date, lang), _kv("judge", judge, lang), _kv("jurisdiction", jur, lang),
            _kv("court_no", court_no, lang),
        ], lang)
    return out


def ruling_summary(number: str, date: str, subject: str, categories: list[str], tariffs: list[str],
                   countries: list[str] | None = None) -> dict:
    out = {}
    for lang in LANGS:
        out[f"summary_{lang}"] = _join([
            f"{SOURCE_KIND['customs_ruling'][_i(lang)]} {number}" + (_COLON[lang] + subject if subject else ""),
            _kv("date", date, lang),
            _kv("categories", ", ".join(categories), lang),
            _kv("tariffs", ", ".join(tariffs[:6]), lang),
            _kv("country", country_names(countries, lang), lang),
        ], lang)
    return out


def bulletin_summary(vol, no, date: str, page=None, notices=None, slip_ops=None) -> dict:
    """Key facts for a Customs Bulletin issue (notices given) or one notice in it (page given)."""
    out = {}
    for lang in LANGS:
        issue = f"第 {vol} 卷第 {no} 期" if lang == "zh" else (f"Vol. {vol}, No. {no}" if lang == "en" else f"Tập {vol}, số {no}")
        out[f"summary_{lang}"] = _join([
            SOURCE_KIND["customs_bulletin"][_i(lang)],
            _kv("issue", issue, lang), _kv("date", date or "", lang),
            _kv("page", str(page) if page else "", lang),
            _kv("notices", str(notices) if notices is not None else "", lang),
            _kv("slip_ops", ", ".join(slip_ops or []), lang),
        ], lang)
    return out


_LANG_NAMES = {"English": ("英文", "English", "Tiếng Anh"), "Chinese": ("中文", "Chinese", "Tiếng Trung"),
               "Vietnamese": ("越南文", "Vietnamese", "Tiếng Việt"), "Spanish": ("西班牙文", "Spanish", "Tiếng Tây Ban Nha"),
               "Japanese": ("日文", "Japanese", "Tiếng Nhật"), "Korean": ("韩文", "Korean", "Tiếng Hàn")}


def news_summary(domain: str, country: str, language: str) -> dict:
    """Key facts for a third-party news item: only where it came from (no article text is stored)."""
    out = {}
    for lang in LANGS:
        i = _i(lang)
        lang_name = _LANG_NAMES.get(language, (language,) * 3)[i] if language else ""
        out[f"summary_{lang}"] = _join([SOURCE_KIND["news"][i], _kv("outlet", domain, lang),
                                        _kv("outlet_country", country, lang), _kv("language", lang_name, lang)], lang)
    return out


_ITC_KIND = {"adcvd": ("反倾销／反补贴（701/731）", "AD/CVD (701/731)", "Chống bán phá giá / trợ cấp (701/731)"),
             "section_337": ("337 调查（知识产权）", "Section 337 (IP)", "Điều tra 337 (sở hữu trí tuệ)"),
             "safeguard": ("保障措施（201）", "Safeguard (201)", "Tự vệ (201)"),
             "sunset": ("日落复审（五年复审）", "Five-year (sunset) review", "Rà soát cuối kỳ (5 năm)"),
             "factfinding": ("事实调查（332）", "Factfinding (332)", "Điều tra thực tế (332)"),
             "other": ("其他", "Other", "Khác")}


def itc_summary(number: str, phase: str, instituted: str, kind: str) -> dict:
    out = {}
    for lang in LANGS:
        i = _i(lang)
        out[f"summary_{lang}"] = _join([SOURCE_KIND["itc_case"][i], _kv("inv_no", number, lang), _kv("phase", phase or "", lang),
                                        _kv("instituted", instituted or "", lang), _kv("inv_kind", _ITC_KIND[kind][i], lang)], lang)
    return out


_WH_TYPE = {"Executive Orders": ("行政命令", "Executive order", "Sắc lệnh hành pháp"),
            "Proclamations": ("总统公告", "Proclamation", "Tuyên bố của Tổng thống"),
            "Presidential Memoranda": ("总统备忘录", "Presidential memorandum", "Bị vong lục của Tổng thống"),
            "Nominations & Withdrawals": ("提名与撤回", "Nominations & withdrawals", "Đề cử và rút đề cử"),
            "Fact Sheets": ("情况说明（Fact Sheet）", "Fact sheet", "Tài liệu tóm tắt (Fact Sheet)")}


def wh_type_label(category: str, lang: str) -> str:
    return _WH_TYPE.get(category, (category,) * 3)[_i(lang)] if category else ""


def wh_summary(category: str, date: str) -> dict:
    out = {}
    for lang in LANGS:
        out[f"summary_{lang}"] = _join([SOURCE_KIND["wh_action"][_i(lang)], _kv("wh_type", wh_type_label(category, lang), lang),
                                        _kv("date", date or "", lang)], lang)
    return out


def ustr_summary(date: str) -> dict:
    out = {}
    for lang in LANGS:
        out[f"summary_{lang}"] = _join([SOURCE_KIND["ustr_press"][_i(lang)], _kv("date", date or "", lang)], lang)
    return out
