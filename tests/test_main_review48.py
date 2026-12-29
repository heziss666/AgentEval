from collections import Counter
import json
import re

import pytest

from agenteval import benchmark, scoring
from scripts import main_review48 as rev


def test_review48_sample_coverage_and_rubrics():
    cards = rev.cards()
    assert cards == rev.cards()
    catalog = benchmark.catalog()
    assert len(cards) == len({(c, k) for c, k, _ in cards}) == 48
    assert set(Counter(c for c, _, _ in cards).values()) == {3}
    old = {r[0] for r in rev.main_review.CARDS}
    for c, key, card in cards:
        assert c + key[1:].replace(".", "") not in old
        assert key in scoring.criteria(catalog[c[0]])
        assert all(
            re.search("[一-龥]", card[k]) for k in ("title", "guide", "question")
        )
        for part in card["excerpts"]:
            assert re.search("[一-龥]", part["zh"])
            assert min(part["lines"]) > 0
    for i in range(0, 48, 8):
        assert len({row[0][0] for row in cards[i : i + 8]}) == 8


def test_review48_blinded_render_and_import():
    mapping = {"B01": ("Ad", "A.07.02"), "B02": ("Pc", "P.11.02")}
    public = {
        "batch": "trial",
        "items": [{"uid": k} for k in mapping],
        "materials": ["</script>"],
    }
    html = rev.render(public)
    data = html.split('id="data">')[1].split("</script>")[0]
    assert json.loads(data) == public
    assert not any(
        s in data for s in ("Ad", "Pc", "P.11.02", "A.07.02", "PASS", "FAIL")
    )
    answers = dict(
        batch="trial",
        answers={
            "B01": dict(label="FAIL", note="保留"),
            "B02": dict(label="DISPUTED", note="待确认"),
        },
    )
    tuples = {mapping["B01"]: ["PASS", "FAIL", "FAIL"], mapping["B02"]: ["FAIL"] * 3}
    r = rev.evaluate(answers, public, mapping, tuples)
    assert r["answered"] == 2 and r["uncertain"] == ["B02"]
    assert r["followup"]["kimi"]["false_pass"] == 1
    assert r["earlier"]["deepseek"]["comparable"] == 0
    assert r["all"]["qwen"]["agree"] == 1
    with pytest.raises(ValueError):
        rev.evaluate(dict(answers, batch="old"), public, mapping, tuples)


def test_personal_copy_keeps_only_human_progress():
    public = dict(batch="trial", items=[dict(uid="B01")])
    note = "核对 </script> __CARDS_48__"
    backup = dict(
        batch="trial",
        position=0,
        answers=dict(B01=dict(label="DISPUTED", note=note, extra="private")),
    )
    page = rev.render(public, backup)
    saved = json.loads(page.split('id="resume">')[1].split("</script>")[0])
    assert saved["answers"]["B01"] == dict(label="DISPUTED", note=note)
    assert "private" not in page
    assert backup["answers"]["B01"]["extra"] == "private"
    assert 'id="resume">null</script>' in rev.render(public)
    with pytest.raises(ValueError):
        rev.render(public, dict(backup, position=-1))
    with pytest.raises(ValueError):
        rev.render(public, dict(backup, batch="other"))


def test_plain_comparisons_preserve_order_and_reference_originals():
    catalog = benchmark.catalog()
    items = [
        dict(
            uid=f"B{i:02}",
            material=0,
            original=scoring.criteria(catalog[c[0]])[k]["text"],
        )
        for i, (c, k, _) in enumerate(rev.cards(), 1)
    ]
    materials = [dict(files=[dict(lines=["line"] * 1100) for _ in range(6)])]
    public = dict(batch=rev.BATCH_48, items=items, materials=materials)
    view = rev.plain_view(public)
    assert len(view["items"]) == 48
    for old, new in zip(items, view["items"], strict=True):
        assert all(old[k] == new[k] for k in old)
        assert new["context"] and new["tip"]
        assert all(v["refs"] and v["rule"] and v["actual"] for v in new["pairs"])
    with pytest.raises(ValueError):
        rev.plain_view(dict(public, items=items[::-1]))
    with pytest.raises(ValueError):
        rev.plain_view(dict(public, batch="unverified"))
