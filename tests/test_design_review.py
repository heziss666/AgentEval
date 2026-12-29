"""Validate the two independent read-only review forms, including local private data if present."""

import json
from collections import Counter

import pytest

from agenteval import clarify, design_review as review, study


@pytest.mark.parametrize("design", [True, False])
def test_export_roundtrip_rejects_incomplete_crossed_and_malformed_answers(design):
    name, choices = (
        ("design", review.LABELS) if design else ("one", ("通过", "不通过", "有歧义"))
    )
    packet = dict(
        mode="design" if design else "",
        version="expected",
        cards=[dict(id="B.01.03", variants=[dict(id=name)])],
    )
    answer = dict(variants={name: choices[2]}, reason="保留自己的理由。")
    form = dict(version="expected", index=0, answers={"B.01.03": answer})
    assert review.reviewed(form, packet) == {
        "B.01.03": dict(label=choices[2], reason=answer["reason"])
    }
    for item in [
        None,
        dict(form, version="other"),
        dict(form, index=1),
        dict(form, answers={}),
        dict(form, answers=None),
        dict(form, answers={"B.01.03": dict(answer, reason="   ")}),
        dict(
            form,
            answers={
                "B.01.03": dict(
                    answer, variants={name: "通过" if design else "难以确定"}
                )
            },
        ),
    ]:
        with pytest.raises(ValueError):
            review.reviewed(item, packet)


def test_two_routes_and_distinct_material():
    head, _ = study.reader_navigation("")
    assert "?audit=design" in head and "?audit=review" in head
    records = dict(
        files=["供应商表"],
        excerpt=[
            dict(
                lines=[["0.5", "一"], ["0.12", "二"], ["0.5", "一"]], zh="不传核查意见"
            )
        ],
    )
    assert review.evidence(records) == "文件 0 · 供应商表\n第 5 行　一\n第 12 行　二"
    records["excerpt"][0]["lines"].append(["0.5", "另一行"])
    with pytest.raises(ValueError):
        review.evidence(records)


@pytest.mark.skipif(
    not (study.CACHE / "combined-audit.json").is_file(), reason="需要本地归档"
)
def test_real_design_packet_is_independent_and_blinded():
    audit = study.current_audit()
    data = review.pending()
    prior = clarify.pending()
    assert (
        prior["version"]
        == "d8e3a919fcbbd7bfebe216de43e986a790c3f4f79e3e4f175e1e43b355760f54"
    )
    assert data["version"] != prior["version"]
    cards = data["cards"]
    selected = [c["id"] for c in cards]
    assert selected == review.selection(audit["criteria"])
    assert len(set(selected)) == len(cards) == 22
    assert Counter(audit["criteria"][k]["status"] for k in selected) == {
        "待澄清": 10,
        "具体建议": 8,
        "暂无建议": 4,
    }
    assert Counter(
        audit["criteria"][k]["risk"]["category"]
        for k in selected
        if audit["criteria"][k]["status"] == "具体建议"
    ) == dict.fromkeys(review.SAMPLE, 2)
    for c in cards:
        assert (
            c["excerpts"]
            and c["taskCN"]
            and c["taskEN"]
            and c["boundary"]
            and c["size"]
            and c["weight"]
        )
        assert c["en"] == audit["criteria"][c["id"]]["item"]
        assert any(x["raw"] for x in c["excerpts"])
        assert all(x["zh"] for x in c["excerpts"])
    for shared in prior["cards"]:
        other = next(c for c in cards if c["id"] == shared["id"])
        assert (
            shared["excerpts"] == other["excerpts"]
            and shared["boundary"] != other["boundary"]
        )
    display = review.reader_packet(data)
    assert display["version"] == data["version"]
    assert list(display["guides"]) == selected
    assert all(
        set(guide) == {"question", "facts", "compare"} and all(guide.values())
        for guide in display["guides"].values()
    )
    assert "机构" in display["guides"]["G.10.02"]["question"]
    assert "事发地" in display["guides"]["D.02.01"]["question"]
    other_form = review.reader_packet(prior)
    assert "resume" not in other_form and "guides" not in other_form
    for packet in (other_form, display):
        corrected = next(c for c in packet["cards"] if c["id"] == "D.02.01")[
            "excerpts"
        ][1]
        assert "没有直接" in corrected["zh"] and "At 00:24:33" in corrected["raw"]
    if (study.CACHE / review._DRAFT).is_file():
        partial = display["resume"]
        assert partial["version"] == data["version"]
        assert partial["index"] == 4 and selected[partial["index"]] == "C.03.02"
        assert [
            key
            for key, v in partial["answers"].items()
            if v["variants"] and v["reason"]
        ] == selected[:4]
        assert review.saved_draft(dict(data, version="other")) is None
        with pytest.raises(ValueError):
            review.reviewed(partial, data)
    body = json.dumps(
        {k: v for k, v in display.items() if k != "resume"}, ensure_ascii=False
    )
    for forbidden in (
        '"risk"',
        '"status"',
        '"proposal"',
        '"expected"',
        '"finding"',
        '"human"',
        "待澄清",
        "具体建议",
        "暂无建议",
        "Codex",
        "DSH",
        "DeepSeek",
        "Qwen",
        "Kimi",
        "正例",
        "反例",
        "助手",
        "预设",
    ):
        assert forbidden not in body


@pytest.mark.skipif(
    not (study.CACHE / "combined-audit.json").is_file(), reason="需要本地数据"
)
def test_confirmation_is_separate_from_initial_audit_and_partial_progress():
    from agenteval import design_results as final

    if not final.ORIGINAL.exists():
        pytest.skip("需要本地人工复审答卷")
    before = study.current_audit()
    report = final.published()
    assert report == final.build()
    assert list(report["totals"].values()) == [9, 10, 3]
    assert report["counts"] == {
        "具体建议": [5, 2, 1],
        "待澄清": [3, 6, 1],
        "暂无建议": [1, 2, 1],
    }
    assert report["records"]["E.03.04"]["label"] == "存在设计问题"
    assert report["records"]["D.02.01"]["label"] == "存在设计问题"
    assert report["records"]["G.10.02"]["label"] == "难以确定"
    assert all(
        r["reason"]
        and r["check"]
        and r["evidence"]
        and r["initial"] == before["criteria"][k]["status"]
        for k, r in report["records"].items()
    )
    assert study.current_audit() == before
