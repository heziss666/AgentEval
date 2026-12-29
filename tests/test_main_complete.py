from copy import deepcopy
import hashlib
import json

import pytest

from scripts import main_complete as mc


def test_prompt_audit_rejects_missing_file_or_changed_instruction():
    task = dict(
        prompt="题面",
        groups=[dict(question=key, items=[dict(id=key, text=key)]) for key in "AB"],
    )
    docs = {"first": "正文" * 100, "second": "证据"}
    rows = {}
    for g in task["groups"]:
        item = g["items"][0]
        body = mc.cli_judge.line_payload(
            task, g, item, docs, indexed=True, files_first=True
        )
        hashed = hashlib.sha256(
            json.dumps(body, ensure_ascii=False).encode()
        ).hexdigest()
        rows[item["id"]] = dict(request_hashes=[dict(user=hashed, system="one")])
    audit = mc.prefix_check(task, docs, rows)
    assert audit["verified"] == 2
    assert audit["v2_common_chars"] > audit["v1_common_chars"] + 200
    with pytest.raises(ValueError):
        mc.prefix_check(task, {"first": docs["first"]}, rows)
    rows["A"]["request_hashes"][0]["system"] = "changed"
    with pytest.raises(ValueError):
        mc.prefix_check(task, docs, rows)


def sample():
    items = [{"id": key} for key in mc.supplement.EXPECTED["Ec"]]
    task = {"groups": [{"id": "E02", "weight": 2, "items": items}]}
    record = dict(
        state="succeeded",
        agent="codex",
        task="E",
        attempt=1,
        rows={items[0]["id"]: {"decision": "ERROR"}},
    )
    extra = dict(
        rows={items[0]["id"]: dict(decision="PASS", citation_issues={"越界": 1})},
        config={"triple_protocol": mc.V2},
    )
    return record, task, extra


def test_only_errors_get_qwen_supplement():
    record, task, extra = sample()
    snapshot = deepcopy(record)
    combined = mc.resolve(record, "qwen", task, extra)
    assert record == snapshot
    assert combined["summary"]["score"] == 100
    assert combined["warning_ids"] == ["E.02.02"]
    assert combined["overrides"]["E.02.02"]["original"] == {"decision": "ERROR"}
    assert "1 项 v2" in mc.label(combined)
    for other in ["deepseek", "kimi"]:
        with pytest.raises(ValueError):
            mc.resolve(record, other, task, extra)
    record["rows"]["E.02.02"]["decision"] = "FAIL"
    with pytest.raises(ValueError):
        mc.resolve(record, "qwen", task, extra)
    assert mc.resolve(record, "kimi", task, extra)["summary"]["score"] == 0


def test_no_duplicate_unresolved_or_missing_scores():
    record, task, extra = sample()
    assert mc.index([dict(record, state="failed"), record], ["Ec"]) == {"Ec": record}
    with pytest.raises(ValueError):
        mc.index([record, record], ["Ec"])
    with pytest.raises(ValueError):
        mc.index([record], ["Ed"])
    extra["rows"]["E.02.02"]["decision"] = "REVIEW"
    with pytest.raises(ValueError):
        mc.resolve(record, "qwen", task, extra)
    with pytest.raises(ValueError):
        mc.resolve(dict(record, rows={}), "deepseek", task, extra)


def test_equal_task_weights_and_distinct_judges():
    def row(score, passed, n):
        return dict(
            summary=dict(score=score, passed=passed, n=n), warning_ids=[], agent="dsh"
        )

    result = mc.stats([row(50, 7, 9), row(0, 0, 20)], "dsh")
    assert result == dict(mean=25, passed=7, total=29, warnings=0)
