"""A blinded review of the design of existing criteria. Never sends judgements or recommendations."""

import hashlib
import json
import random
from collections import Counter

from . import benchmark, clarify, study
from .diagnostics import fingerprint

# Two distinct cases per area. These strata are local-only, never sent to the reader.
SAMPLE = {
    "任务与评分要求的一致性": ("H.01.03", "C.03.02"),
    "计算口径与资料前提": ("G.07.02", "E.02.01"),
    "交付范围与完成标准": ("F.10.05", "N.03.04"),
    "表达形式与业务含义": ("A.03.03", "N.01.03"),
}
PICKS = ("I.07.02", "G.10.02", "R.03.03", "E.03.04")
OVERLAP = {
    "B.01.03": (
        "原始交付",
        "原题对证据不足款项的处理要求与这条金额条件，能否让不同评审者一致判断附条件的对账结果？",
    ),
    "D.07.02": (
        "实验副本",
        "结合原题对用语的要求，这条条件能否清楚界定怎样表达这起烟情的处置意见？",
    ),
    "D.02.01": (
        "实验副本",
        "结合调度表的用途，这条条件对每行应提供的邮编信息规定得是否清楚？",
    ),
    "M.01.02": (
        "实验副本",
        "结合市场回顾的要求，这条条件是否足以判断报告用点位或跌幅描述回撤的不同写法？",
    ),
}
LABELS = ("存在设计问题", "不存在设计问题", "难以确定")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def selection(criteria):
    require(
        Counter(g["status"] for g in criteria.values())
        == {"待澄清": 10, "具体建议": 37, "暂无建议": 62},
        "抽样范围与核查归档不符",
    )
    keys = sorted(k for k, g in criteria.items() if g["status"] == "待澄清")
    for area, chosen in SAMPLE.items():
        for k in chosen:
            g = criteria[k]
            require(
                g["status"] == "具体建议" and g["risk"]["category"] == area,
                k + " 分类不符",
            )
            keys.append(k)
    pool = sorted(k for k, g in criteria.items() if g["status"] == "暂无建议")
    # Freeze the exact draw, not just the seed, so a future Python update cannot change the review.
    require(tuple(random.Random(17).sample(pool, 4)) == PICKS, "对照抽样不符")
    keys.extend(PICKS)
    require(
        len(set(keys)) == 22 and OVERLAP.keys() <= set(keys), "抽样重复或未覆盖交付补审"
    )
    random.Random(22017).shuffle(keys)
    return keys


def evidence(case):
    """Use source lines only. The audit's 'fact' and excerpt commentary can contain assessments."""
    lines = {}
    for block in case["excerpt"]:
        for loc, body in block["lines"]:
            fi, line = map(int, loc.split("."))
            require(
                0 <= fi < len(case["files"])
                and line > 0
                and lines.get((fi, line), body) == body,
                "交付行不符",
            )
            lines[fi, line] = body
    require(lines, "缺交付证据")
    raw = []
    last = None
    for (fi, n), body in sorted(lines.items()):
        if last != fi:
            raw.append("文件 " + str(fi) + " · " + case["files"][fi])
            last = fi
        raw.append(f"第 {n} 行　{body}")
    return "\n".join(raw)


def card_for(key, draft, audit, sources):
    ex = []
    for code, label, text in draft["examples"]:
        source = sources[key, code]
        require(
            ("实验副本" if source == "副本" else "原始交付") in label,
            key + " 交付来源不符",
        )
        ex.append(dict(label=label, zh=text, raw=evidence(audit["cases"][code])))
    require(ex and all(x["zh"].strip() for x in ex), key + " 缺交付摘录")
    return dict(
        **{k: draft[k] for k in ("nav", "title", "group", "criterion", "context")},
        boundary=draft["focus"],
        excerpts=ex,
        references=[
            dict(label=label, zh=text, raw=original)
            for label, text, original in draft.get("extra", ())
        ],
        extra=[],
        aid=[],
    )


def reuse_card(old):
    """Reuse only the translated source material. No answers from the other questionnaire."""
    key = old["id"]
    source, focus = OVERLAP[key]
    return dict(
        **{
            k: old[k]
            for k in (
                "nav",
                "context",
                "criterion",
                "group",
                "excerpts",
                "extra",
                "aid",
            )
        },
        title={
            "B.01.03": "四月对账表中的调整后余额",
            "D.07.02": "烟情调查中的调派评估",
            "D.02.01": "警情表中的事发地点信息",
            "M.01.02": "市场回顾中的指数回撤",
        }[key],
        boundary=focus,
        references=[],
        source=source,
    )


def pending():
    from . import rubric_cards_h, rubric_cards_eg, rubric_cards_other

    audit = study.current_audit()
    require(audit, "缺少合并核查归档")
    criteria = audit["criteria"]
    keys = selection(criteria)
    sources = {(r["key"], r["code"]): r["source"] for r in audit["rows"]}
    drafts = {}
    for module in (rubric_cards_h, rubric_cards_eg, rubric_cards_other):
        require(not (module.CARDS.keys() & drafts.keys()), "条件材料重复")
        drafts.update(module.CARDS)
    shared = {x["id"]: x for x in clarify.pending()["cards"]}
    require(
        shared.keys() == OVERLAP.keys() and drafts.keys() == set(keys) - shared.keys(),
        "评审清单不匹配",
    )
    tasks = benchmark.catalog()
    prompts = study.metadata()
    cards = []
    for key in keys:
        task = tasks[key[0]]
        g = criteria[key]
        group, item = next(
            (a, i) for a in task["groups"] for i in a["items"] if i["id"] == key
        )
        require(
            (item["text"], group["question"], group["weight"])
            == (g["item"], g["group"], g["weight"]),
            key + " 条件或组信息不一致",
        )
        if key in shared:
            old = shared[key]
            require(
                (old["en"], old["groupEn"]) == (g["item"], g["group"]),
                key + " 补审材料有变",
            )
            body = reuse_card(old)
        else:
            body = card_for(key, drafts[key], audit, sources)
        require(
            all(
                body[k].strip()
                for k in ("nav", "title", "group", "criterion", "context", "boundary")
            ),
            key + " 缺中文说明",
        )
        cards.append(
            dict(
                id=key,
                en=item["text"],
                groupEn=group["question"],
                weight=g["weight"],
                size=len(group["items"]),
                taskCN=prompts[key[0]]["cn"],
                taskEN=task["prompt"],
                variants=[dict(id="design", label="这条评分条件", zh="", raw="")],
                **body,
            )
        )
    return dict(
        mode="design",
        cards=cards,
        version=fingerprint(["design-v1", LABELS, cards]),
        choices=list(LABELS),
    )


def reviewed(export, packet):
    """Read a completed form by original criterion ID, without mutating any audit."""
    design = packet.get("mode") == "design"
    variant = "design" if design else "one"
    choices = LABELS if design else ("通过", "不通过", "有歧义")
    cards = packet["cards"]
    require(
        isinstance(export, dict)
        and set(export) == {"version", "index", "answers"}
        and export["version"] == packet["version"]
        and type(export["index"]) is int
        and 0 <= export["index"] < len(cards)
        and all([v["id"] for v in c["variants"]] == [variant] for c in cards),
        "复审文件与这套题的版本不匹配",
    )
    answers = export["answers"]
    require(
        isinstance(answers, dict) and answers.keys() == {c["id"] for c in cards},
        "复审尚未完成或存在多余题目",
    )
    result = {}
    for card in cards:
        key = card["id"]
        ans = answers[key]
        require(
            isinstance(ans, dict)
            and set(ans) == {"variants", "reason"}
            and isinstance(ans["variants"], dict)
            and ans["variants"].keys() == {variant}
            and ans["variants"][variant] in choices
            and isinstance(ans["reason"], str)
            and ans["reason"].strip(),
            key + " 需要判断和理由",
        )
        result[key] = dict(label=ans["variants"][variant], reason=ans["reason"])
    return result


_DRAFT = "判词复核/评分条件复审22题/AgentEval-评分条件复审22题-已完成4题.json"
_DRAFT_HASH = "b7f6e934ce08489c547df61d7b1d62b3e4250a3bc65f63c6385b808c5690ebe6"


def saved_draft(packet):
    """Only offer the reviewer's own checked export on the local design form."""
    path = study.CACHE / _DRAFT
    if not path.is_file() or packet.get("mode") != "design":
        return None
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != _DRAFT_HASH:
        return None
    state = json.loads(raw)
    if state["version"] != packet["version"]:
        return None
    keys = [c["id"] for c in packet["cards"]]
    require(
        list(state["answers"]) == keys[:5] and state["index"] == 4, "续评顺序不一致"
    )
    return state


def reader_packet(packet):
    """Attach reading aids after versioning, leaving frozen materials and exports intact."""
    from .design_guides import GUIDES

    result = dict(packet, cards=[])
    for card in packet["cards"]:
        if card["id"] == "D.02.01":
            excerpts = list(card["excerpts"])
            memo = excerpts[1]
            require(
                "In 11205, smoke odor reports" in memo["raw"]
                and "At 00:24:33, the non-smoke odor" in memo["raw"],
                "邮编示例的正文记录有变",
            )
            excerpts[1] = dict(
                memo,
                zh="正文先说 11205 区域内有两起烟情。下一句提到 00:24:33 的非烟雾异味，但没有直接写出这起事件的邮编。",
            )
            card = dict(card, excerpts=excerpts)
        result["cards"].append(card)
    if packet.get("mode") == "design":
        require({c["id"] for c in packet["cards"]} == GUIDES.keys(), "复审提示未对齐")
        result["guides"] = {
            c["id"]: dict(
                zip(("question", "facts", "compare"), GUIDES[c["id"]], strict=True)
            )
            for c in packet["cards"]
        }
        result["resume"] = saved_draft(packet)
    return result
