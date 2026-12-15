import json

from tradesignal import editorial


def test_exchange(tmp_path):
    wt, box = tmp_path / "wt", tmp_path / "outbox"
    box.mkdir()
    (box / "20261214T1000Z.json").write_text(json.dumps({
        "fr": [{"document_number": "2026-1", "title_zh": "标题", "abstract_zh": "摘要", "extra": 1}],
        "items": [{"item_id": "a", "title_zh": "T"}, {"item_id": "b"}]}), encoding="utf-8")
    (box / "bad.json").write_text("{not json", encoding="utf-8")
    posted = []

    def post(path, body):
        posted.append((path, body))
        return json.dumps({"ok": True, "written": 2}).encode()

    get = lambda p: json.dumps({"fr": [{"x": 1}], "items": []}).encode()
    res = editorial.run(str(wt), "", "", str(box), api_get=get, post=post)
    assert posted == [("/api/editor/update", {"fr": [{"document_number": "2026-1", "title_zh": "标题", "abstract_zh": "摘要"}],
                                              "items": [{"item_id": "a", "title_zh": "T", "abstract_zh": None}]})]
    assert res["applied_files"] == ["20261214T1000Z.json"] and res["rejected_files"][0]["file"] == "bad.json"
    assert json.loads((wt / "applied.json").read_text(encoding="utf-8")) == ["20261214T1000Z.json"]
    assert json.loads((wt / "queue.json").read_text(encoding="utf-8"))["fr"] == [{"x": 1}]
    assert "fr" in json.loads((wt / "health.json").read_text(encoding="utf-8"))   # same fake GET answers the health call
    # second run: the applied file is not sent again
    res2 = editorial.run(str(wt), "", "", str(box), api_get=get, post=post)
    assert len(posted) == 1 and res2["applied_files"] == []
