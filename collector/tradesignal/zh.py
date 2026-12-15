"""Chinese title and short Chinese abstract for each record shown on the site.

Order of preference, most reliable first:
  1. 'rule'  - built from parsed facts and fixed wording (court captions, CSMS numbers);
  2. 'mt:*'  - local machine translation (translate.py), only if every number survived;
  3. nothing - the site keeps the English original and says so.
The English original is never overwritten; the page always links to it.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from . import translate

ZH_VERSION = 8          # 2: glossary; 3: segment retry; 4: CSMS terms + codes; 5: numeric placeholders, CSMS title rules; 6: dates/times by rule; 7: quota/maintenance rules; 8: FR abstract templates (Customs Bulletin rules added without a bump: its records are new)

FAILURES: list[dict] = []   # why texts were kept in English during this run (printed in the run log)

_GLOSSARY = Path(__file__).resolve().parents[2] / "config" / "glossary_zh.json"
_PH = [f"XQZ{chr(65 + i)}" for i in range(26)]          # placeholders the MT model copies through unchanged
_PH_NUM = [str(n) for n in range(46901, 46927)]          # second style: MT models copy numbers very reliably
_CODE = re.compile(r"\b(?:[A-Z]{2,}[\- ]?\d+[A-Z\d\-]*|\d+[A-Z]+\d*)\b")   # INT-057, CBP-290, VEH22, Form 7501 kept as-is


@lru_cache(maxsize=1)
def glossary() -> dict:
    g = json.loads(_GLOSSARY.read_text(encoding="utf-8"))
    return {k: v for k, v in g.items() if not k.startswith("_")}


@lru_cache(maxsize=1)
def _term_regex():
    g = glossary()
    table = {}
    for section in ("countries", "products", "terms"):
        for en, zh_ in g[section].items():
            table.setdefault(en.lower(), zh_)
    keys = sorted(table, key=len, reverse=True)
    rx = re.compile(r"(?<![A-Za-z])(" + "|".join(re.escape(k) for k in keys) + r")(?:s|es)?(?![A-Za-z])", re.I)   # plurals too
    return rx, table


_MONTHS = {m: i + 1 for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                              "september", "october", "november", "december"])}
_WEEKDAY = {"monday": "星期一", "tuesday": "星期二", "wednesday": "星期三", "thursday": "星期四", "friday": "星期五",
            "saturday": "星期六", "sunday": "星期日"}
_DATE = re.compile(r"(?i)\b(?:(monday|tuesday|wednesday|thursday|friday|saturday|sunday),?\s+)?"
                   r"(january|february|march|april|may|june|july|august|september|october|november|december)\s+(\d{1,2}),\s*(\d{4})")
_TIME = re.compile(r"(?i)\b(\d{1,2}):(\d{2})\s*([ap])\.?\s?m\.?(?:\s+(ET|EST|EDT)\b)?")


def _date_zh(m) -> str:
    wd = f"（{_WEEKDAY[m.group(1).lower()]}）" if m.group(1) else ""
    return f"{m.group(4)}年{_MONTHS[m.group(2).lower()]}月{int(m.group(3))}日{wd}"


def _time_zh(m) -> str:
    tz = "（美国东部时间）" if m.group(4) else ""
    return f"{'上午' if m.group(3).lower() == 'a' else '下午'}{int(m.group(1))}:{m.group(2)}{tz}"


def protect(text: str, style: str = "alpha") -> tuple[str, dict[str, str]]:
    """Replace glossary terms and codes by placeholders; returns (text, {placeholder: replacement})."""
    rx, table = _term_regex()
    pool = [p for p in (_PH_NUM if style == "num" else _PH) if p not in text]
    mapping: dict[str, str] = {}
    by_zh: dict[str, str] = {}

    def sub(m):
        zh_ = table[m.group(1).lower()]
        if zh_ in by_zh:
            return by_zh[zh_]
        if len(mapping) >= len(pool):
            return m.group(0)
        ph = pool[len(mapping)]
        mapping[ph], by_zh[zh_] = zh_, ph
        return ph
    # dates and times are rendered by rule (the model rewrites them and then fails the number check)
    for rxd, fn in ((_DATE, _date_zh), (_TIME, _time_zh)):
        def dsub(m, fn=fn):
            if len(mapping) >= len(pool):
                return m.group(0)
            ph = pool[len(mapping)]
            mapping[ph] = fn(m)
            return ph
        text = rxd.sub(dsub, text)
    text = re.sub(r"(\d)\s+ET\b", r"\1", text)
    out = rx.sub(sub, text)
    for code in dict.fromkeys(_CODE.findall(out)):       # codes go through untouched
        if code in mapping or code.startswith("XQZ") or len(mapping) >= len(pool):
            continue
        ph = pool[len(mapping)]
        mapping[ph] = code
        out = re.sub(r"(?<![A-Za-z0-9])" + re.escape(code) + r"(?![A-Za-z0-9])", ph, out)
    out = re.sub(r"(XQZ[A-Z]|469\d\d)\s*\(\1\)", r"\1", out)   # "oil country tubular goods (OCTG)" -> one term
    # "Department of Commerce (Commerce)", "(ITC)", "(the Board)": the alias after a fixed term adds nothing in Chinese
    out = re.sub(r"(XQZ[A-Z]|469\d\d)\s*\((?:the\s+)?[A-Za-z][\w.&-]*(?:\s+[A-Za-z][\w.&-]*){0,2}\)", r"\1", out)
    return out, mapping


def restore(text: str, mapping: dict[str, str]) -> str | None:
    """Put the terms back; None if the model dropped or mangled any placeholder."""
    for ph, zh_ in mapping.items():
        rx = re.compile(r"[\s,.，．]*".join(ph), re.I)
        if not rx.search(text):
            return None
        text = rx.sub(lambda _m: zh_, text)
    if re.search(r"XQZ", text, re.I):
        return None
    # no stray spaces between Chinese characters around restored terms
    return re.sub(r"(?<=[\u4e00-\u9fff）])\s+(?=[\u4e00-\u9fff（])", "", text)


def _split_countries(part: str) -> list[str] | None:
    names = [n.strip() for n in re.split(r",\s*(?:and\s+)?|\s+and\s+", part.strip().rstrip(".")) if n.strip()]
    countries = glossary()["countries"]
    low = {k.lower(): v for k, v in countries.items()}
    out = []
    for n in names:
        zh_ = low.get(n.lower())
        if not zh_:
            return None
        if zh_ not in out:
            out.append(zh_)
    return out or None


def split_subject(subject: str) -> tuple[str, list[str]] | None:
    """'Certain X From A and B' -> ('X', ['A_zh', 'B_zh']) when every country is known."""
    m = re.match(r"^\s*(?:Certain\s+)?(.+?)\s+[Ff]rom\s+(.+?)\s*$", subject or "")
    if not m:
        return None
    countries = _split_countries(m.group(2))
    return (m.group(1), countries) if countries else None


def fr_title_partial(subject: str) -> str | None:
    """Product not in the glossary: countries in Chinese, product machine-translated with the English kept
    beside it ('来自墨西哥的塑料球阀（Plastic Ball Valves）'), because product names define the legal scope."""
    parts = split_subject(subject)
    if not parts:
        return None
    product_en, countries = parts
    product_zh = _mt(product_en, "fr-product")
    head = "、".join(countries)
    return f"来自{head}的{product_zh}（{product_en}）" if product_zh else f"来自{head}的 {product_en}"


def fr_title_rule(subject: str) -> str | None:
    """'Certain Oil Country Tubular Goods From Mexico' -> '来自墨西哥的石油专用管材（OCTG）'.
    Only when both the product and every country are in the glossary; otherwise None (MT is tried)."""
    m = re.match(r"^\s*(?:Certain\s+)?(.+?)\s+[Ff]rom\s+(.+?)\s*$", subject or "")
    if not m:
        return None
    product = glossary()["products"].get(m.group(1).lower()) or \
        {k.lower(): v for k, v in glossary()["products"].items()}.get(m.group(1).lower())
    countries = _split_countries(m.group(2))
    if not product or not countries:
        return None
    return f"来自{'、'.join(countries)}的{product}"      # house style: 来自墨西哥的碳钢及某些合金钢盘条

_KEEP_UPPER = {"CATAIR", "HTSUS", "IEEPA", "USMCA", "UFLPA", "CBP", "ACE"}
_BOILER = re.compile(r"(?i)subscri|govdelivery|having trouble|view (it|this) (as|in)|this (e-?mail|message) was sent|"
                     r"privacy policy|manage (your )?preferences|do not reply|stay connected")


def _soften_caps(text: str) -> str:
    """'UPDATED GUIDANCE: Section 232' -> 'Updated Guidance: Section 232' (MT handles title case better)."""
    return re.sub(r"\b[A-Z]{6,}\b", lambda m: m.group(0) if m.group(0) in _KEEP_UPPER else m.group(0).capitalize(), text)


def caption_zh(caption: str) -> str:
    """Court captions keep party names in English; only the fixed parts are rendered in Chinese."""
    c = re.sub(r"\s+v\.?\s+", " 诉 ", caption.strip())
    c = re.sub(r"(?<![A-Za-z])United States(?! (?:Steel|Court|International|Trade|Cane|Sugar))", "美国", c)
    return c


def court_title_zh(title: str) -> str | None:
    m = re.match(r"CIT Slip Op\.\s*([\d\-]+):\s*(.+)$", title or "")
    if not m:
        return None
    caption, note = m.group(2), ""
    conf = re.search(r"\s*This opinion is confidential\..*$", caption, re.I)
    if conf:                                          # the court's placeholder text, not part of the caption
        caption, note = caption[:conf.start()], "（判决书暂为保密版本，公开版本待发布）"
    return f"国际贸易法院判决 Slip Op. {m.group(1)}：{caption_zh(caption)}{note}"


def csms_abstract_source(body: str, title: str, limit: int = 420) -> str:
    """First real sentences of a CSMS message body, without the e-mail wrapper or a repeated title."""
    text = re.sub(r"\s+", " ", body or "").strip()
    clean_title = re.sub(r"^\s*CSMS\s*#\s*\d+\s*-\s*", "", title or "").strip()
    if clean_title:
        text = text.replace(clean_title, " ")
    text = re.sub(r"CSMS\s*#\s*\d+\s*-?", " ", text)
    text = re.sub(r"^\s*Cargo Systems Messaging Service\s*", "", text)     # e-mail header line
    out = ""
    for s in translate.split_sentences(re.sub(r"\s+", " ", text)):
        if len(s) < 25 or _BOILER.search(s):
            continue
        if len(out) + len(s) > limit and out:
            break
        out = f"{out} {s}".strip()
    return out[:limit + 200]


def _mt_once(text: str, style: str = "alpha") -> tuple[str | None, str]:
    src, mapping = protect(_soften_caps(text), style)
    phs = "|".join(map(re.escape, mapping)) or "(?!)"
    if mapping and not re.sub(rf"{phs}|[\s:;,.()\-–]", "", src):     # nothing left for the model
        joined = re.sub(r"\s+", "", src)
        for ph, zh_ in mapping.items():
            joined = joined.replace(ph, zh_)
        return joined, ""
    out = translate.translate(src, check_numbers=False)
    raw = " | ".join(translate.LAST_RAW)[:140]
    if not out:
        return None, f"{style}:empty"
    restored = restore(out, mapping)
    if restored is None:
        return None, f"{style}:placeholder_lost [src: {src[:90]}] [mt: {raw}]"
    if not translate.numbers_kept(text, restored):
        return None, f"{style}:number_changed [mt: {raw}]"
    return restored, ""


def _mt_any(text: str) -> tuple[str | None, str]:
    out, why = _mt_once(text, "alpha")
    if out is None:
        out, why2 = _mt_once(text, "num")
        why = f"{why}, {why2}"
    return out, why


def _segments(text: str) -> list[str]:
    if len(text) > 160:
        return translate.split_sentences(text)
    return [p for p in re.split(r"\s*(?::|\s-\s|;)\s+", text) if p]


def _mt(text: str | None, ref: str = "") -> str | None:
    """Glossary-protected MT (two placeholder styles). If the whole text fails a check, each segment
    (title parts or sentences) is translated on its own; any segment still failing keeps it in English."""
    if not text:
        return None
    out, why = _mt_any(text)
    if out is not None:
        return out
    segs = _segments(text)
    if len(segs) > 1:
        parts = []
        for seg in segs:
            o, why_seg = _mt_any(seg)
            if o is None:
                why = f"{why}; segment '{seg[:40]}': {why_seg}"
                break
            parts.append(o)
        else:
            sep = "" if len(text) > 160 else "："
            return sep.join(parts)
    FAILURES.append({"ref": ref, "text": text[:160], "reason": why})
    return None


_CSMS_PREFIX = {"updated guidance": "更新指引", "guidance": "指引", "reminder": "提醒", "update": "更新",
                "correction": "更正", "notice": "通知", "important": "重要", "new": "新增"}


def _when_zh(tail: str) -> str:
    """'on Saturday, December 12, 2026, from 10:00 p.m. ET to Sunday, ... at 4:00 a.m. ET' -> Chinese by rule."""
    t = _DATE.sub(_date_zh, tail)
    t = _TIME.sub(_time_zh, t)
    t = re.sub(r"\b(?:ET|EST|EDT)\b", "", t)
    t = re.sub(r"(?i)\b(on|from|at)\b", " ", t)
    t = re.sub(r"(?i)\bto\b", " 至 ", t)
    t = re.sub(r"[,\s]+", " ", t).strip()
    return t


_MAINT = re.compile(r"(?i)^ACE\s+(Production|Certification)\s*(Standard|Extended|out of cycle)?\s*Invasive Maintenance(?:\s+Window)?\s+(.+)$")


def maintenance_title(subject: str) -> str | None:
    m = _MAINT.match(subject.strip())
    if not m:
        return None
    env = "生产环境" if m.group(1).lower() == "production" else "认证（测试）环境"
    kind = {"standard": "例行", "extended": "延长", "out of cycle": "非例行"}.get((m.group(2) or "").lower(), "")
    when = _when_zh(m.group(3))
    if re.search(r"[A-Za-z]{3,}", when):          # something not understood: leave it to the model
        return None
    return f"ACE {env}{kind}停机维护：{when}"


_QUOTA = re.compile(r"(?i)^(?:Quota Bulletin|QB)\s+(\d{2}-\d{3})\s+(\d{4})\s+(.+?)\s+has been published on our webpage")


def _lookup(term: str) -> str | None:
    g = glossary()
    for section in ("products", "terms"):
        hit = {k.lower(): v for k, v in g[section].items()}.get(term.lower().strip())
        if hit:
            return hit
    return None


def quota_abstract(text: str) -> str | None:
    m = _QUOTA.match(text.strip())
    if not m:
        return None
    what = m.group(3)
    prod = _lookup(what)
    label = f"{prod}（{what}）" if prod else what
    return f"CBP 已在其网站发布配额公告 {m.group(1)}：{m.group(2)} 年度 {label}。具体配额数量和适用条件见原文。"


def csms_title_rule(subject: str, ref: str = "") -> str | None:
    """Fixed patterns seen in CSMS titles, so common messages do not depend on the model."""
    s = subject.strip()
    mt = maintenance_title(s)
    if mt:
        return mt
    m = re.match(r"(?i)^Quota Bulletin\s+(\d{2}-\d{3})\s+(.+)$", s)
    if m:
        y = re.match(r"(\d{4})\s+(.+)$", m.group(2))
        year, what = (y.group(1), y.group(2)) if y else ("", m.group(2))
        prod = _lookup(what)
        label = f"{prod}（{what}）" if prod else what
        return f"配额公告 {m.group(1)}：{year + ' 年度 ' if year else ''}{label}"
    m = re.match(r"(?i)^Harmonized System Update \(HSU\)\s*(\d+)$", s)
    if m:
        return f"协调制度更新（HSU）{m.group(1)}"
    m = re.match(r"(?i)^(updated guidance|guidance|reminder|update|correction|notice|important)\s*:\s*(.+)$", s)
    if m:
        rest = csms_title_rule(m.group(2), ref) or _mt(m.group(2), ref)
        return f"{_CSMS_PREFIX[m.group(1).lower()]}：{rest}" if rest else None
    m = re.match(r"(?i)^Section (232|301) Duties on (?:Imports of )?(.+)$", s)
    if m:
        what = _mt(m.group(2), ref)
        return f"{what}的 {m.group(1)} 条款关税" if what else None
    return None


# --- CBP Customs Bulletin ------------------------------------------------------------------------
_NUMW = {"ONE": "一", "TWO": "两", "THREE": "三", "FOUR": "四", "FIVE": "五", "SIX": "六", "SEVEN": "七",
         "EIGHT": "八", "NINE": "九", "TEN": "十"}
_ACT = {"REVOCATION": "撤销", "MODIFICATION": "修改"}
_SUBJECT = [("TARIFF CLASSIFICATION", "税则归类"), ("COUNTRY OF ORIGIN MARKING", "原产国标记"),
            ("COUNTRY OF ORIGIN", "原产国认定"), ("ELIGIBILITY", "优惠资格"), ("VALUATION", "海关估价"),
            ("MARKING", "原产地标记")]
_RULING_ACT = re.compile(r"(PROPOSED\s+)?(REVOCATION|MODIFICATION)\s+OF\s+(?:(\w+)\s+RULING\s+LETTERS?|TREATMENT)")


_BULLETIN_MT_USED: list[bool] = []


def _bulletin_product(x: str) -> str:
    x = x.strip().rstrip(".")
    certain = bool(re.match(r"(?i)^certain\s+", x))
    core = re.sub(r"(?i)^certain\s+", "", x)
    hit = _lookup(core)
    if hit:
        return ("某些" if certain else "") + hit
    mt = _mt(core.lower(), "bulletin-product") if translate.available() else None
    if mt:
        _BULLETIN_MT_USED.append(True)
        return f"{'某些' if certain else ''}{mt}（{smart_title_en(core)}）"
    return smart_title_en(x)                       # product kept in English, e.g. "Certain LED Lamps"


def smart_title_en(text: str) -> str:
    from .sources.bulletin import smart_title
    return smart_title(text.upper())


def bulletin_heading_zh(heading: str) -> str | None:
    """'PROPOSED REVOCATION OF ONE RULING LETTER AND PROPOSED REVOCATION OF TREATMENT RELATING TO THE TARIFF
    CLASSIFICATION OF CERTAIN LED LAMPS' -> '拟撤销一份裁定函及拟撤销相关待遇（某些LED灯的税则归类）'."""
    h = re.sub(r"\s+", " ", heading.upper()).strip()
    subjects = "|".join(re.escape(en) for en, _ in _SUBJECT)
    m = re.match(rf"^(.+?)\s+RELATING TO (?:THE )?({subjects})\s+OF\s+(.+)$", h)
    if not m:
        return None
    acts_txt, subj_txt, product = m.groups()
    acts = []
    for a in _RULING_ACT.finditer(acts_txt):
        verb = ("拟" if a.group(1) else "") + _ACT[a.group(2)]
        if a.group(3):
            n = _NUMW.get(a.group(3)) or (a.group(3) if a.group(3).isdigit() else None)
            if not n:
                return None
            acts.append(f"{verb}{n}份裁定函")
        else:
            acts.append(f"{verb}相关待遇")
    leftover = re.sub(r"[\s,;]|AND", "", _RULING_ACT.sub("", acts_txt))
    subj = next((zh_ for en, zh_ in _SUBJECT if subj_txt == en), None)
    if not acts or leftover or not subj:
        return None
    joined = "、".join(acts[:-1]) + ("及" if len(acts) > 1 else "") + acts[-1]
    return f"{joined}（{_bulletin_product(product)}的{subj}）"


def bulletin_title_zh(row: dict) -> str | None:
    title = row.get("title") or ""
    m = re.match(r"^Customs Bulletin and Decisions Vol\. (\d+), No\. (\d+)(?: \((\d{4})-(\d{2})-(\d{2})\))?$", title)
    if m:
        date = f"（{m.group(3)}年{int(m.group(4))}月{int(m.group(5))}日）" if m.group(3) else ""
        return f"海关公报 第 {m.group(1)} 卷第 {m.group(2)} 期{date}"
    m = re.match(r"^CB (\d+)-(\d+): (.+)$", title)
    if not m:
        return None
    heading = m.group(3)
    zh_ = bulletin_heading_zh(heading)
    if not zh_ and translate.available():
        zh_ = _mt(heading, row.get("item_id", ""))
        if zh_:
            _BULLETIN_MT_USED.append(True)
    return f"海关公报 {m.group(1)}-{m.group(2)}：{zh_}" if zh_ else None


_ITC_PHASE = {"section 337 complaint": "收到 337 申诉，尚未立案", "section 337": "337 调查立案",
              "five-year review": "日落复审启动", "factfinding": "332 事实调查", "safeguard": "保障措施调查",
              "preliminary": "初步调查阶段", "final": "终裁调查阶段", "review": "复审", "full review": "全面复审",
              "expedited review": "快速复审", "remand": "发回重审", "violation": "违法调查", "advisory": "咨询意见",
              "enforcement": "执行程序", "modification": "修改程序"}


def itc_title_zh(title: str) -> str | None:
    """'USITC 701-TA-808 and 731-TA-1809 (Preliminary): Amine Compounds from China'
    -> 'USITC 新立案 701-TA-808、731-TA-1809（初步调查阶段）：来自中国的 Amine Compounds'."""
    m = re.match(r"^USITC (.+?)(?: \(([^)]+)\))?(?:: (.+))?$", title or "")
    if not m:
        return None
    numbers = "" if m.group(1) == "new case" else re.sub(r"\s*(?:,| and |&)\s*", "、", m.group(1)).strip("、")
    phase = _ITC_PHASE.get((m.group(2) or "").strip().lower(), m.group(2) or "")
    subject = (m.group(3) or "").strip()
    if subject:
        parts = split_subject(subject)
        subj_zh = fr_title_rule(subject) or (f"来自{'、'.join(parts[1])}的 {re.sub(r'(?i)^certain ', '', parts[0])}" if parts else subject)
    else:
        subj_zh = ""
    if (m.group(2) or "").strip().lower() == "section 337 complaint":
        head = "USITC 收到 337 申诉" + (f" {numbers}" if numbers else "") + "（尚未立案）"
    else:
        head = ("USITC 新立案" + (f" {numbers}" if numbers else "")) + (f"（{phase}）" if phase else "")
    return f"{head}：{subj_zh}" if subj_zh else head


def for_item(row: dict) -> dict | None:
    """row: item_id, doc_kind, title, summary. Returns an update, or None to retry on a later run."""
    kind, title = row.get("doc_kind"), row.get("title") or ""
    if kind == "itc_case":
        t = itc_title_zh(title)
        return {"item_id": row["item_id"], "title_zh": t, "abstract_zh": None,
                "zh_method": "rule" if t else "editor", "zh_version": ZH_VERSION}
    if kind in ("wh_action", "ustr_press"):
        # official titles, short and policy-heavy: the local model renders them poorly, so the Claude editor writes them
        return {"item_id": row["item_id"], "title_zh": None, "abstract_zh": None, "zh_method": "editor", "zh_version": ZH_VERSION}
    if kind == "news":
        try:
            lang = (json.loads(row.get("extra") or "{}") or {}).get("language", "")
        except (TypeError, ValueError):
            lang = ""
        if lang == "Chinese":                      # already Chinese: shown as is
            return {"item_id": row["item_id"], "title_zh": title, "abstract_zh": None, "zh_method": "rule", "zh_version": ZH_VERSION}
        # headlines are short, idiomatic and full of names: the local model renders them badly (seen 2026-12-15),
        # so media titles are left for the Claude editor and shown in the original language until then
        return {"item_id": row["item_id"], "title_zh": None, "abstract_zh": None, "zh_method": "editor",
                "zh_version": ZH_VERSION}
    if kind == "customs_bulletin":
        _BULLETIN_MT_USED.clear()
        t = bulletin_title_zh(row)
        if t is None and not translate.available():
            return None
        method = (translate.METHOD if _BULLETIN_MT_USED else "rule") if t else "failed"
        return {"item_id": row["item_id"], "title_zh": t, "abstract_zh": None, "zh_method": method, "zh_version": ZH_VERSION}
    if kind == "court_opinion":
        t = court_title_zh(title)
        return {"item_id": row["item_id"], "title_zh": t, "abstract_zh": None,
                "zh_method": "rule" if t else "failed", "zh_version": ZH_VERSION}
    if not translate.available():
        return None
    if kind == "csms":
        m = re.match(r"\s*CSMS\s*#\s*(\d+)\s*-\s*(.+)$", title)
        number, subject = (m.group(1), m.group(2)) if m else (None, title)
        t = csms_title_rule(subject, row["item_id"]) or _mt(subject, row["item_id"])
        t = (f"CSMS #{number}：{t}" if number else t) if t else None
        src = csms_abstract_source(row.get("summary") or "", title)
        if maintenance_title(subject or ""):
            a = None                                   # the title already says everything the message says
        else:
            a = quota_abstract(src) if src else None
            a = a or (_mt(src, row["item_id"] + ":abstract") if src else None)
    else:
        t, a = _mt(title, row["item_id"]), None
    return {"item_id": row["item_id"], "title_zh": t, "abstract_zh": a,
            "zh_method": translate.METHOD if t else "failed", "zh_version": ZH_VERSION}


# --- FR abstracts by sentence templates ------------------------------------------------------------
# The local model rewrites placeholders in long legal sentences (seen in the run log: XQZC -> XC, invented
# numbers), so FR SUMMARY paragraphs are rendered sentence by sentence from fixed patterns instead.
# Only sentences that match a pattern are rendered; the rest are left out and the original is one click away.
_COMMERCE = r"(?:The\s+)?(?:U\.S\.\s+)?(?:Department of Commerce|Commerce)(?:\s*\(Commerce\))?"
_WHEN = {"preliminarily": "初步", "finally": "最终", "": ""}


def _period(text: str) -> str | None:
    m = re.search(r"(?i)period of (review|investigation)[^.]*?(" + _DATE.pattern[4:] + r")[,\s]+through\s+(" + _DATE.pattern[4:] + ")", text)
    if not m:
        return None
    d = [_DATE.sub(_date_zh, x) for x in (m.group(2), m.group(7))]
    return f"{'复审期' if m.group(1).lower() == 'review' else '调查期'}为{d[0]}至{d[1]}"


def fr_abstract_rule(abstract: str, subject_zh: str, kind: str | None = None) -> str | None:
    text = re.sub(r"\s+", " ", abstract or "").strip()
    if not text:
        return None
    out: list[str] = []
    period = _period(text)
    for sent in translate.split_sentences(text):
        m = re.match(rf"(?i){_COMMERCE}\s+(preliminarily |finally )?determines? that .*?(?:were|have been) made at "
                     r"(?:prices below normal value|less than (?:normal|fair) value)", sent)
        if m:
            when = _WHEN[(m.group(1) or "").strip().lower()]
            out.append(f"美国商务部{when}认定，{subject_zh}存在以低于正常价值销售（倾销）的情况" + (f"，{period}" if period else "") + "。")
            continue
        m = re.match(rf"(?i){_COMMERCE}\s+(preliminarily |finally )?determines? that countervailable subsidies (?:were|are being|have been) provided", sent)
        if m:
            when = _WHEN[(m.group(1) or "").strip().lower()]
            out.append(f"美国商务部{when}认定，{subject_zh}的生产商和出口商获得了可抵消补贴" + (f"，{period}" if period else "") + "。")
            continue
        m = re.search(r"(?i)(partially )?rescind(?:ing|s)? (?:this|the) (?:administrative )?review(?: with respect to| for)? (\d+|one|two|three|four|five|six|seven|eight|nine|ten) compan", sent)
        if m:
            n = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}.get(m.group(2).lower(), m.group(2))
            out.append(f"商务部同时{'部分' if m.group(1) else ''}撤销对 {n} 家公司的复审。")
            continue
        if re.search(r"(?i)interested parties are invited to comment|invite interested parties to comment", sent):
            out.append("欢迎利害关系方就上述结果提交评论。")
            continue
        m = re.search(r"(?i)amending the (final|preliminary) results.*?to correct (?:a |certain )?ministerial errors?", sent)
        if m:
            out.append(f"美国商务部正在修正{subject_zh}相关复审的{'最终' if m.group(1).lower() == 'final' else '初步'}结果，以更正计算或文书性错误（ministerial errors）" + (f"；{period}" if period else "") + "。")
            continue
        m = re.search(r"(?i)is issuing (?:an? )?(antidumping|countervailing)(?: duty)? orders? on", sent)
        if m:
            out.append(f"基于美国商务部和美国国际贸易委员会的肯定性终裁，商务部对{subject_zh}发布{'反倾销' if m.group(1).lower() == 'antidumping' else '反补贴'}税令。")
            continue
        m = re.search(r"(?i)revocation of the .*?orders? would (?:be )?likely (?:to )?lead to (?:the )?continuation or recurrence of (dumping|countervailable subsidies)", sent)
        if m:
            what = "倾销" if m.group(1).lower() == "dumping" else "可抵消补贴"
            out.append(f"美国商务部认定，若撤销对{subject_zh}的现行税令，可能导致{what}继续或再度发生。")
            continue
        m = re.search(r"(?i)\b(is|are) initiating (?:a |an )?(less-than-fair-value|antidumping duty|countervailing duty|circumvention|changed circumstances|new shipper) (investigation|inquiry|review)", sent)
        if m:
            label = {"less-than-fair-value": "反倾销（低于公平价值）", "antidumping duty": "反倾销", "countervailing duty": "反补贴",
                     "circumvention": "反规避", "changed circumstances": "情势变更", "new shipper": "新出口商"}[m.group(2).lower()]
            out.append(f"美国商务部对{subject_zh}发起{label}{'调查' if m.group(3).lower() != 'review' else '复审'}。")
            continue
    # de-duplicate (the period may be appended twice)
    seen, uniq = set(), []
    for o in out:
        if o not in seen:
            seen.add(o)
            uniq.append(o)
    return "".join(uniq) or None


def for_fr(doc: dict) -> dict | None:
    """doc: document_number, subject, title, abstract_en."""
    subject = doc.get("subject") or doc.get("title")
    rule = fr_title_rule(subject)
    t = rule or (fr_title_partial(subject) if translate.available() else None) or \
        (_mt(subject, doc["document_number"]) if translate.available() else None)
    if not t and not translate.available():
        return None
    subj_zh = rule or (t if t and not re.search(r"[A-Za-z]{4,}", t) else None) or f"涉案产品（{subject}）"
    a = fr_abstract_rule(doc.get("abstract_en") or "", subj_zh)
    method = "rule" if rule else (translate.METHOD if t else "failed")
    return {"document_number": doc["document_number"], "title_zh": t, "abstract_zh": a,
            "zh_method": method, "zh_version": ZH_VERSION}
