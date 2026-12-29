"""Regression coverage for the two independent analytical units."""

import csv
from collections import Counter

import pytest

from scripts import audit_taxonomy as tax, reconcile330 as rev


def test_taxonomy_is_exclusive_and_complete():
    for tree, size, n_ids in [(tax.JUDGE, 14, 92), (tax.RUBRIC, 12, 20)]:
        leaves = [item for branch in tree.values() for item in branch]
        assert len({name for name, _, _ in leaves}) == len(leaves) == size
        ids = {key for _, _, group in leaves for key in group.split()}
        assert len(tax.entries(tree, ids)) == n_ids
        with pytest.raises(ValueError, match="重复分类"):
            tax.entries({**tree, "重复": [leaves[0]]}, ids)
        with pytest.raises(ValueError, match="范围不符"):
            tax.entries(tree, ids | {"missing"})


@pytest.fixture(scope="module")
def current():
    if not rev.REVIEW.exists() or not rev.BASE.exists():
        pytest.skip("需要本机匿名复审与初核记录")
    return rev.build()


def test_only_assistant_review_has_corrections(current):
    old = rev.build(historical=True)
    changed = set()
    for r, prior in zip(current["rows"], old["rows"], strict=True):
        assert bool(r["finding"]) == (r["grade"] in "!>~:-")
        if "previousFinding" in r:
            changed.add(r["id"])
            assert r["grade"] == "+" and r["hit"] and "human" not in r
        for k, v in prior.items():
            assert r.get("previousFinding", {}).get(k, r[k]) == v
    assert changed == {"03Ok", "23Oq", "39Oq"}
    assert current["cases"] == old["cases"]
    for k, g in current["criteria"].items():
        assert {key: value for key, value in g.items() if key != "risk"} == old[
            "criteria"
        ][k]
        assert bool(g["risk"]) == (g["status"] != "暂无建议")
    rows = current["rows"]
    assert Counter(r["grade"] for r in rows) == {
        "+": 216,
        "!": 29,
        ">": 22,
        "~": 10,
        ":": 13,
        "-": 18,
        "=": 19,
        "?": 3,
    }
    assert Counter(r["hit"] for r in rows if r["finding"]) == {True: 48, False: 44}
    assert sum(r["hit"] for r in rows) == 266


def test_cross_classification_and_history(current):
    rows = {r["id"]: r for r in current["rows"]}

    def label(key):
        return rows[key]["finding"]["detail"]

    assert label("30Fd2") == "仅位置写错"
    assert label("30Fq1") == "对象或编号错配"
    assert label("30Fq2") == "公式或计费基数错误"
    assert label("29Fq1") == "评价目标偏移"
    assert rows["29Ok"]["finding"] is None
    assert label("44Fq2") == "缺少实际取值或公式"
    assert label("44Fd2") == "采用未生效的记录"
    assert label("18Ok") == "送评材料缺少对照"
    rules = {g["uid"]: g for g in current["criteria"].values()}
    assert rules["B29"]["risk"] is None
    assert rules["B33"]["risk"]["detail"] == "字样与实际含义冲突"
    assert rules["B35"]["risk"]["detail"] == "额外动作或比较"
    assert rows["35Ok"]["finding"] is None
    assert len([r for r in rows.values() if r["uid"] == "B33" and not r["hit"]]) == 8
    assert all(r["finding"] is None for r in rows.values() if r["uid"] == "B33")


def test_csvs_reconcile_each_level(current, tmp_path, monkeypatch):
    monkeypatch.setattr(rev, "OUT", tmp_path)
    rev.export(current)
    for filename, size, counts in [
        (
            "判词问题分类.csv",
            "判词数",
            {
                "DeepSeek": 11,
                "Kimi": 11,
                "Qwen": 70,
                "符合参考": 48,
                "偏离参考": 44,
                "原件": 36,
                "副本": 56,
            },
        ),
        ("评分条件设计风险分类.csv", "条件数", {"具体建议": 15, "待澄清": 5}),
    ]:
        with (tmp_path / filename).open(encoding="utf-8-sig") as f:
            data = list(csv.DictReader(f))
        for parent in (r for r in data if r["层级"] == "一级"):
            children = [
                r
                for r in data
                if r["一级分类"] == parent["一级分类"] and r["层级"] == "二级"
            ]
            for metric in [size, *counts]:
                assert int(parent[metric]) == sum(int(c[metric]) for c in children)
        for level in ["一级", "二级"]:
            for k, n in counts.items():
                assert sum(int(r[k]) for r in data if r["层级"] == level) == n
