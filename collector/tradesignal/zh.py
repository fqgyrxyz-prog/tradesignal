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

ZH_VERSION = 4          # 2: glossary; 3: segment retry; 4: CSMS terms + codes protected

FAILURES: list[dict] = []   # why texts were kept in English during this run (printed in the run log)

_GLOSSARY = Path(__file__).resolve().parents[2] / "config" / "glossary_zh.json"
_PH = [f"XQZ{chr(65 + i)}" for i in range(26)]          # placeholders the MT model copies through unchanged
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
    rx = re.compile(r"(?<![A-Za-z])(" + "|".join(re.escape(k) for k in keys) + r")(?![A-Za-z])", re.I)
    return rx, table


def protect(text: str) -> tuple[str, dict[str, str]]:
    """Replace glossary terms by placeholders; returns (text, {placeholder: chinese})."""
    rx, table = _term_regex()
    mapping: dict[str, str] = {}
    by_zh: dict[str, str] = {}

    def sub(m):
        zh_ = table[m.group(1).lower()]
        if zh_ in by_zh:
            return by_zh[zh_]
        if len(mapping) >= len(_PH):
            return m.group(0)
        ph = _PH[len(mapping)]
        mapping[ph], by_zh[zh_] = zh_, ph
        return ph
    out = rx.sub(sub, text)
    for code in dict.fromkeys(_CODE.findall(out)):       # codes go through untouched
        if code.startswith("XQZ") or len(mapping) >= len(_PH):
            continue
        ph = _PH[len(mapping)]
        mapping[ph] = code
        out = re.sub(r"(?<![A-Za-z0-9])" + re.escape(code) + r"(?![A-Za-z0-9])", ph, out)
    out = re.sub(r"(XQZ[A-Z])\s*\(\1\)", r"\1", out)     # "oil country tubular goods (OCTG)" -> one term
    return out, mapping


def restore(text: str, mapping: dict[str, str]) -> str | None:
    """Put the Chinese terms back; None if the model dropped or mangled any placeholder."""
    for ph, zh_ in mapping.items():
        rx = re.compile(r"\s*".join(ph), re.I)
        if not rx.search(text):
            return None
        text = rx.sub(zh_, text)
    if re.search(r"XQZ", text, re.I):
        return None
    return text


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
    return f"国际贸易法院判决 Slip Op. {m.group(1)}：{caption_zh(m.group(2))}"


def csms_abstract_source(body: str, title: str, limit: int = 420) -> str:
    """First real sentences of a CSMS message body, without the e-mail wrapper or a repeated title."""
    text = re.sub(r"\s+", " ", body or "").strip()
    clean_title = re.sub(r"^\s*CSMS\s*#\s*\d+\s*-\s*", "", title or "").strip()
    if clean_title:
        text = text.replace(clean_title, " ")
    text = re.sub(r"CSMS\s*#\s*\d+\s*-?", " ", text)
    out = ""
    for s in translate.split_sentences(re.sub(r"\s+", " ", text)):
        if len(s) < 25 or _BOILER.search(s):
            continue
        if len(out) + len(s) > limit and out:
            break
        out = f"{out} {s}".strip()
    return out[:limit + 200]


def _mt_once(text: str) -> tuple[str | None, str]:
    src, mapping = protect(_soften_caps(text))
    if mapping and not re.sub(r"XQZ[A-Z]|[\s:;,.()\-–]", "", src):     # nothing left for the model
        joined = re.sub(r"\s+", "", src)
        for ph, zh_ in mapping.items():
            joined = joined.replace(ph, zh_)
        return joined, ""
    out = translate.translate(src)
    if out is None:
        return None, "number_lost_or_empty"
    restored = restore(out, mapping)
    if restored is None:
        return None, "glossary_term_dropped"
    if not translate.numbers_kept(text, restored):
        return None, "number_changed"
    return restored, ""


def _segments(text: str) -> list[str]:
    if len(text) > 160:
        return translate.split_sentences(text)
    return [p for p in re.split(r"\s*(?::|\s-\s|;)\s+", text) if p]


def _mt(text: str | None, ref: str = "") -> str | None:
    """Glossary-protected MT. If the whole text fails a check, each segment (title parts or sentences)
    is translated on its own; any segment still failing keeps the whole text in English."""
    if not text:
        return None
    out, why = _mt_once(text)
    if out is not None:
        return out
    segs = _segments(text)
    if len(segs) > 1:
        parts = []
        for seg in segs:
            o, why_seg = _mt_once(seg)
            if o is None:
                why = f"{why}; segment: {why_seg}"
                break
            parts.append(o)
        else:
            sep = "" if len(text) > 160 else "："
            return sep.join(parts)
    FAILURES.append({"ref": ref, "text": text[:160], "reason": why})
    return None


def for_item(row: dict) -> dict | None:
    """row: item_id, doc_kind, title, summary. Returns an update, or None to retry on a later run."""
    kind, title = row.get("doc_kind"), row.get("title") or ""
    if kind == "court_opinion":
        t = court_title_zh(title)
        return {"item_id": row["item_id"], "title_zh": t, "abstract_zh": None,
                "zh_method": "rule" if t else "failed", "zh_version": ZH_VERSION}
    if not translate.available():
        return None
    if kind == "csms":
        m = re.match(r"\s*CSMS\s*#\s*(\d+)\s*-\s*(.+)$", title)
        number, subject = (m.group(1), m.group(2)) if m else (None, title)
        t = _mt(subject, row["item_id"])
        t = (f"CSMS #{number}：{t}" if number else t) if t else None
        src = csms_abstract_source(row.get("summary") or "", title)
        a = _mt(src, row["item_id"] + ":abstract") if src else None
    else:
        t, a = _mt(title, row["item_id"]), None
    return {"item_id": row["item_id"], "title_zh": t, "abstract_zh": a,
            "zh_method": translate.METHOD if t else "failed", "zh_version": ZH_VERSION}


def for_fr(doc: dict) -> dict | None:
    """doc: document_number, subject, title, abstract_en."""
    subject = doc.get("subject") or doc.get("title")
    rule = fr_title_rule(subject)
    if not translate.available():
        if rule and not doc.get("abstract_en"):
            return {"document_number": doc["document_number"], "title_zh": rule, "abstract_zh": None,
                    "zh_method": "rule", "zh_version": ZH_VERSION}
        return None
    t = rule or fr_title_partial(subject) or _mt(subject, doc["document_number"])
    a = _mt(doc.get("abstract_en"), doc["document_number"] + ":abstract") if doc.get("abstract_en") else None
    method = translate.METHOD if (a or (t and not rule)) else ("rule" if rule else "failed")
    return {"document_number": doc["document_number"], "title_zh": t, "abstract_zh": a,
            "zh_method": method, "zh_version": ZH_VERSION}
