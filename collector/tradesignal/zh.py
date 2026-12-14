"""Chinese title and short Chinese abstract for each record shown on the site.

Order of preference, most reliable first:
  1. 'rule'  - built from parsed facts and fixed wording (court captions, CSMS numbers);
  2. 'mt:*'  - local machine translation (translate.py), only if every number survived;
  3. nothing - the site keeps the English original and says so.
The English original is never overwritten; the page always links to it.
"""
from __future__ import annotations

import re

from . import translate

ZH_VERSION = 1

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


def _mt(text: str | None) -> str | None:
    return translate.translate(_soften_caps(text)) if text else None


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
        t = _mt(subject)
        t = (f"CSMS #{number}：{t}" if number else t) if t else None
        src = csms_abstract_source(row.get("summary") or "", title)
        a = _mt(src) if src else None
    else:
        t, a = _mt(title), None
    return {"item_id": row["item_id"], "title_zh": t, "abstract_zh": a,
            "zh_method": translate.METHOD if t else "failed", "zh_version": ZH_VERSION}


def for_fr(doc: dict) -> dict | None:
    """doc: document_number, subject, title, abstract_en."""
    if not translate.available():
        return None
    t = _mt(doc.get("subject") or doc.get("title"))
    a = _mt(doc.get("abstract_en")) if doc.get("abstract_en") else None
    return {"document_number": doc["document_number"], "title_zh": t, "abstract_zh": a,
            "zh_method": translate.METHOD if t else "failed", "zh_version": ZH_VERSION}
