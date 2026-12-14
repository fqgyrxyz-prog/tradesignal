"""Source adapters for the main track. Each adapter turns one source into a list of Item records.

An adapter never talks to the database: main_sources.py asks the Worker which items are new,
adds summaries and sends them. Adapters raise on a broken source; the runner isolates failures.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field


@dataclass
class Item:
    source_id: str
    doc_kind: str                 # csms | court_opinion | customs_ruling
    key: str                      # stable per-source identity (CSMS number, slip-op number, ruling number)
    canonical_url: str
    title: str
    published_at: str | None      # ISO date or datetime (UTC) when known
    credibility: str              # A1 | A2 | ...
    relevance: float              # 0..1; < 0.5 is hidden by default on the website
    relevance_hits: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    extra: dict = field(default_factory=dict)
    summary: str | None = None    # plain text, only where the source allows storing it
    entities: list = field(default_factory=list)
    summaries: dict = field(default_factory=dict)   # summary_zh / summary_en / summary_vi

    @property
    def item_id(self) -> str:
        return hashlib.sha1(f"{self.source_id}|{self.key}".encode("utf-8")).hexdigest()
