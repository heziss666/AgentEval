"""Stage-one tests are local only. Do not require model credentials or a paid run."""

from scripts import five_run as run, five_main as f, report_five as report
import pytest
import json


def examples():
    return {
        f"s{i}{label}": {"uid": u, "expected": label}
        for i, u in enumerate(f.REFS)
        for label in ("PASS", "FAIL")
    }


def test_fixed_round_order_and_counterbalance():
    cases = examples()
    a, b = [run.schedule(cases, n) for n in (1, 2)]
    assert len(a) == len(b) == 10
    assert set(a) == set(b) == set(cases)
    assert len({cases[k]["uid"] for k in a[:5]}) == 5
    assert set(a[:5]) == set(b[5:])
    assert set(a[5:]) == set(b[:5])


def test_always_passing_and_abstentions():
    cases = examples()
    pred = {k: "PASS" for k in cases}
    t = report.tally(cases, pred)
    assert (t["correct"], t["both"], t["fp"], t["fn"]) == (5, 0, 5, 0)
    pred = {k: v["expected"] for k, v in cases.items()}
    pred["s0PASS"] = "REVIEW"
    t = report.tally(cases, pred)
    assert (t["correct"], t["both"], t["pending"], t["fn"]) == (9, 4, 1, 0)


def test_scope_does_not_relabel_or_count_partial_pairs_as_correct():
    cases = examples()
    first = {k: {"decision": v["expected"]} for k, v in cases.items()}
    second = dict(first)
    for k, c in cases.items():
        if c["uid"] in ("B09", "B29", "B01") and c["expected"] == "FAIL":
            second[k] = {"decision": "PASS"}
    source = dict(cases=cases, models={"example": {"raw": [first, second]}})
    snapshot = json.dumps(source)
    rows = [s["models"]["example"] for s in report.sensitivity(source)]
    assert [(r["correct"], r["total"], r["both_rounds"], r["pairs"]) for r in rows] == [
        (17, 20, 2, 5),
        (14, 16, 2, 4),
        (11, 12, 2, 3),
    ]
    assert json.dumps(source) == snapshot
    cases.pop("s0PASS")
    with pytest.raises(ValueError, match="配对"):
        report.sensitivity(source)


def test_hidden_labels_and_all_lines():
    req = dict(
        task={"prompt": "question"},
        group={"question": "group"},
        item={"id": "x", "text": "condition"},
        docs={"name.txt": "one\n\ntwo", "book": "three"},
    )
    p = f.payload(req)
    assert list(p) == ["question", "submissions", "group", "criterion", "criterion_id"]
    assert p["submissions"] == {
        "file-0": "0:1|one\n0:2|\n0:3|two",
        "file-1": "1:1|three",
    }
    v = {
        "model": "x",
        "messages": [
            {"role": "system", "content": "system"},
            {"role": "user", "content": json.dumps(dict(p, expected="PASS"))},
        ],
    }
    guard = run.VerifyClient(
        None,
        dict(request=req, user=f.digest(json.dumps(p))),
        dict(endpoint="https://local", model="x"),
    )
    with pytest.raises(ValueError, match="冻结版"):
        guard.post("https://local/chat/completions", json=v)


def test_changed_line_and_preservation():
    ex = {"one": "a\r\nb", "two": "e\n"}
    y = f.carried(ex, {(0, 1): "c"})
    assert y == {"one": "c\r\nb", "two": "e\n"}
    assert ex["one"] == "a\r\nb"
    assert f.delta(ex, y) == {"0": [1]}


def test_kimi_write_and_cache_are_not_double_counted():
    r = report.account(
        dict(created="2026-12-26T12:00:00+00:00", status=200),
        json.dumps(
            dict(
                usage=dict(
                    prompt_tokens=50000,
                    cached_tokens=30000,
                    completion_tokens=1000,
                    prompt_tokens_details=dict(cache_write_tokens=20000),
                )
            )
        ),
        "kimi",
    )
    assert r["estimated"] == pytest.approx((20000 * 13 + 30000 * 1.3 + 1000 * 68) / 1e6)
