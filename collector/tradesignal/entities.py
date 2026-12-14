"""Rule-based entity extraction and proceeding/phase detection.

Every match keeps a short snippet of the source text so a reviewer can see why it fired.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .rules import Rules, load_rules


@dataclass(frozen=True, order=True)
class Entity:
    type: str
    value: str
    snippet: str = ""


def _snippet(text: str, start: int, end: int, pad: int = 40) -> str:
    s = max(0, start - pad)
    e = min(len(text), end + pad)
    return text[s:e].replace("\n", " ").strip()


def _word_pattern(term: str) -> re.Pattern:
    # Latin terms need word boundaries ("Thai" must not match "Thailand"-free text like "Thaiyo");
    # CJK / Vietnamese terms are matched as plain substrings.
    if re.fullmatch(r"[A-Za-z0-9 .\-]+", term):
        return re.compile(r"(?<![A-Za-z])" + re.escape(term) + r"(?![A-Za-z])", re.IGNORECASE)
    return re.compile(re.escape(term))


def _dictionary_hits(text: str, table: dict, etype: str) -> list[Entity]:
    found: dict[str, Entity] = {}
    for code, names in table.items():
        for lang in ("en", "zh", "vi"):
            for term in names.get(lang, []):
                if etype == "country" and term in ("EU",):
                    pat = re.compile(r"(?<![A-Za-z])EU(?![A-Za-z])")  # case-sensitive
                else:
                    pat = _word_pattern(term)
                m = pat.search(text)
                if m and code not in found:
                    found[code] = Entity(etype, code, _snippet(text, m.start(), m.end()))
    return list(found.values())


_DASHES = str.maketrans({"\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2014": "-", "\u2212": "-"})


def normalize_dashes(text: str) -> str:
    """The Federal Register prints case numbers with en dashes ("A\u2013201\u2013830")."""
    return text.translate(_DASHES)


def extract_entities(text: str, rules: Rules | None = None) -> list[Entity]:
    rules = rules or load_rules()
    text = normalize_dashes(text)
    out: set[Entity] = set()
    for etype, pat in rules.entity.items():
        for m in pat.finditer(text):
            value = m.group(1)
            if etype == "legal_basis":
                value = re.sub(r"\s+", " ", value).upper().replace("SECTION", "Section")
            if etype == "hts" and "." not in value and not re.search(r"(?i)hts|heading", m.group(0)):
                continue
            out.add(Entity(etype, value, _snippet(text, m.start(), m.end())))
    out.update(_dictionary_hits(text, rules.countries, "country"))
    out.update(_dictionary_hits(text, rules.products, "product"))
    return sorted(out)


def detect_stage(title: str, rules: Rules | None = None) -> dict:
    """Return {'proceeding': str|None, 'phase': str|None} from a document title."""
    rules = rules or load_rules()
    proceeding = next((k for k, p in rules.proceeding if p.search(title)), None)
    phase = next((k for k, p in rules.phase if p.search(title)), None)
    return {"proceeding": proceeding, "phase": phase}
