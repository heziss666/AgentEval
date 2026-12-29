"""Blind-review joining and validation, with no private dataset required."""

import hashlib
import json

import pytest

from agenteval import clarify


@pytest.fixture
def reviewed():
    cards = [
        dict(id="P.05.03", variants=[dict(id="one")]),
        dict(id="T.05.04", variants=[dict(id="a"), dict(id="b")]),
    ]
    packet = dict(version=clarify.fingerprint(cards), cards=cards)
    export = dict(
        version=packet["version"],
        index=1,
        answers={
            "P.05.03": dict(variants=dict(one="不通过"), reason="第一题"),
            "T.05.04": dict(
                variants=dict(a="不通过", b="通过"), reason="  甲乙共同理由。\n"
            ),
        },
    )
    return packet, export


def test_archived_review_is_read_only_and_keeps_shared_note(
    monkeypatch, tmp_path, reviewed
):
    packet, export = reviewed
    path = tmp_path / "判词复核/人工补审2题/AgentEval-补审-2题.json"
    monkeypatch.setattr(clarify.study, "CACHE", tmp_path)
    monkeypatch.setattr(clarify, "payload", lambda: packet)
    assert clarify.reference_reviews() == {}
    assert not path.parent.exists()
    raw = json.dumps(export, ensure_ascii=False).encode()
    path.parent.mkdir(parents=True)
    path.write_bytes(raw)
    monkeypatch.setattr(clarify, "_ARCHIVED_SHA", hashlib.sha256(raw).hexdigest())
    reviews = clarify.reference_reviews()
    assert reviews["B01F"] == dict(label="不通过", reason="第一题")
    assert reviews["VH18"]["label"] == "不通过"
    assert reviews["VH17"]["label"] == "通过"
    assert (
        reviews["VH17"]["reason"] == reviews["VH18"]["reason"] == "  甲乙共同理由。\n"
    )
    assert path.read_bytes() == raw
    path.write_bytes(raw + b" ")
    with pytest.raises(ValueError, match="原始存档"):
        clarify.reference_reviews()


@pytest.mark.parametrize("fault", ("version", "order", "blank", "omitted", "invalid"))
def test_answers_must_match_whole_packet(reviewed, fault):
    packet, export = reviewed
    second = export["answers"]["T.05.04"]
    if fault == "version":
        export["version"] = "stale"
    elif fault == "order":
        packet["cards"][1]["variants"].reverse()
    elif fault == "blank":
        second["reason"] = " "
    elif fault == "omitted":
        second["variants"].pop("a")
    else:
        second["variants"]["b"] = "未知"
    with pytest.raises(ValueError):
        clarify._review_results(export, packet)


def test_current_queue_is_blind_and_excludes_previous_cases(reviewed):
    packet, _ = reviewed
    reqs = {}
    cards = []
    for sid, cid in zip(
        clarify._PENDING, ("B.01.03", "D.07.02", "D.02.01", "M.01.02"), strict=True
    ):
        reqs[sid] = dict(
            item=dict(id=cid, text="condition"), group=dict(question="group")
        )
        cards.append(
            dict(
                **clarify.original(reqs[sid]),
                sample=sid,
                title="标题",
                criterion="原标准",
                context="背景",
                group="组",
                boundary="需确认",
                excerpts=[dict(label="位置", zh="原文", raw="text", judge="hidden")],
                aid=[],
                extra=[],
                origin="hidden",
                expected="PASS",
                actual="FAIL",
            )
        )
    current = clarify._blind_packet(cards, reqs)
    assert current["version"] != packet["version"]
    assert current["version"] == clarify.fingerprint(current["cards"])
    assert len(current["cards"]) == 4
    assert len({card["nav"] for card in current["cards"]}) == 4
    rendered = json.dumps(current)
    assert not any(
        key in rendered
        for key in (
            "sample",
            "hidden",
            "expected",
            "actual",
            "PASS",
            "FAIL",
            *clarify._PENDING,
            *clarify._REVIEW_VARIANTS,
        )
    )
    with pytest.raises(ValueError, match="顺序"):
        clarify._blind_packet(cards[::-1], reqs)
    with pytest.raises(ValueError, match="条件"):
        clarify._blind_packet([*cards[:-1], dict(cards[-1], id="T.05.04")], reqs)
