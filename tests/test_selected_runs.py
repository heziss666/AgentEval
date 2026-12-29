import pytest
from agenteval import triple
from agenteval.store import Store


def test_preview_and_targeted_resume(tmp_path, monkeypatch):
    db = Store(tmp_path)
    eid = db.submit("selected", ["A", "W"], ["dsh"], "trial", "import")
    first, second = db.runs(eid)
    db.ingest(first["id"], {"final.txt": "A"})
    db.ingest(second["id"], {"final.txt": "W"})
    base = triple.folder(db, eid)
    assert not base.exists()
    with pytest.raises(ValueError):
        triple.preview(db, eid, [])
    with pytest.raises(ValueError):
        triple.preview(db, eid, ["nonexistent"])
    with pytest.raises(ValueError):
        triple.preview(db, eid, [first["id"]] * 2)
    assert [x["models"]["kimi"]["unrequested"] for x in triple.preview(db, eid)] == [
        27,
        31,
    ]
    assert not base.exists()
    calls = []

    def request(model, cfg, s, client):
        assert s["request"]["docs"] == {"final.txt": "W"}
        calls.append((model, s["request"]["item"]["id"]))
        return {"decision": "FAIL"}

    monkeypatch.setattr(triple.api, "request", request)
    monkeypatch.setattr(
        triple.api, "config", lambda model: dict(ready=True, model=model)
    )
    monkeypatch.setattr(triple.Pace, "wait", lambda self: True)
    selected = [second["id"]]
    triple.run(db, eid, selected)
    triple.run(db, eid, selected)
    assert len(calls) == len(set(calls)) == 93
    assert not (base / first["id"]).exists()
    check = triple.preview(db, eid, selected)
    assert len(check) == 1 and check[0]["frozen"]
    assert all(not any(row.values()) for row in check[0]["models"].values())
    # In-flight status cannot silently trigger another paid request.
    target = base / second["id"] / "kimi.json"
    old = triple.read(target)
    key = next(iter(old["rows"]))
    old["current"] = [key]
    del old["rows"][key]
    triple.write(target, old)
    triple.run_model(db, eid, "kimi", selected)
    assert len(calls) == 93
    assert second["id"] in triple.read(base / "kimi.json")["blocked"]
