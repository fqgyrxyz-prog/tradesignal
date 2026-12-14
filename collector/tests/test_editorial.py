import json

from tradesignal import editorial


def test_exchange(tmp_path):
    (tmp_path / "outbox").mkdir()
    (tmp_path / "outbox" / "20261214T1000Z.json").write_text(json.dumps({
        "fr": [{"document_number": "2026-1", "title_zh": "标题", "abstract_zh": "摘要", "extra": 1}],
        "items": [{"item_id": "a", "title_zh": "T"}, {"item_id": "b"}]}), encoding="utf-8")
    (tmp_path / "outbox" / "bad.json").write_text("{not json", encoding="utf-8")
    posted = []

    def post(path, body):
        posted.append((path, body))
        return json.dumps({"ok": True, "written": 2}).encode()

    res = editorial.run(str(tmp_path), "", "", api_get=lambda p: json.dumps({"fr": [{"x": 1}], "items": []}).encode(), post=post)
    assert posted == [("/api/editor/update", {"fr": [{"document_number": "2026-1", "title_zh": "标题", "abstract_zh": "摘要"}],
                                              "items": [{"item_id": "a", "title_zh": "T", "abstract_zh": None}]})]
    assert res["applied_files"] == ["20261214T1000Z.json"] and res["rejected_files"][0]["file"] == "bad.json"
    assert not (tmp_path / "outbox" / "20261214T1000Z.json").exists() and (tmp_path / "outbox" / "bad.json").exists()
    assert json.loads((tmp_path / "queue.json").read_text(encoding="utf-8"))["fr"] == [{"x": 1}]
