import io
import json
from zipfile import ZipFile
import pytest
from openpyxl import Workbook
from agenteval import xlsx, worker, supplement, cli_judge, judge
from agenteval.store import Store


def example(edit=None):
    wb = Workbook()
    s = wb.active
    s.title = "报价"
    s.append(["品名", "数量", "单价"])
    s.append(["桌子\n第二行", 2, 120])
    wb.create_sheet("总计")["B4"] = 240
    if edit:
        edit(wb)
    raw = io.BytesIO()
    wb.save(raw)
    return raw.getvalue()


def test_coordinates():
    x = xlsx.inspect(example())
    assert (
        x.cells["报价", "B2"][1] * x.cells["报价", "C2"][1]
        == x.cells["总计", "B4"][1]
        == 240
    )
    assert x.summary()["chars"] == len(x.text()) and len(x.plain().splitlines()) == 7
    assert json.loads(x.plain().splitlines()[-1]) == ["总计", "B4", "number", 240]
    v = cli_judge.decode(
        json.dumps(
            dict(
                criterion_id="x",
                decision="PASS",
                basis="evidence",
                reason="核对",
                refs=["0:7"],
            )
        ),
        "x",
        {"a.xlsx": x.plain()},
        judge.unique,
    )
    assert json.loads(v["evidence"][0]["quote"])[:2] == ["总计", "B4"]


def test_formulas():
    x = xlsx.inspect(
        example(lambda b: b["总计"].__setitem__("C4", "='报价'!B2*'报价'!C2"))
    )
    assert x.cells["总计", "C4"] == ("formula", "='报价'!B2*'报价'!C2")
    assert "formula" in x.flags
    with pytest.raises(ValueError):
        x.plain()


@pytest.mark.parametrize(
    "edit",
    [
        lambda b: setattr(b["总计"], "sheet_state", "hidden"),
        lambda b: setattr(b["总计"].row_dimensions[4], "hidden", True),
        lambda b: setattr(b["总计"]["B4"], "hyperlink", "https://example.invalid"),
        lambda b: b["总计"].merge_cells("A7:C7"),
        lambda b: b["总计"].__setitem__("D10", "#REF!"),
        lambda b: b["总计"].__setitem__("A50001", 42),
    ],
)
def test_hold_unsupported(edit):
    with pytest.raises(ValueError):
        supplement.extract("sample.xlsx", example(edit))


@pytest.mark.parametrize("name", ["xl/vbaProject.bin", "../extra.xml", "xl/evil.xml"])
def test_invalid_parts(name):
    buf = io.BytesIO(example())
    with ZipFile(buf, "a") as z:
        z.writestr(name, b'<!DOCTYPE xml [<!ENTITY x "abc">]><a>&x;</a>')
    with pytest.raises(ValueError):
        xlsx.inspect(buf.getvalue())


def test_recovery(tmp_path):
    db = Store(tmp_path)
    db.submit("offline", ["T"], ["codex"], "live1")
    r = db.claim()
    rid = r["id"]
    root = db.workspace(rid)
    root.mkdir(parents=True)
    file = root / "result.xlsx"
    db.finish(r, dict(state="succeeded"), {"final.txt": "附件"}, [file.name])
    worker.step(db)
    old = db.sheet(rid)
    file.write_bytes(example(lambda b: b["总计"].__setitem__("C4", "=100")))
    with pytest.raises(ValueError):
        supplement.reserve(db, rid, "local")
    assert db.unreadable(rid) and len(db.versions(rid)) == 1
    file.write_bytes(example())
    worker.grade(db, supplement.reserve(db, rid, "local"))
    assert db.receipt(rid)[file.name]["method"] == xlsx.VERSION
    assert "B4" in db.docs(rid)[file.name] and file.name not in db.docs(rid, old["id"])
    assert db.sheet(rid)["summary"]["done"] == 0
