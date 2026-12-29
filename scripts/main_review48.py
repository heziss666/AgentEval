"""Offline Chinese review of the 16 frozen Main submissions. Never send requests."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import random
import re

from agenteval import benchmark, store
from scripts import main_complete, main_review

CONTEXT = {
    "C": (
        "土木工程",
        "工程师要为一座斜穿道路的箱涵估算施工成本，核算土方、钢筋和各项费用。",
    ),
    "H": (
        "算力采购",
        "学校计划采购一批显卡服务器。报告需要把研究人员的计算需求与设备规格、报价和预算逐项核对。",
    ),
    "P": (
        "采购合规",
        "公司要从三家供应商中采购办公家具。A 是 Meridian，B 是 Atlas，C 是 Pinnacle。需核对报价、强制要求和历史履约情况。",
    ),
    "A": (
        "人力资源",
        "人力部门要分析哪些岗位流失严重、应该先招谁，并根据岗位要求筛选应聘者。",
    ),
    "L": (
        "月末对账",
        "会计要把 2024 年 12 月的现金账、银行流水和发票核对起来。现金账是企业自己的记录，银行流水反映实际收付款。金额均为美元。",
    ),
    "N": (
        "公益机构",
        "公益机构要整理第四季度的捐赠记录、查找兼任志愿者的捐赠人，并制作志愿者培训签到表。",
    ),
    "E": (
        "学生预警",
        "老师要以 2024 年 10 月 21 日为统计日，识别可能需要帮助的学生，并提出具体的辅导安排。",
    ),
    "W": (
        "供应链",
        "饮料配送中心要分析库存、评估供应商、提出续约建议并修订仓库补货流程。",
    ),
}
ASSETS = Path(__file__).resolve().parent


def cards():
    blocks = (ASSETS / "main_review48.txt").read_text("utf8").strip().split("\n\n")
    seen = set()
    prev = {v[0] for v in main_review.CARDS}
    grouped = {k: [] for k in CONTEXT}
    for block in blocks:
        header, *evidence = block.splitlines()
        ident, title, question, guide = header.split("|")
        if (
            not re.fullmatch("[CHPALNEW][cd][0-9]{4}", ident)
            or ident in seen | prev
            or not all([title, question, guide, evidence])
        ):
            raise ValueError("卡片重复、缺失或与旧样本重合")
        seen.add(ident)
        key = f"{ident[0]}.{ident[2:4]}.{ident[4:]}"
        excerpts = []
        for row in evidence:
            ref, description, translation = row.split("|")
            f, numbers = ref.split(".")
            excerpt = dict(
                file=int(f),
                lines=list(map(int, numbers.split(","))),
                caption=description,
                zh=translation.replace("\\n", "\n"),
            )
            if not description or not translation or excerpt["file"] < 0:
                raise ValueError("无效译文")
            excerpts.append(excerpt)
        item = dict(title=title, question=question, guide=guide, excerpts=excerpts)
        grouped[ident[0]].append((ident[:2], key, item))
    if Counter(v[:2] for v in seen) != Counter(dict.fromkeys(main_complete.ORDER, 3)):
        raise ValueError("要求每份交付 3 项")
    # Six rounds, eight different tasks per round. No ordering by verdict.
    rng = random.Random(12260748)
    for rows in grouped.values():
        rng.shuffle(rows)
    result = []
    for _ in range(6):
        order = list(grouped)
        rng.shuffle(order)
        if result and result[-1][0][0] == order[0]:
            order.reverse()
        result.extend(grouped[c].pop() for c in order)
    return result


def prepare(source, root):
    models = {
        k: main_complete.index(
            main_review.load(source / (k + ".json")), main_complete.ORDER
        )
        for k in main_review.MODELS
    }
    mapping, aliases, tuples = {}, {}, {}
    materials, items = [], []
    samples = cards()
    for j, (code, key, card) in enumerate(samples, 1):
        uid = f"B{j:02}"
        row = models["kimi"][code]
        if code not in aliases:
            path = (
                root / "three-judges" / row["experiment"] / row["id"] / "manifest.json"
            )
            manifest = main_review.load(path)
            if benchmark.digest(manifest["docs"]) != manifest["digest"]:
                raise ValueError("交付材料与冻结摘要不一致")
            for model, index in models.items():
                peer = index[code]
                local = main_review.load(path.with_name(model + ".json"))
                if (
                    peer["document_hash"] != manifest["digest"]
                    or any(
                        peer[f] != row[f]
                        for f in (
                            "question",
                            "criteria",
                            "id",
                            "experiment",
                            "rubric",
                            "inputs",
                        )
                    )
                    or peer["config"] != local["config"]
                    or set(peer["rows"]) != set(row["criteria"])
                    or any(
                        x["decision"] not in ("PASS", "FAIL")
                        for x in peer["rows"].values()
                    )
                ):
                    raise ValueError("三方记录或交付不一致")
                for cond, verdict in peer["rows"].items():
                    if cond in peer["overrides"]:
                        if (
                            model != "qwen"
                            or local["rows"][cond]["decision"] != "ERROR"
                            or local["rows"][cond]
                            != peer["overrides"][cond]["original"]
                            or main_review.load(
                                root / "qwen-supplement-v2" / "results.json"
                            )["rows"][cond]
                            != verdict
                        ):
                            raise ValueError("补评来源不符")
                    elif local["rows"][cond] != verdict:
                        raise ValueError("原始评分已变更")
            files = [
                dict(
                    name=main_review.blinded(Path(name).name),
                    lines=main_review.blinded(text).splitlines(),
                )
                for name, text in manifest["docs"].items()
            ]
            aliases[code] = len(materials)
            topic, context = CONTEXT[code[0]]
            materials.append(
                dict(
                    topic=topic,
                    context=context,
                    prompt=main_review.blinded(row["question"]),
                    files=files,
                )
            )
        material = aliases[code]
        for part in card["excerpts"]:
            lines = materials[material]["files"][part["file"]]["lines"]
            if any(
                n < 1 or n > len(lines) or not lines[n - 1].strip()
                for n in part["lines"]
            ):
                raise ValueError(f"引用越界或空行 {uid}")
        items.append(
            dict(
                uid=uid,
                material=material,
                original=row["criteria"][key]["text"],
                **card,
            )
        )
        mapping[uid] = (code, key)
        tuples[code, key] = [
            models[name][code]["rows"][key]["decision"] for name in main_review.MODELS
        ]
    balance = Counter(len(set(v)) for v in tuples.values())
    if balance != Counter({1: 24, 2: 24}):
        raise ValueError("分层样本与本轮设计不符")
    public = dict(items=items, materials=materials)
    serialized = main_review.packed(public)
    main_review.blinded(serialized)
    public["batch"] = sha256(serialized.encode()).hexdigest()[:24]
    return plain_view(public), mapping, tuples


# Keep the historical batch tied to the source submissions and question order.
# A revised translation must not invalidate a review already in progress.
BATCH_48 = "0d3ef83b5a1611808da0c28e"


def plain_view(public):
    if public["batch"] != BATCH_48:
        raise ValueError("交付、顺序或原评分项已改变，不能套用旧的中文对照")
    cards = (ASSETS / "main_review48_plain.txt").read_text("utf8").strip().split("\n\n")
    items = []
    for card, src in zip(cards, public["items"], strict=True):
        header, *lines = card.splitlines()
        uid, title, context, tip = header.split("|")
        if src["uid"] != uid or not lines or not all((title, context, tip)):
            raise ValueError("评审项与中文版不一致 " + uid)
        files = public["materials"][src["material"]]["files"]
        pairs = []
        for line in lines:
            locations, rule, actual = line.split("|")
            if not all(re.search("[一-龥]", s) for s in (rule, actual)):
                raise ValueError(f"缺少中文对照 {uid}")
            refs = []
            for ref in locations.split(";"):
                if not re.fullmatch(r"[0-9]+\.[1-9][0-9]*(?:,[1-9][0-9]*)*", ref):
                    raise ValueError(f"位置格式不正确 {uid}")
                f, number = ref.split(".")
                file = int(f)
                indices = [int(n) for n in number.split(",")]
                if file >= len(files) or any(
                    n > len(files[file]["lines"])
                    or not files[file]["lines"][n - 1].strip()
                    for n in indices
                ):
                    raise ValueError(f"对照材料缺少原行 {uid}")
                refs.append(dict(file=file, lines=indices))
            pairs.append(dict(rule=rule, actual=actual, refs=refs))
        items.append(
            dict(
                uid=uid,
                material=src["material"],
                original=src["original"],
                title=title,
                context=context,
                tip=tip,
                pairs=pairs,
            )
        )
    # Only the display layer changes. The blind model-to-criterion key stays local.
    view = dict(public, items=items)
    main_review.blinded(main_review.packed(view))
    return view


def checked_progress(public, progress):
    if progress is None:
        return None
    main_review.validate_labels(progress, public)
    index = progress.get("position", 0)
    if type(index) is not int or not 0 <= index < len(public["items"]):
        raise ValueError("无效的进度位置")
    answers = {
        k: dict(label=v["label"], note=v["note"])
        for k, v in progress["answers"].items()
    }
    return dict(batch=public["batch"], position=index, answers=answers)


def render(public, progress=None):
    template = (ASSETS / "templates" / "main_review48.html").read_text("utf8")
    initial = checked_progress(public, progress)

    def safe(obj):
        return main_review.packed(obj).replace("<", r"\u003c")

    # Insert the two untrusted JSON strings in a single pass.
    fields = {"__CARDS_48__": safe(public), "__RESUME_48__": safe(initial)}
    return re.sub(r"__CARDS_48__|__RESUME_48__", lambda m: fields[m.group()], template)


def evaluate(answers, public, mapping, tuples):
    labels = main_review.validate_labels(answers, public)

    def by(filter_):
        return main_review.compare(
            {u: y for u, y in labels.items() if filter_(u)}, mapping, tuples
        )

    return dict(
        batch=public["batch"],
        answered=len(labels),
        total=len(mapping),
        uncertain=[u for u in labels if labels[u] == "DISPUTED"],
        unmarked=[u for u in mapping if u not in labels],
        all=by(lambda u: True),
        unanimous=by(lambda u: len(set(tuples[mapping[u]])) == 1),
        split=by(lambda u: len(set(tuples[mapping[u]])) == 2),
        followup=by(lambda u: mapping[u][0] in main_complete.ADDED),
        earlier=by(lambda u: mapping[u][0] not in main_complete.ADDED),
        note="每份交付选三项，分歧与一致各半。仅反映这份样本，不外推全体。",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--answers", type=Path)
    mode.add_argument(
        "--resume", type=Path, help="仅携带原判断、备注和进度，不显示评委结果"
    )
    args = parser.parse_args()
    payload, mapping, tuples = prepare(args.source, store.home())
    args.out.mkdir(parents=True, exist_ok=True)
    if args.answers:
        answers = main_review.load(args.answers)
        report = evaluate(answers, payload, mapping, tuples)
        # Do not overwrite earlier imports or write keys into the blind page.
        tag = sha256(main_review.packed(answers).encode()).hexdigest()[:12]
        path = args.out / f"复核-{tag}.json"
        path.write_text(
            json.dumps(
                dict(report=report, original=answers), ensure_ascii=False, indent=2
            ),
            "utf8",
        )
    else:
        progress = main_review.load(args.resume) if args.resume else None
        name = (
            "Main八题-48项中文对照-接着评.html"
            if progress
            else "Main八题-48项中文对照.html"
        )
        path = args.out / name
        path.write_text(render(payload, progress), "utf8")
    print(path)
