"""Load the shared rule file (config/rules.json) and pre-compile its patterns."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

RULES_PATH = Path(__file__).resolve().parents[2] / "config" / "rules.json"


@dataclass(frozen=True)
class Rules:
    raw: dict
    trade_agencies: frozenset[str]
    title_keywords: tuple[str, ...]
    proceeding: tuple[tuple[str, re.Pattern], ...]
    phase: tuple[tuple[str, re.Pattern], ...]
    entity: dict[str, re.Pattern]
    countries: dict
    products: dict
    headings: tuple[tuple[str, str], ...] = ()


@lru_cache(maxsize=1)
def load_rules(path: str | None = None) -> Rules:
    raw = json.loads(Path(path or RULES_PATH).read_text(encoding="utf-8"))
    flags = re.IGNORECASE
    return Rules(
        raw=raw,
        trade_agencies=frozenset(a.lower() for a in raw["fr_trade_agencies"]),
        title_keywords=tuple(k.lower() for k in raw["fr_trade_title_keywords"]),
        proceeding=tuple((k, re.compile(v, flags)) for k, v in raw["proceeding_patterns"]),
        phase=tuple((k, re.compile(v, flags)) for k, v in raw["phase_patterns"]),
        # Case numbers and EAPA are case-sensitive by design (A-552-801, "EAPA").
        entity={k: re.compile(v, 0 if k in ("adcvd_case", "itc_case") else flags)
                for k, v in raw["entity_patterns"].items()},
        countries=raw["countries"],
        products=raw["products"],
        # longest first so the more specific heading wins
        headings=tuple(sorted(((h, k) for h, k in raw.get("fr_title_headings", [])),
                              key=lambda x: -len(x[0]))),
    )
