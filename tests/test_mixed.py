from agenteval.store import Store
from agenteval import worker
import pytest


def test_live_with_import_cannot_silently_launch_both(tmp_path):
    db = Store(tmp_path)
    e = db.submit(
        "partial", ["B"], ["codex", "dsh"], token="x", mode="mixed", import_agent="dsh"
    )
    c, d = db.runs(e)
    assert c["mode"] == "live" and c["state"] == "queued"
    assert d["mode"] == "import" and d["state"] == "awaiting"
    assert db.claim()["id"] == c["id"]
    assert db.claim() is None
    db.ingest(d["id"], {"final.txt": "answer"})
    worker.step(db)
    assert db.sheet(d["id"])["summary"]["done"] == 0
    with pytest.raises(ValueError):
        db.submit("bad", ["B"], ["codex", "dsh"], token="y", mode="mixed")


def test_recovery_no_silent_restart(tmp_path):
    db = Store(tmp_path)
    eid = db.submit("pilot", ["G"], ["dsh"], token="recover")
    r = db.claim()
    with db.tx() as c:
        c.execute(
            "update run set owner=?,heartbeat=? where id=?", (99999999, 1, r["id"])
        )
    db.recover()
    assert db.runs(eid)[0]["state"] == "interrupted"
    assert not db.claim()
