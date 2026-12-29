import io
from zipfile import ZipFile
from openpyxl import Workbook
import pytest
from agenteval import benchmark, scoring, triple
from agenteval.store import Store


def test_progress_read_retries_busy_file_without_hiding_errors(tmp_path, monkeypatch):
    path = tmp_path / "progress.json"
    assert triple.read(path) == {}
    triple.write(path, {"rows": {"first": "PASS"}})
    read_text = type(path).read_text
    waits = []
    monkeypatch.setattr(triple.time, "sleep", waits.append)

    def busy(self, *args, **kwargs):
        if len(waits) < 2:
            raise PermissionError
        return read_text(self, *args, **kwargs)

    monkeypatch.setattr(type(path), "read_text", busy)
    assert triple.read(path) == {"rows": {"first": "PASS"}}
    assert waits == [0.01, 0.02]
    monkeypatch.setattr(triple.time, "sleep", lambda _: None)
    waits.clear()
    with pytest.raises(PermissionError):
        triple.read(path)


def test_equal_inputs_and_private_rubric(tmp_path):
    tasks = benchmark.catalog()
    assert sum(len(scoring.criteria(tasks[k])) for k in "CHPALNEW") == 255
    assert len({(v["split"], v["task_id"]) for v in tasks.values()}) == 17
    assert (
        tasks["S"]["task_id"] == tasks["E"]["task_id"]
        and tasks["S"]["input_hash"] != tasks["E"]["input_hash"]
    )
    for k in "CHPALNEW":
        x = tasks[k]
        # Test copies without needing the supplemental download cache.
        assert x["split"] == "main"
        for i in range(2):
            stage = tmp_path / k / str(i)
            benchmark.stage(x, stage)
            assert set(p.name for p in stage.iterdir()) == {"TASK.md", *x["files"]}
            assert (stage / "TASK.md").read_text("utf8") == x["prompt"]
            assert all(
                (stage / f).read_bytes() == benchmark.material(f) for f in x["files"]
            )


def test_judges_independent_resume_and_freeze(tmp_path, monkeypatch):
    db = Store(tmp_path)
    eid = db.submit("test", ["A"], ["dsh"], "test1", "import")
    r = db.runs(eid)[0]
    db.ingest(r["id"], {"final.txt": "evidence"})
    base = triple.folder(db, eid)
    base.mkdir(parents=True)
    r = db.run(r["id"])
    task, m = triple.freeze(db, r, base)
    assert m["triple_protocol"] == triple.line_api.TRIPLE_PROTOCOL
    seen = []

    def request(model, cfg, s, client):
        assert cfg["triple_protocol"] == triple.line_api.TRIPLE_PROTOCOL
        req = s["request"]
        seen.append((model, req["item"]["id"]))
        if req["item"]["id"] != "A.01.01":
            # The first real criterion must be persisted before parallel calls.
            saved = triple.read(base / r["id"] / (model + ".json"))
            assert "A.01.01" in saved["rows"]
        assert req["docs"] == {"final.txt": "evidence"}
        return dict(
            decision={"deepseek": "PASS", "kimi": "FAIL", "qwen": "REVIEW"}[model]
        )

    monkeypatch.setattr(triple.api, "request", request)
    monkeypatch.setattr(
        triple.api, "config", lambda model: dict(ready=True, model=model)
    )
    for model, expected in zip(triple.MODELS, [100, 0, None], strict=True):
        path = base / r["id"] / (model + ".json")
        for _ in range(2):
            data = triple.evaluate(
                model, task, m, path, None, triple.Pace(0), workers=3
            )
            assert data["summary"]["score"] == expected
        assert len(data["rows"]) == 27
    assert len(seen) == len(set(seen)) == 81
    data["rows"]["A.01.01"] = {"decision": "ERROR"}
    triple.write(path, data)
    fixed = triple.evaluate("qwen", task, m, path, None, triple.Pace(0))
    assert len(seen) == 82 and fixed["history"]["A.01.01"] == [{"decision": "ERROR"}]
    m["docs"]["final.txt"] = "changed"
    triple.write(path.parent / "manifest.json", m)
    with pytest.raises(ValueError, match="冻结材料"):
        triple.freeze(db, r, base)


def test_static_extraction():
    raw = io.BytesIO()
    wb = Workbook()
    wb.active["A1"] = 8
    wb.active["B1"] = "=A1*2"
    wb.create_sheet("detail")["C7"] = "note"
    wb.save(raw)
    text, info = triple.workbook(raw.getvalue())
    assert info["cached_formulas"] == 0 and "formula" in info["flags"]
    assert '"B1":{"formula":"=A1*2"}' in text and '"C7":"note"' in text
    doc = io.BytesIO()
    with ZipFile(doc, "w") as z:
        z.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:p><w:r><w:t>ok</w:t></w:r></w:p></w:document>',
        )
    assert triple.docx_text(doc.getvalue()) == "ok"


def test_missing_attachment_blocks_all_models(tmp_path, monkeypatch):
    db = Store(tmp_path)
    eid = db.submit("test", ["A"], ["dsh"], "test2", "live")
    r = db.claim()
    db.workspace(r["id"]).mkdir(parents=True)
    db.finish(
        r,
        dict(state="succeeded", trace_status="off"),
        {"final.txt": "answer"},
        ["missing.xlsx"],
    )
    monkeypatch.setattr(
        triple.api, "request", lambda *a: pytest.fail("incomplete evidence")
    )
    triple.run(db, eid)
    for k in triple.MODELS:
        assert r["id"] in triple.read(triple.folder(db, eid) / (k + ".json"))["blocked"]


def test_revision_log_separates_obsolete_and_inserted_text_and_rows():
    raw = io.BytesIO()
    xml = """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
    <w:body><w:p><w:del><w:r><w:delText>weekly</w:delText></w:r></w:del>
    <w:ins><w:r><w:t>daily</w:t></w:r></w:ins></w:p>
    <w:tbl><w:tr><w:trPr><w:ins/></w:trPr><w:tc><w:p><w:r><w:t>Tier A</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
    </w:body></w:document>"""
    with ZipFile(raw, "w") as z:
        z.writestr("word/document.xml", xml)
    plain = triple.docx_text(raw.getvalue())
    assert plain == "daily\nTier A"
    changes = []
    revised = triple.docx_text(raw.getvalue(), changes=changes)
    assert revised.startswith(plain + "\nTracked revision log")
    assert [v["change"] for v in changes] == ["deleted", "inserted", "inserted-row"]
    assert changes[0]["text"] == "weekly"
    assert changes[2]["cells"] == ["Tier A"]


def test_template_style_cells_preserve_zero_formula_and_explicit_value():
    from agenteval.template_text import sparse_view

    path = "xl/worksheets/sheet1.xml"
    raw = io.BytesIO()
    prefix = b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><row r="1">'
    empty = (
        b'<c r="A1" s="2" t="n"></c><c r="B1" s="3" t="n"/>'
        b'<c r="C1" s="1"></c><c r="D1" s="2"/>'
    )
    values = (
        b'<c r="E1" s="1" t="n"><v>0</v></c><c r="F1" s="2"><v/></c>'
        b'<c r="G1" s="2"><f>E1</f></c><c r="H1" s="1" t="s"></c>'
        b'</row></worksheet>'
    )
    with ZipFile(raw, "w") as z:
        z.writestr(path, prefix + empty + values)
    slim, removed = sparse_view(raw.getvalue())
    assert removed == 4
    with ZipFile(io.BytesIO(slim)) as z:
        assert z.read(path) == prefix + values


def test_repeated_template_text_is_lossless_and_never_groups_changed_rows():
    from agenteval.template_text import compact
    import json

    lines = [
        json.dumps(
            {"D" + str(i): dict(formula=f"=A{i}+B{i}", cache=4 if i == 6 else 0)},
            separators=(",", ":"),
        )
        for i in range(1, 12)
    ]
    result = compact("\n".join(lines)).splitlines()
    assert len(result) == 3 and result[1] == lines[5]
    assert "Rows 1-5" in result[0] and "Rows 7-11" in result[2]
    assert result[0].split(": ", 1)[1].replace("{row}", "4") == lines[3]


def test_sparse_review_requires_unchanged_original_controls():
    from agenteval.template_text import sparse_view

    stream = io.BytesIO()
    with ZipFile(stream, "w") as z:
        z.writestr("xl/activeX/activeX1.bin", b"changed")
    with pytest.raises(ValueError, match="控件与模板不一致"):
        sparse_view(stream.getvalue())


def test_positional_text_preserves_blank_columns_and_formula_caches():
    from agenteval.template_text import rows_view

    text = rows_view(
        'header\nSheet "S"\n{"A5":"first","C5":{"formula":"=1+2","cache":3},"D5":{"formula":"=C5"}}'
    )
    assert text.endswith('[5,"first",null,["=1+2",3],["=C5"]]')
