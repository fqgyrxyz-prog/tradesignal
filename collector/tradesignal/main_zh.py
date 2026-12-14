"""Chinese layer pass: fetch records without a current Chinese title, translate, write back.

Runs after the collectors in every scheduled run, a bounded batch at a time, so the backlog is
worked off over a few runs and new records are usually done in the run that found them.
"""
from __future__ import annotations

import json
import time

from . import translate, zh
from .main_fr import _request

BATCH, TIME_BUDGET_S = 250, 1080     # about 1.6 s per record: a full re-translation fits one run


def run(api_base: str, token: str, *, api_get=None, post=None) -> dict:
    api_get = api_get or (lambda path: _request(api_base + path, token=token))
    post = post or (lambda path, body: _request(api_base + path, token=token, body=body))
    work = json.loads(api_get(f"/api/collector/zh-work?version={zh.ZH_VERSION}&limit={BATCH}"))
    started = time.monotonic()
    fr_out, item_out = [], []
    for doc in work.get("fr", []):
        if time.monotonic() - started > TIME_BUDGET_S:
            break
        u = zh.for_fr(doc)
        if u:
            fr_out.append(u)
    for row in work.get("items", []):
        if time.monotonic() - started > TIME_BUDGET_S:
            break
        u = zh.for_item(row)
        if u:
            item_out.append(u)
    if fr_out or item_out:
        post("/api/collector/zh-update", {"fr": fr_out, "items": item_out})
    return {"work_fr": len(work.get("fr", [])), "work_items": len(work.get("items", [])),
            "done_fr": len(fr_out), "done_items": len(item_out),
            "failed": sum(1 for u in fr_out + item_out if u["zh_method"] == "failed"),
            "mt_available": translate.available(), "mt_error": translate.load_error(),
            "seconds": round(time.monotonic() - started, 1),
            "kept_english": zh.FAILURES[:25]}
