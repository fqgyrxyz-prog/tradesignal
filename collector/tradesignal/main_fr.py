"""Main track, Federal Register part (runs on GitHub Actions every 30 minutes).

1. Ask the Worker for work: trade-relevant documents whose PDF has not been read, and documents
   that left public inspection (status missing_check).
2. For each: read the PDF header (case numbers, proceeding/phase, applicable date) and/or look the
   document up in the FR documents API to decide published / withdrawn.
3. Send the findings back. Raw facts only; no AI involved.

Environment: TS_API_BASE (e.g. https://tradesignal.example.workers.dev), INGEST_TOKEN.
Usage: python -m tradesignal.main_fr [--dry-run]
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Callable

from .entities import detect_stage
from .fr_pdf import MAX_PDF_BYTES, ON_PUBLICATION, parse_notice_text, pdf_to_text
from .fr_pi import FR_DOCUMENT_URL, resolve_missing
from .rules import load_rules
from .summaries import fr_summary

USER_AGENT = "TradeSignal/0.1 (private research monitor)"
PI_PDF_FALLBACK = "https://public-inspection.federalregister.gov/{number}.pdf"
SOURCE_ID = "US-FR-DOCS"


class NotFound(Exception):
    pass


def _request(url: str, *, token: str | None = None, body: dict | None = None, timeout: int = 30,
             max_bytes: int = MAX_PDF_BYTES) -> bytes:
    headers = {"user-agent": USER_AGENT}
    data = None
    if token:
        headers["authorization"] = f"Bearer {token}"
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["content-type"] = "application/json"
    last: Exception | None = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
            with urllib.request.urlopen(req, timeout=timeout) as r:
                payload = r.read(max_bytes + 1)
                if len(payload) > max_bytes:
                    raise ValueError("response too large")
                return payload
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise NotFound(url) from e
            last = e
            if e.code not in (429, 500, 502, 503, 504):
                break
        except (urllib.error.URLError, TimeoutError) as e:
            last = e
        time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"request failed: {url}: {last}")


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parser_version_now() -> int:
    return int(load_rules().raw.get("pdf_parser_version", 1))


def process_document(doc: dict, get: Callable[[str], bytes], today: str) -> dict:
    """Return one update dict for the Worker. Never raises for a single bad document."""
    number = doc["document_number"]
    upd: dict = {"document_number": number}
    published: dict | None = None

    # A. Where did it go after leaving public inspection?
    if doc.get("status") == "missing_check":
        try:
            published = json.loads(get(FR_DOCUMENT_URL.format(number=number)))
        except NotFound:
            published = None
        except Exception as e:  # network trouble: try again next run
            upd["pdf_error"] = f"resolve: {e}"[:300]
            return upd
        status = resolve_missing(published, doc.get("scheduled_pub_date"), today)
        upd["resolve_checked_at"] = now_iso()
        if status != "missing_check":
            upd["status"] = status
            upd["note"] = "FR documents API" if status == "published" else "not published within grace period"
        if published:
            upd["published_at"] = published.get("publication_date")
            upd["published_url"] = published.get("html_url")
            upd["published_title"] = published.get("title")
            if doc.get("effective_on") == ON_PUBLICATION and published.get("publication_date"):
                upd["effective_on"] = published["publication_date"]

    # B. Read the PDF header (again, whenever the parser version has moved on).
    parser_version = parser_version_now()
    if not doc.get("pdf_checked_at") or (doc.get("pdf_parser_version") or 0) < parser_version:
        urls = [doc.get("pi_pdf_url") or PI_PDF_FALLBACK.format(number=number)]
        if published and published.get("pdf_url"):
            urls.append(published["pdf_url"])
        for url in urls:
            try:
                facts = parse_notice_text(pdf_to_text(get(url)))
            except NotFound:
                upd["pdf_error"] = f"404: {url}"[:300]
                continue
            except Exception as e:
                upd["pdf_error"] = f"{type(e).__name__}: {e}"[:300]
                break  # transient or parse problem: leave pdf_checked_at empty, retry next run
            effective = facts.effective_on
            if effective == ON_PUBLICATION and upd.get("published_at"):
                effective = upd["published_at"]
            upd.update({
                "pdf_parsed": True,                 # tells the Worker to overwrite PDF-derived fields
                "pdf_parser_version": parser_version,
                "stage_detail": facts.stage_detail,
                "case_numbers": facts.case_numbers or None,
                "countries": facts.countries or None,
                "products": facts.products or None,
                "effective_on": effective,
                "abstract_en": facts.abstract,
                "pdf_checked_at": now_iso(),
            })
            upd.pop("pdf_error", None)
            break

    # C. A published title is the next best source for the stage.
    if not upd.get("stage_detail") and published and published.get("title"):
        st = detect_stage(published["title"])
        joined = ":".join(x for x in (st["proceeding"], st["phase"]) if x)
        if joined:
            upd["stage_detail"] = joined

    # D. Three-language template summary from the merged facts.
    if len(upd) > 1:
        merged = {**{k: _json_list(doc.get(k)) for k in ("agencies", "case_numbers", "countries", "products")},
                  "subject": doc.get("subject") or doc.get("title"), "stage": doc.get("stage"),
                  "stage_detail": doc.get("stage_detail"), "effective_on": doc.get("effective_on"),
                  "published_at": doc.get("published_at")}
        for k, v in upd.items():
            if k in merged and v is not None:
                merged[k] = v
        upd.update(fr_summary(merged))
    return upd


def _json_list(v) -> list:
    if isinstance(v, list):
        return v
    if isinstance(v, str) and v.startswith("["):
        try:
            return json.loads(v)
        except ValueError:
            return []
    return []


def run(api_base: str, token: str, *, dry_run: bool = False, get: Callable[[str], bytes] | None = None,
        api_get: Callable[[str], bytes] | None = None, post: Callable[[str, dict], bytes] | None = None,
        pause: float = 1.0) -> dict:
    get = get or (lambda url: _request(url))
    api_get = api_get or (lambda path: _request(api_base + path, token=token))
    post = post or (lambda path, body: _request(api_base + path, token=token, body=body))
    started = now_iso()
    today = started[:10]
    work = json.loads(api_get(f"/api/collector/fr-work?limit=40&parser={parser_version_now()}"))["results"]
    updates, errors = [], 0
    for doc in work:
        upd = process_document(doc, get, today)
        errors += 1 if upd.get("pdf_error") else 0
        updates.append(upd)
        time.sleep(pause)
    run_rec = {"run_id": f"main-fr-{started}", "track": "main", "source_id": SOURCE_ID, "started_at": started,
               "finished_at": now_iso(), "read_count": len(work),
               "changed_count": sum(1 for u in updates if len(u) > 1), "error_type": None}
    if errors and errors == len(work):
        run_rec["error_type"], run_rec["error_detail"] = "all_documents_failed", updates[0].get("pdf_error")
    summary = {"work": len(work), "updated": run_rec["changed_count"], "errors": errors}
    if dry_run:
        print(json.dumps({"summary": summary, "updates": updates}, ensure_ascii=False, indent=1))
        return summary
    for i in range(0, max(len(updates), 1), 50):
        post("/api/collector/fr-update", {"updates": updates[i:i + 50], "runs": [run_rec] if i == 0 else []})
    return summary


def main() -> int:
    base, token = os.environ.get("TS_API_BASE", "").rstrip("/"), os.environ.get("INGEST_TOKEN", "")
    if not base or not token:
        print("TS_API_BASE / INGEST_TOKEN not set - nothing to do.")
        return 0
    summary = run(base, token, dry_run="--dry-run" in sys.argv)
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
