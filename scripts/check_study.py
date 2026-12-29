"""Check the private 17-task snapshot locally. No provider or model calls."""

from collections import Counter
import json
from agenteval import clarify, study


def main():
    home = study.build()
    tasks = home["tasks"]
    assert Counter(t["level"] for t in tasks.values()) == {"Easy": 7, "Main": 10}
    assert sum(t["n"] for t in tasks.values()) == 522
    assert sum(t["ng"] for t in tasks.values()) == 152
    pairs = [
        t["runs"] for t in tasks.values() if all(r.get("qwenReport") for r in t["runs"])
    ]
    assert len(pairs) == 17
    original = study.build(original=True)
    for key, task in tasks.items():
        for run, before in zip(
            task["runs"], original["tasks"][key]["runs"], strict=True
        ):
            (score,) = [s for s in run["scores"] if s["name"] == "Qwen"]
            (prev,) = [s for s in before["scores"] if s["name"] == "Qwen"]
            assert set(prev["errors"]) == set(run["qwenReport"]["changes"])
            assert (
                score["done"] == task["n"]
                and score["score"] == run["qwenReport"]["score"]
            )
            assert not score["errors"]
    nine = [
        p for p in pairs if any(s["kind"].startswith("九题") for s in p[0]["scores"])
    ]
    assert len(nine) == 9
    assert [
        round(sum(p[i]["qwenReport"]["score"] for p in nine) / 9, 2) for i in range(2)
    ] == [52.59, 64.40]
    assert Counter(
        v for p in nine for r in p for v in r["qwenReport"]["changes"].values()
    ) == {"PASS": 34, "FAIL": 7}
    pairs = [p for p in pairs if p not in nine]
    assert len(pairs) == 8
    assert [
        round(sum(p[i]["qwenReport"]["score"] for p in pairs) / 8, 2) for i in range(2)
    ] == [28.92, 60.70]
    assert Counter(
        v for p in pairs for r in p for v in r["qwenReport"]["changes"].values()
    ) == {"PASS": 9, "FAIL": 4}
    assert (
        sum(
            len(s["errors"])
            for t in original["tasks"].values()
            for r in t["runs"]
            for s in r["scores"]
            if s["kind"].startswith("九题")
        )
        == 41
    )
    print(
        "按条件去重",
        {
            flag: sum(v[flag] for t in tasks.values() for v in t["flags"].values())
            for flag in ("diff", "between")
        },
    )
    cases = home["cases"]
    kinds = Counter(c["kind"] for c in cases)
    print("来源", kinds)
    assert kinds["五维"] == 31 and kinds["旧版"] == 4 and kinds["原件复核"] == 99
    for name, hits in [("DeepSeek", 57), ("Kimi", 57), ("Qwen", 40)]:
        stat = home["stats"][name]
        assert (stat["n"], stat["ok"], stat["groups"]) == (62, hits, 15)
    assert (
        home["doubleReady"]
        == (study.ROOT / "data/judge-diagnostics/full-v1-repeat/verified.json").exists()
    )
    if home["doubleReady"]:
        both = [c for c in cases if c["kind"] in ("五维", "完整副本")]
        assert len(both) == 61 and len({c["key"] for c in both}) == 30
        assert len({c["key"][0] for c in both}) == 17
        assert Counter(c["expected"] for c in both) == {"PASS": 31, "FAIL": 30}
        assert Counter(c["dim"].removeprefix("交付") for c in both) == {
            "证据充分性": 12,
            "部分满足": 12,
            "隐含关联": 12,
            "等价表达": 13,
            "矛盾证据": 12,
        }
        assert home["earlyStats"]["完整副本"]["Qwen"]["n"] == 29
        for name in study.MODELS.values():
            stats = home["combinedStats"][name]
            assert stats["paired"] == 61 and stats["groups"] == 30
            assert stats["n"] == stats["ok"] + stats["fn"] + stats["fp"] == 122
            assert stats["stable"] + stats["changed"] == 61
            assert stats["ok"] == sum(
                vote["decision"] == c["expected"]
                for c in both
                for vote in c["votes"][name]
            )
            assert (
                stats["ok"]
                == home["earlyDoubleStats"][name]["ok"] + home["stats"][name]["ok"]
            )
        print("双轮判定", home["combinedStats"])
    diagnostic_counts = Counter()
    counts = Counter()
    original_errors = {
        (r["id"], k)
        for t in original["tasks"].values()
        for r in t["runs"]
        for s in r["scores"]
        if s["name"] == "Qwen"
        for k in s["errors"]
    }
    extras = set()
    for key, t in tasks.items():
        data = study.build(key)
        criteria = {i["id"] for g in data["groups"] for i in g["items"]}
        assert len(criteria) == t["n"]
        assert all(c["key"] in criteria for c in data["cases"]), key
        assert len(data["cases"]) == sum(c["key"].startswith(key + ".") for c in cases)
        if home.get("doubleReady"):
            assert data["doubleReady"]
            for c in data["cases"]:
                if c["kind"] == "原件复核" and c["uid"].startswith(("H", "P")):
                    for vs in c["votes"].values():
                        for vote in vs:
                            for ev in vote["evidence"]:
                                assert ev["linked"] and not ev["file"].startswith(
                                    "part-"
                                ), (key, c["uid"], ev["file"])
                if c["kind"] not in ("五维", "完整副本"):
                    continue
                for model in study.MODELS.values():
                    assert len(c["votes"][model]) == 2
                    for vote in c["votes"][model]:
                        diagnostic_counts["votes"] += 1
                        assert vote["cn"] and vote["decision"] in study.VALID
                        for ref in vote["evidence"]:
                            assert ref["linked"], (
                                key,
                                c["uid"],
                                model,
                                ref["file"],
                                ref["lo"],
                            )
                            diagnostic_counts["linked"] += 1
        for name, doc in data["sources"].items():
            assert doc.get("raw") and doc["lines"], (key, name)
            assert len(doc["lines"]) == len(doc["cn"])
            counts["inputs"] += 1
        for j, side in enumerate(data["history"]):
            r = side[t["default"][j]]
            assert r["id"] == t["runs"][j]["id"] and r["state"] == "succeeded"
            counts["runs"] += 1
            assert "final.txt" in r["docs"]
            for name, doc in r["docs"].items():
                assert "raw" in doc and len(doc["cn"]) == len(doc["lines"]), (key, name)
                counts["docs"] += 1
            for score in r["scores"] + r["formal"]:
                for item, v in score["rows"].items():
                    ident = (r["id"], item)
                    if v.get("prior"):
                        assert (
                            score["name"] == "Qwen"
                            and v["prior"]["decision"] == "ERROR"
                        )
                        assert v["decision"] == r["qwenReport"]["changes"][item]
                        assert ident not in extras
                        extras.add(ident)
                    for e in v["evidence"]:
                        assert e["linked"], (key, item, e["file"], e["lo"])
                        counts["citations"] += 1
    print("默认运行", counts, "独立补评", len(extras))
    assert len(original_errors) == 54 and extras == original_errors
    assert counts == dict(inputs=79, runs=34, docs=112, citations=9281)
    if home.get("doubleReady"):
        assert diagnostic_counts["votes"] == 366
        print("诊断判词与已关联引文", diagnostic_counts)
        current = study.current_reader()
        assert current["combinedStats"] == home["combinedStats"]
        assert Counter(c["kind"] for c in current["cases"]) == {
            "五维": 61,
            "原件复核": 99,
        }
        assert not {"stats", "earlyStats", "earlyDoubleStats"} & current.keys()
        assert {m: v["ok"] for m, v in current["combinedStats"].items()} == {
            "DeepSeek": 113,
            "Kimi": 115,
            "Qwen": 80,
        }
        for k in ("P", "T", "D", "E"):
            detail = study.current_reader(k)
            assert "history" not in detail
            assert [r["id"] for r in detail["currentRuns"]] == [
                r["id"] for r in tasks[k]["runs"]
            ]
            assert all(len(r["formal"]) <= 1 for r in detail["currentRuns"])
            assert all(
                c["kind"] in {"五维", "原件复核"} and not c.get("originalError")
                for c in detail["cases"]
            )
            assert any(c["kind"] == "五维" for c in detail["cases"])
        review = clarify.payload()
        cards = review["cards"]
        assert [(c["id"], len(c["variants"])) for c in cards] == [
            ("P.05.03", 1),
            ("T.05.04", 2),
        ]
        assert all(
            c["criterion"] and c["group"] and c["en"] and c["aid"] for c in cards
        )
        visible = json.dumps(cards, ensure_ascii=False)
        assert not any(
            s in visible
            for s in (
                "Qwen",
                "DeepSeek",
                "Kimi",
                "VH17",
                "VH18",
                "B01",
                "PASS",
                "FAIL",
                "预设",
                "正例",
                "反例",
            )
        )
        assert "awaiting classification" in cards[0]["excerpts"][0]["raw"]
        assert "weld cracked" in cards[0]["aid"][0]["raw"]
        assert "SUP-4438 reports" in cards[1]["variants"][0]["raw"]
        assert "876 endpoint consumers" in cards[1]["variants"][1]["raw"]
        audit = study.current_audit()
        assert {
            (c["uid"], c["kind"], c["expected"], c["referenceReview"]["label"])
            for c in current["cases"]
            if "referenceReview" in c
        } == {
            ("B01", "五维", "FAIL", "不通过"),
            ("VH17", "五维", "PASS", "通过"),
            ("VH18", "五维", "FAIL", "不通过"),
            ("H15", "原件复核", "FAIL", "通过"),
            ("VN03", "五维", "PASS", "通过"),
            ("VN10", "五维", "FAIL", "有歧义"),
            ("VH14", "五维", "FAIL", "不通过"),
        }
        assert audit and len(audit["rows"]) == 813
        assert {c["key"] for c in current["cases"]} == set(audit["criteria"])
        assert Counter(g["status"] for g in audit["criteria"].values()) == {
            "具体建议": 37,
            "待澄清": 10,
            "暂无建议": 62,
        }
        assert sum(bool(r.get("human")) for r in audit["rows"]) == 26
        assert (
            len([c for c in audit["cases"].values() if c.get("referenceReview")]) == 7
        )
        assert len(audit["missing"]) == 3
        assert sum(bool(r["finding"]) for r in audit["rows"]) == 182
        for m, v in current["combinedStats"].items():
            summary = audit["stats"]["副本"][m]
            assert (summary["符合参考"], summary["判词数"]) == (v["ok"], v["n"])
        cards = clarify.pending()["cards"]
        assert len(cards) == len({c["id"] for c in cards}) == 4
        assert all(
            c["criterion"] and c["en"] and c["group"] and c["variants"] for c in cards
        )
        assert not any(
            tag in json.dumps(cards, ensure_ascii=False)
            for tag in (
                "Qwen",
                "DeepSeek",
                "Kimi",
                "Codex",
                "DSH",
                "PASS",
                "FAIL",
                *audit["reviewRequests"],
            )
        )
        print(
            "合并核查",
            len(audit["rows"]),
            "条，原题条件",
            len(audit["criteria"]),
            "条，补审",
            len(cards),
            "题",
        )


if __name__ == "__main__":
    main()
