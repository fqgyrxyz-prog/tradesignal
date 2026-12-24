"""Main track, non-FR sources: CBP CSMS, CIT slip opinions, CBP CROSS (origin/marking rulings).

Each source runs on its own: one failing source is logged (GitHub log + source-health page) and the
others continue. Only new items (or items still changing, such as CIT opinions whose public version
is not yet posted) are sent, to keep D1 writes low.
"""
from __future__ import annotations

import inspect
import json
import os
import re
import tempfile
import traceback
from datetime import datetime, timezone
from dataclasses import asdict
from typing import Callable

from .main_fr import _request, now_iso
from .normalize import content_hash
from .sources import Item, bulletin, cit, cross, csms, gdelt, itc_fr, itc_ids, ustr, whitehouse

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


DIAG_DIR = os.environ.get("TS_DIAG_DIR", os.path.join(tempfile.gettempdir(), "tradesignal-diag"))


def _diag(name: str, data) -> None:
    """Small diagnostics file; the editorial step copies it to the public `editorial` branch (diagnostics/)."""
    try:
        os.makedirs(DIAG_DIR, exist_ok=True)
        with open(os.path.join(DIAG_DIR, name), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
    except OSError:
        pass


def fetch_bulletin(get, known=None, get_pdf=None, today=None) -> list[Item]:
    """Lists the current-volume issues (following the volume/year page if the main page does not link them),
    then downloads only issues not seen before (newest first, bounded per run)."""
    vol, year = bulletin.current_volume(today), (today.year if today else datetime.now(timezone.utc).year)
    html_text = get(bulletin.PAGE_URL).decode("utf-8", "replace")
    links = bulletin.page_links(html_text)
    visited: list[str] = []
    # current layout (2026-12-15): main page lists one document page per issue; the PDF is on that page
    issues = bulletin.parse_issue_links(links, min_vol=vol - 1)
    if not issues:                         # older layouts: PDFs on the main page or on a volume/year page
        issues = bulletin.parse_listing(html_text, min_vol=vol - 1)
        if not issues:
            for url in bulletin.subpage_candidates(links, vol, year):
                visited.append(url)
                issues = bulletin.parse_listing(get(url).decode("utf-8", "replace"), base_url=url, min_vol=vol - 1)
                if issues:
                    break
    issues = issues[:bulletin.CONSIDER_LATEST]
    _diag("bulletin_links.json", {"page": bulletin.PAGE_URL, "followed": visited,
                                  "issues_found": [i.get("pdf") or i.get("page") for i in issues],
                                  "links": [{"href": h, "text": t[:120]} for h, t in links
                                            if any(k in (h + t).lower() for k in ("bulletin", "vol", ".pdf", str(year)))][:150]})
    if not issues:
        raise ValueError(f"Customs Bulletin: no Vol. {vol - 1}/{vol} issues found (see diagnostics/bulletin_links.json)")
    ids = {bulletin.issue_item_id(i["key"]): i for i in issues}
    seen = known(list(ids)) if known else set()
    todo = [i for iid, i in ids.items() if iid not in seen][:bulletin.NEW_ISSUES_PER_RUN]
    get_pdf = get_pdf or (lambda url: _request(url, timeout=90, max_bytes=bulletin.MAX_PDF_BYTES))
    out: list[Item] = []
    for issue in todo:
        if not issue.get("pdf"):           # document page -> PDF link
            issue["pdf"] = bulletin.pdf_from_issue_page(get(issue["page"]).decode("utf-8", "replace"), issue["page"], issue["key"])
            if not issue["pdf"]:           # not posted yet: try again next run
                continue
        try:
            pages = bulletin.pdf_pages(get_pdf(issue["pdf"]))
        except (ValueError, RuntimeError) as e:
            # too large / unreadable PDF: store the issue record with the reason, so it is not retried every run
            out.append(bulletin.unreadable_issue(issue, f"{type(e).__name__}: {e}"[:200]))
            continue
        parsed = bulletin.parse_issue_pages(pages)
        if not parsed["notices"]:              # unexpected layout: keep a small public-text sample for the developer
            text = "\n".join(pages)
            _diag(f"bulletin_issue_{issue['key']}.json", {
                "pdf": issue["pdf"], "pages": len(pages), "chars": len(text),
                "agency_lines": len(re.findall(r"(?m)^\s*AGENCY:", text)), "slip_ops": parsed["slip_ops"],
                "header_found": bool(parsed["date"]), "first_pages": [p[:1500] for p in pages[:3]]})
        out.extend(bulletin.build_items(issue, parsed))
    return out


ALL_ADAPTERS: list[tuple[str, Callable]] = [
    (csms.SOURCE_ID, fetch_csms),
    (cit.SOURCE_ID, fetch_cit),
    (cross.SOURCE_ID, fetch_cross),
    (bulletin.SOURCE_ID, fetch_bulletin),
    (gdelt.SOURCE_ID, lambda get: gdelt.fetch(get)),
    (itc_fr.SOURCE_ID, lambda get: itc_fr.fetch(get)),
    (whitehouse.SOURCE_ID, lambda get: whitehouse.fetch(lambda url: _request(url, timeout=60, max_bytes=whitehouse.MAX_BYTES), diag=_diag)),
    (ustr.SOURCE_ID, lambda get: ustr.fetch(get, diag=_diag)),
    (itc_ids.SOURCE_ID, lambda get: itc_ids.fetch(lambda url: _request(url, timeout=120, max_bytes=itc_ids.MAX_BYTES), diag=_diag)),
]


def enabled_adapters() -> list[tuple[str, Callable]]:
    """CROSS stays off unless rules.json cross.enabled is true (it answered 403 on 2026-12-14).
    The Customs Bulletin runs unless rules.json bulletin.enabled is false (switch it off if cbp.gov refuses)."""
    from .rules import load_rules
    raw = load_rules().raw
    cross_on = bool(raw.get("cross", {}).get("enabled", False))
    bulletin_on = bool(raw.get("bulletin", {}).get("enabled", True))
    gdelt_on = bool(raw.get("gdelt", {}).get("enabled", True))
    ids_on = bool(raw.get("itc_ids", {}).get("enabled", False))
    return [(sid, f) for sid, f in ALL_ADAPTERS
            if (sid != cross.SOURCE_ID or cross_on) and (sid != bulletin.SOURCE_ID or bulletin_on)
            and (sid != gdelt.SOURCE_ID or gdelt_on) and (sid != itc_ids.SOURCE_ID or ids_on)]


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
            known_of = lambda ids: set(json.loads(api_post("/api/collector/known", {"item_ids": ids})).get("known", [])) if ids else set()
            items = fetch(get, known=known_of) if "known" in inspect.signature(fetch).parameters else fetch(get)
            ids = [it.item_id for it in items]
            known = known_of(ids)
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
