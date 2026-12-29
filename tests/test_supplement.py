import json
import pytest
from agenteval import worker
from agenteval.store import Store


def blocked(tmp_path, filename="note.pdf"):
    db = Store(tmp_path)
    db.submit("real", ["I"], ["codex"], "first")
    r = db.claim()
    workspace = db.workspace(r["id"])
    workspace.mkdir(parents=True)
    (workspace / filename).write_bytes(b"sample")
    db.finish(r, dict(state="succeeded"), {"final.txt": "See attachment."}, [filename])
    worker.step(db)
    return db, r["id"]


def test_supplement_is_frozen_and_bound_to_new_versions(tmp_path, monkeypatch):
    db, rid = blocked(tmp_path)
    previous = db.sheet(rid)
    assert previous["summary"]["done"] == 0
    from agenteval import supplement

    monkeypatch.setattr(
        supplement,
        "extract",
        lambda name, raw: "Recovered 1901" if raw == b"sample" else "",
    )
    rec = supplement.reserve(db, rid, "local")
    worker.grade(db, rec)
    assert db.docs(rid, previous["id"]) == {"final.txt": "See attachment."}
    assert db.unreadable(rid, previous["id"]) and not db.unreadable(rid)
    (db.workspace(rid) / "note.pdf").write_bytes(b"changed")
    assert db.docs(rid)["note.pdf"] == "Recovered 1901"
    assert db.sheet(rid)["items"]["I.01.01"]["route"] == "Judge"
    with pytest.raises(ValueError):
        supplement.reserve(db, rid, "local")
    sid = db.regrade(rid, "local")
    worker.step(db)
    assert db.docs(rid, sid)["note.pdf"] == "Recovered 1901"
    with db.tx() as c:
        c.execute("update supplement set payload=?", (json.dumps({}),))
    with pytest.raises(ValueError):
        db.docs(rid)


@pytest.mark.parametrize("name", ["unsafe.exe", "file.pdf"])
def test_fail_closed_on_unknown_or_unreadable_attachment(tmp_path, name):
    db, rid = blocked(tmp_path, name)
    from agenteval import supplement

    with pytest.raises(ValueError):
        supplement.reserve(db, rid, "local")
    assert len(db.versions(rid)) == 1 and db.unreadable(rid)


def test_nested_deliveries_are_bounded(tmp_path):
    from agenteval import supplement

    folder = tmp_path / "deliverables"
    folder.mkdir()
    (folder / "brief.pdf").write_bytes(b"test")
    assert supplement.read_attachment(tmp_path, "deliverables/brief.pdf") == b"test"
    for path in [
        "../brief.pdf",
        "./brief.pdf",
        "deliverables//brief.pdf",
        "deliverables/../brief.pdf",
        "C:/brief.pdf",
        "/brief.pdf",
        "..\\brief.pdf",
    ]:
        with pytest.raises(ValueError):
            supplement.read_attachment(tmp_path, path)


def test_explicit_build_exclusions_are_audited(tmp_path, monkeypatch):
    from agenteval import supplement

    db, rid = blocked(tmp_path)
    root = db.workspace(rid)
    (root / "build").mkdir()
    (root / "build/preview.pdf").write_bytes(b"sample build")
    with db.tx() as c:
        c.execute(
            "update run set warnings=? where id=?",
            (json.dumps(["note.pdf", "build/preview.pdf"]), rid),
        )
    monkeypatch.setattr(supplement, "extract", lambda name, raw: "PDF body")
    for names in [["note.pdf"], ["build/other.png"]]:
        with pytest.raises(ValueError):
            supplement.reserve(db, rid, "local", names)
    a = supplement.reserve(db, rid, "local", ["build/preview.pdf"])
    worker.grade(db, a)
    assert not db.unreadable(rid)
    assert db.receipt(rid)["build/preview.pdf"]["method"] == "excluded-build"
    assert db.docs(rid) == {"note.pdf": "PDF body", "final.txt": "See attachment."}


def test_html_report_has_one_line_per_row_and_no_style_or_title(tmp_path):
    from agenteval import supplement

    db, rid = blocked(tmp_path, "review.html")
    (db.workspace(rid) / "review.html").write_bytes(
        b"<html><title>meta</title><style>css</style><table><tr><td>123</td><td>Food &amp; water<small>Brooklyn</small></td></tr>"
        b"<tr><td>456</td><td>ZIP</td></tr></table><article><p>Note<br>Watch</p></article></html>"
    )
    a = supplement.reserve(db, rid, "local")
    assert db.docs(rid, a["id"])["review.html"].splitlines() == [
        "123 | Food & water Brooklyn",
        "456 | ZIP",
        "Note",
        "Watch",
    ]
    assert db.receipt(rid)["review.html"]["method"] == "static-html-v1"


@pytest.mark.parametrize(
    "tag", ["script", "iframe", "svg", "img", "canvas", "object", "template"]
)
def test_reject_dynamic_or_nontext_html(tag):
    from agenteval import supplement

    with pytest.raises(ValueError):
        supplement.extract(
            "file.html", f"<p>Report</p><{tag}>something</{tag}>".encode()
        )
