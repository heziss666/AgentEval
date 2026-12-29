"""Regression checks for the read-only, single-round reliability charts."""

from agenteval import study
from agenteval.diagnostics import fingerprint
from agenteval.study_cases import early_stats, fragment_baseline


def test_original_prompt_only_and_separate_single_round_denominators():
    cases = [
        dict(
            kind="早期片段",
            key="A.01.01",
            expected=target,
            votes={
                "Kimi · 提示词 A": [dict(decision="PASS")],
                "Kimi · 提示词 B": [dict(decision=target)],
                "Kimi · 重测  A": [dict(decision=target)],
                "Kimi": [dict(decision=target)],
            },
        )
        for target in ["PASS", "FAIL"]
    ]
    cases.extend(
        [
            dict(
                kind="完整副本",
                key=key,
                expected=target,
                votes={"Kimi": [dict(decision=vote)]},
            )
            for key, target, vote in [
                ("A.01.01", "PASS", "PASS"),
                ("A.01.01", "FAIL", "FAIL"),
                ("A.02.01", "PASS", "ERROR"),
                ("A.02.01", "FAIL", "FAIL"),
                ("A.03.01", "PASS", "FAIL"),
                ("A.04.01", "FAIL", "FAIL"),
            ]
        ]
    )
    cases.append(
        dict(
            kind="五维",
            key="A.03.01",
            expected="FAIL",
            votes={"Kimi": [dict(decision="FAIL")] * 2},
        )
    )
    stats = early_stats(cases)
    assert stats["早期片段"]["Kimi"] == dict(n=2, ok=1, fp=1, fn=0, groups=1, perfect=0)
    assert stats["完整副本"]["Kimi"] == dict(n=5, ok=4, fp=0, fn=1, groups=1, perfect=1)
    assert stats["早期片段"]["Qwen"]["n"] == 0
    assert stats["完整副本"]["DeepSeek"]["groups"] == 0


def test_fragment_vote_requires_same_model_prompt_corpus_and_content():
    request = {"docs": {"memo.md": "Delivered on Monday"}}
    digest = fingerprint(request)
    samples = {"H01": dict(request=request, input_hash=digest)}
    vote = dict(
        decision="PASS",
        input_hash=digest,
        evidence=[dict(file="memo.md", line_start=1, line_end=1, quote="Monday")],
    )
    stamp = dict(model="deepseek", version="A", corpus=fingerprint(samples))
    rows = dict(H01=vote, H02=vote)
    assert fragment_baseline(samples, {}) == {}
    for change in [dict(model="kimi"), dict(version="B"), dict(corpus="different")]:
        assert not fragment_baseline(samples, dict(stamp=stamp | change, rows=rows))
    assert not fragment_baseline(
        samples, dict(stamp=stamp, rows={"H01": dict(vote, input_hash="other")})
    )
    result = fragment_baseline(samples, dict(stamp=stamp, rows=rows))
    assert result == {"H01": vote}
    docs = {name: study.source_text(text, {}) for name, text in request["docs"].items()}
    assert study.decision(result["H01"], {}, docs)["evidence"][0]["linked"]


def test_no_archives_does_not_infer_baseline_votes(tmp_path):
    data = study.build(root=tmp_path)
    assert set(data["earlyStats"]) == {"完整副本", "早期片段"}
    assert all(
        not any(row.values())
        for rows in data["earlyStats"].values()
        for row in rows.values()
    )
