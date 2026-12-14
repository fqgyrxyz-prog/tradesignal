"""Main track, non-FR sources: CBP CSMS, CIT slip opinions, CBP CROSS (origin/marking rulings).

Each source runs on its own: one failing source is logged (GitHub log + source-health page) and the
others continue. Only new items (or items still changing, such as CIT opinions whose public version
is not yet posted) are sent, to keep D1 writes low.
"""
from __future__ import annotations

import json
import traceback
from dataclasses import asdict
from typing import Callable

from .main_fr import _request, now_iso
from .normalize import content_hash
from .sources import Item, cit, cross, csms

RECENT_REFRESH_DAYS = 14


def fetch_csms(get) -> list[Item]:
    return csms.parse_feed(get(csms.FEED_URL))


def fetch_cit(get) -> list[Item]:
    return cit.parse_page(get(cit.PAGE_URL).decode("utf-8", "replace"))


def fetch_cross(get) -> list[Item]:
    seen: dict[str, Item] = {}
    for url in cross.search_urls():
        for it in cross.parse_search(get(url)):
            seen.setdefault(it.key, it)
    return list(seen.values())


ALL_ADAPTERS: list[tuple[str, Callable]] = [
    (csms.SOURCE_ID, fetch_csms),
    (cit.SOURCE_ID, fetch_cit),
    (cross.SOURCE_ID, fetch_cross),
]


def enabled_adapters() -> list[tuple[str, Callable]]:
    """CROSS stays off unless rules.json cross.enabled is true (it answered 403 on 2026-12-14)."""
    from .rules import load_rules
    cross_on = bool(load_rules().raw.get("cross", {}).get("enabled", False))
    return [(sid, f) for sid, f in ALL_ADAPTERS if sid != cross.SOURCE_ID or cross_on]


def to_payload(it: Item, first_seen: str) -> tuple[dict, list[dict]]:
    item = {
        "item_id": it.item_id, "source_id": it.source_id, "canonical_url": it.canonical_url, "title": it.title,
        "lang": "en", "published_at": it.published_at, "first_seen_at": first_seen,
        "content_hash": content_hash(it.title, it.summary), "summary": it.summary, "credibility": it.credibility,
        "relevance": it.relevance, "relevance_hits": it.relevance_hits, "tags": it.tags, "extra": it.extra,
        "doc_kind": it.doc_kind, **it.summaries,
    }
    ents = [{"item_id": it.item_id, "type": e.type, "value": e.value, "snippet": e.snippet[:200]} for e in it.entities]
    return item, ents


def needs_refresh(it: Item) -> bool:
    return bool(it.extra.get("public_version_pending"))


def run(api_base: str, token: str, *, get=None, api_post=None, adapters=None) -> dict:
    get = get or (lambda url: _request(url))
    api_post = api_post or (lambda path, body: _request(api_base + path, token=token, body=body))
    report = {}
    for source_id, fetch in (adapters if adapters is not None else enabled_adapters()):
        started = now_iso()
        run_rec = {"run_id": f"main-{source_id}-{started}", "track": "main", "source_id": source_id,
                   "started_at": started}
        try:
            items = fetch(get)
            ids = [it.item_id for it in items]
            known = set(json.loads(api_post("/api/collector/known", {"item_ids": ids})).get("known", [])) if ids else set()
            send = [it for it in items if it.item_id not in known or needs_refresh(it)]
            payload, ents = [], []
            for it in send:
                p, e = to_payload(it, now_iso())
                payload.append(p)
                ents.extend(e)
            run_rec.update(read_count=len(items), new_count=len([i for i in send if i.item_id not in known]),
                           changed_count=len([i for i in send if i.item_id in known]),
                           filtered_count=len([i for i in items if i.relevance < 0.5]), finished_at=now_iso())
            for i in range(0, max(len(payload), 1), 100):
                api_post("/api/ingest", {"items": payload[i:i + 100], "entities": [x for x in ents
                         if x["item_id"] in {p["item_id"] for p in payload[i:i + 100]}],
                         "runs": [run_rec] if i == 0 else []})
            report[source_id] = {"read": len(items), "sent": len(send)}
        except Exception as e:  # one source failing must not stop the others
            run_rec.update(finished_at=now_iso(), error_type=type(e).__name__, error_detail=str(e)[:500])
            report[source_id] = {"error": f"{type(e).__name__}: {e}"[:300]}
            traceback.print_exc()
            try:
                api_post("/api/ingest", {"items": [], "entities": [], "runs": [run_rec]})
            except Exception:
                traceback.print_exc()
    return report
