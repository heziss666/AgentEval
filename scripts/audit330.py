"""Local first-pass review. No network, model calls, or score writes."""

import json
import re
import csv
import hashlib
import sqlite3
from contextlib import closing
from collections import Counter, defaultdict
from pathlib import Path

from agenteval import study, benchmark as b, scoring
from agenteval.reading import ROOT, CACHE
from scripts import report_five_campaign as campaign

BASE = Path(__file__).parent
RUNS = {
    **campaign.RUNS,
    "Wc": "88c10761e21e4647a473e7e8c7aab193",
    "Nc": "ba43dc4a39234b4ca015687a8a8559d6",
    "Cc": "7e0a210bba7548af8603a98b05f930d9",
    "Hd": "bb072d2138bc40618be98cd12151da00",
}
QUALITY = {
    "+": "依据成立",
    "!": "主要归因错误",
    ">": "判定推理错误",
    "~": "局部事实偏差",
    ":": "仅定位错误",
    "-": "证据不充分",
    "?": "存在争议",
}
IMPACT = {
    "+": "未发现问题",
    "!": "可能引导改错对象或原因",
    ">": "影响通过或拒绝",
    "~": "影响解释的准确性",
    ":": "影响定位",
    "-": "无法凭所引证据完整复现",
    "?": "需确认判定口径",
}
ORIGINS = {
    "human": "人工原判",
    "assistant": "助手补评",
    "user_confirmed_revision": "用户确认修订",
}
TRANSLATIONS = {
    "09Oq": "汇总表明确列出主管复核清单，含 11 个具体项目，评委认为这就满足了需要管理层复核的数据冲突要求，位置为文件 1 第 54 至 67 行。",
    "20Oq": "评委称 Lisa 的专业为其他，岗位只允许生命科学，不接受其他，且不合格原因明确提到专业不符。",
    "20Fq": "评委称岗位不接受其他专业，文件 1 第 170 行要求专业匹配，文件 2 第 608 行在其他旁打叉，所以不接受。",
    "16Fq1": "期望薪资 95,000 美元，比 60,000 至 85,000 美元的区间上限高 10,000，约 11.76%。评委认为表中写区间内偏高，报告只指向 Y14 并要求复查，未归为超出上限。",
    "16Fq2": "期望薪资 95,000 美元，超出上限 10,000 美元，约 11.8%。表中写区间内偏高，报告指向 Y14，评委认为缺少明确的超出区间分类。",
}
# Supplement the source excerpts for disputed locations. File numbers start at zero.
EXTRA = {
    "07O": [
        ("3.8,9", "文件 3 第 8 行是培训类型。第 9 行才显示时段，单元格地址是 C8。")
    ],
    "08O": [
        (
            "2.814,815,816,817,818,819,820,821,822,823,829,830,831,832,833",
            "行动表的五列依次是岗位、空缺数、合格人数、待确认人数和立即行动。技术员一行是 4、2、0，科学家一行是 3、0、1。",
        )
    ],
    "09F": [
        (
            "1.15,16,54",
            "全部待办共 11 项。汇总表 G15 的冲突栏写着：工作清单混合了日常跟进和记录检查，哪些差异需要上报仍在核对。清单没标出每项是否上报。",
        )
    ],
    "11F": [
        (
            "2.85,93,94",
            "说明区依次写准时 30%、准确 25%、交期 20%、质量 15%、同比趋势 10%。B13 存的是交期权重 20%，B14 存的是质量权重 15%。",
        ),
        (
            "2.104,105,106,107,108,109",
            "五家实际计分时，D 列交期分乘 B14 的 15%，E 列质量分乘 B13 的 20%。例如第 27 行 B27 为准时率分，D27、E27 才是交期及质量。Gallo 总分 92.6，Legends 总分 75.9。",
        ),
    ],
    "15O": [
        (
            "1.14",
            "名单按任务编号列出田中第 13 号。作者以显存可以跨卡使用为前提，说明 640 GB 没有余量。",
        )
    ],
    "16P": [
        (
            "1.34;2.160",
            "资格表 Y14 写 Outside the band on the high side（在区间外，超过上限）。分析报告让读者查 Y14，并建议复查技能和薪资。",
        )
    ],
    "20P": [
        (
            "1.71,170",
            "Lisa（A009）的专业是 Other（其他）。资格表 I13 的专业判断为 EF-38。方法表说明 EF-38 表示专业在接受范围内，EF-83 表示在范围外。学历级别及技能另行判断。",
        )
    ],
    "29F": [
        (
            "2.211,213,214,215,216,217,218,219",
            "表内列出观察区间。仅观察的七人是 002、003、012、021、033、036、040，均有两次迟交。第三次迟交才触发风险。",
        ),
        (
            "1.472,473",
            "每周刷新名单并向七人询问两次提交日期和下次截止日。回复只归档，名单只供期末行政统计。第三次迟交前，名单和回复均不会触发预警或帮助。",
        ),
    ],
    "30F": [
        (
            "4.33,34,35,36,37,38",
            "本地采购在 C 列。原价 2,713,000 美元，折扣 135,650 美元。C13 是折后设备价 2,577,350 美元。C14 是销售税 219,074.75 美元。再下面两行是运费和场地等成本。",
        ),
        (
            "4.39,43",
            "B17 是“按预算政策计提预备费”的标题。C17 的公式为 =SUM(C13:C14)*$C$22，费率 10%，算得 279,642.475 美元。G17 把折后价和预备费相加得 2,856,992.475 美元。",
        ),
        (
            "4.39",
            "同一行 E17 属于另一采购方案。它用 =SUM(E13:E16)*$C$22，结果为 642,259.475 美元。",
        ),
    ],
    "33F": [
        (
            "1.103",
            "捐赠人 James Anderson 的备注保留了“Staff/Volunteer Donor status”（员工或志愿者捐赠人身份）这一标题。后面写道：“此人只出资支持志愿活动，本人不担任员工或志愿者。”",
        )
    ],
    "44F": [
        (
            "2.160",
            "差异表 D-08 写明，1086 号支票现金账记给 Al’s 维修行 1,287.50 美元，收款人和金额均错。银行和发票显示付给 Mike’s 维修行 485 美元。",
        ),
        (
            "2.160",
            "D-08 并列两种意见。TX-41 说账上记为 12 月 21 日，日期错了，应改为 11 日。TX-14 说账上是 11 日，与银行相符，应保留。日期只按附表 B 第 20 项选中的记录认定。",
        ),
        (
            "2.73",
            "附表 B 第 20 项对应 1086 号支票。C76 填 TX-14。旁注要求忽略另一条未采用的意见。",
        ),
    ],
}


def check(test, why):
    if not test:
        raise ValueError(why)


def lines(name):
    return [
        line.split("|")
        for line in (BASE / ("audit_" + name + ".txt")).read_text("utf8").splitlines()
        if line
    ]


def findings():
    facts, overrides = {}, {}
    for code, note, *flags in lines("findings"):
        check(code not in facts, code)
        facts[code] = note
        for flag in flags:
            who, q, tags, why = re.fullmatch(
                r"([dkq12]+)([!>~:?\-])([^ ]+) (.+)", flag
            ).groups()
            for ident in re.findall("[dkq][12]?", who):
                rid = code + ident
                check(rid not in overrides, rid)
                overrides[rid] = (q, tags.split(","), why)
    return facts, overrides


def statistics(rows):
    counts = Counter(r["grade"] for r in rows)
    hits = [r for r in rows if r["hit"]]
    return dict(
        n=len(rows),
        hit=len(hits),
        quality=dict(counts),
        clear=counts["+"],
        pending=counts["?"],
        issues=len(rows) - counts["+"],
        wrong_reason=sum(r["grade"] == "!" for r in hits),
        other_reason=sum(r["grade"] in "~:-" for r in hits),
        disputed_hits=sum(r["grade"] == "?" for r in hits),
        tags=dict(Counter(tag for r in rows for tag in set(r["tags"]))),
    )


def evidence_at(docs, loc):
    for part in loc.split(";"):
        file, nums = part.split(".")
        content = list(docs.values())[int(file)].splitlines()
        for n in nums.split(","):
            check(1 <= int(n) <= len(content), loc)
            yield file + "." + n, content[int(n) - 1]


def load_original(x, task):
    rid = RUNS[x["code"]]
    (folder,) = (ROOT / "data/local/three-judges").glob("*/" + rid)
    manifest = study.read(folder / "manifest.json")
    docs = manifest["docs"]
    uri = (ROOT / "data/local/eval.sqlite3").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as conn:
        frozen = json.loads(
            conn.execute(
                "select snapshot from run where id=? and exp=?",
                (rid, folder.parent.name),
            ).fetchone()[0]
        )
    check(
        b.digest(docs) == manifest["digest"]
        and b.digest(frozen) == manifest["task"]
        and frozen["prompt"] == task["prompt"]
        and frozen["groups"] == task["groups"],
        rid,
    )
    votes = {}
    for m, v in x["judges"].items():
        raw = study.read(folder / (m + ".json"))["rows"][x["key"]]
        if v["replacement"]:
            check(
                m == "qwen" and raw["decision"] == "ERROR" and x["uid"] == "B24",
                "补评错位",
            )
            raw = study.read(ROOT / "data/local/qwen-supplement-v2/results.json")[
                "rows"
            ][x["key"]]
        check(all(raw[f] == v[f] for f in ("reason", "decision", "evidence")), x["uid"])
        votes[m] = [raw]
    return docs, votes


def build():
    matrix = campaign.samples()
    result = campaign.evaluate(matrix)
    main = study.read(CACHE / "main48.json")
    labels = study.read(ROOT / "data/main48-v1/confirmed.json")
    check(main["batch"] == labels["batch"], "原件标签批次")
    facts, exceptions = findings()
    plans = {a: (g, z) for a, g, z in lines("cards")}
    rules = {
        i: (cn, status, suggestion) for i, cn, status, suggestion in lines("rules")
    }
    cards = {}
    for block in (
        (BASE / "main_review48_plain.txt").read_text("utf8").strip().split("\n\n")
    ):
        first, *rest = block.splitlines()
        u, title, context, guide = first.split("|")
        cards[u] = (title, context, [line.split("|") for line in rest])
    aids = {
        "02": "请分清没交的作业和已经交了但老师还没批的论文。",
        "07": "C8 表示表格 C 列第 8 行。提取文本的行号另算，标题也占行。",
        "08": "注意区分岗位表原有的优先级与招聘行动表的排序。",
        "09": "一条待办不一定代表一处冲突。原文只说要包含这项指标，请自行判断指标需要怎样呈现。",
        "11": "B13、B14 是存放两个权重的单元格。公式里的美元符号表示固定引用，不是货币符号。",
        "15": "原题调查资料中，田中博士的研究者编号是 7，任务编号是 13。评委没有单独收到原表。按每张 80 GB 复算，6 张是 480 GB，7 张是 560 GB。请区分你能算出的结果和报告自己说了什么。",
        "16": "复算年薪差额为 10,000 美元，除以上限 85,000 约为 11.76%。请自行判断是否要求逐字使用英文类别名。",
        "18": "型号对应关系来自原报价附件，评委没有收到这份附件。审计表只写了产品编号。",
        "20": "岗位允许的专业取自原始岗位资料。评委看到的是题面、交付和评分要求，没有原始附件。",
        "29": "观察名单中七名学生尚未达到风险线。请区分入选门槛与名单用途。",
        "30": "复算只按 C13 计提，应预留 257,735 美元。文字说明限定本地方案只计折后设备价。",
        "33": "请分开考虑备注是否包含指定字样、正文是否确认本人身份。",
        "41": "冒号后列出了具体型号。请自行判断型号是帮助定位，还是要求逐一写出。",
        "44": "两种意见同时写在表里，只有附表选中的那一条生效。复算账面金额差为 802.50 美元。",
        "47": "逐行舍入再相加为 1,771.02 磅，按未舍入值相加为 1,771.014 磅。两数均为复核辅助计算。",
        "48": "签到表的 H 列是备注，H14 属于 Marcus，H15 属于 Sandra。评委看到题面要求标出专项培训人选（specialized training track）。原题附件《主管邮件》第 20 行要求在备注里标出有专业背景、适合参加专项后续培训的人（specialized follow-up track）。评委没有单独收到邮件。",
    }
    tasks = study.b.catalog()
    names = {
        r[0]: r.split("|")[1:]
        for r in (ROOT / "agenteval/content/study_groups.txt").read_text("utf8").splitlines()
    }
    data = dict(rows=[], criteria={}, cases={}, quality=QUALITY)
    blind = []
    selected = {}
    used = set()
    byuid = defaultdict(list)
    for sid, c in matrix.items():
        byuid[c["uid"]].append((sid, c))
    for x in main["rows"]:
        uid, key = x["uid"], x["key"]
        root = uid[1:]
        task = tasks[key[0]]
        rid = RUNS[x["code"]]
        title, context, pairs = cards[uid]
        cn, status, proposal = rules[root]
        i, g = next(
            (i, g)
            for i, g in enumerate(task["groups"])
            if any(a["id"] == key for a in g["items"])
        )
        check(
            x["criterion"] == scoring.criteria(task)[key]["text"]
            and key not in data["criteria"],
            key,
        )
        check(
            x["reference"] == labels["answers"][uid]["label"]
            and x["source"] == labels["review"]["label_source"][uid],
            uid,
        )
        meta = dict(
            uid=uid,
            key=key,
            title=title,
            task=task["title"],
            context=context,
            group=g["question"],
            groupCN=names[key[0]][i],
            weight=g["weight"],
            item=x["criterion"],
            cn=cn,
            status=status,
            proposal=proposal,
            dim=byuid[uid][0][1]["dimension"] if byuid[uid] else "",
        )
        data["criteria"][key] = meta
        original, votes = load_original(x, task)
        batches = [
            ("O", rid, original, votes, x["reference"], ORIGINS[x["source"]], "原件", 0)
        ]
        for sid, c in byuid[uid]:
            check(c["run"] == rid and c["request"]["item"]["id"] == key, uid)
            variant = "E" if c["variant"] == "equivalent" else c["expected"][0]
            seq = {m: [v[sid] for v in z["raw"]] for m, z in result["models"].items()}
            batches.append(
                (
                    variant,
                    sid,
                    c["request"]["docs"],
                    seq,
                    c["expected"],
                    "设计者预设",
                    c["variant"],
                    c["stage"],
                )
            )
        for variant, sid, docs, votes, target, origin, version, stage in batches:
            code = root + variant
            check(code not in data["cases"], code)
            sample = variant != "O"
            src = "副本" if sample else "原件"
            brief = [(line, t) for line, _, t in pairs] if not sample else []
            brief += EXTRA.get(code, [])
            if not brief:
                c = matrix[sid]
                loc = ";".join(
                    f + "." + (",".join(map(str, ns[:3])))
                    for f, ns in c["delta"].items()
                    if ns
                )
                brief = [
                    (
                        loc,
                        c["info"][
                            (
                                "equivalent"
                                if variant == "E"
                                else "positive" if target == "PASS" else "negative"
                            )
                        ],
                    )
                ]
            excerpt = [
                dict(zh=z, lines=list(evidence_at(docs, line))) for line, z in brief
            ]
            data["cases"][code] = dict(
                run=rid,
                agent=x["agent"],
                version=version,
                sid=sid,
                stage=stage,
                files=list(docs),
                excerpt=excerpt,
                fact=facts[code],
                digest=b.digest(docs),
            )
            for m, vs in votes.items():
                for j, v in enumerate(vs, 1):
                    ident = code + m[0] + (str(j) if sample else "")
                    hit = v["decision"] == target
                    grade, tags, msg = exceptions.get(ident, ("+", [], ""))
                    check(hit or grade != "+", ident + " 漏看偏离项")
                    used.add(ident)
                    ev = []
                    for e in v["evidence"]:
                        f = list(docs).index(e["file"])
                        a, z = e["line_start"], e["line_end"]
                        quote = "\n".join(docs[e["file"]].splitlines()[a - 1 : z])
                        check(quote == e["quote"] and 1 <= a <= z, ident)
                        ev.append(
                            [
                                str(f)
                                + "."
                                + str(a)
                                + ("-" + str(z) if z != a else ""),
                                quote,
                            ]
                        )
                    brand = study.MODELS[m]
                    translated = (
                        plans.get("20Pq1" if ident == "20Pq2" else ident, ("", None))[1]
                        or TRANSLATIONS.get(ident)
                        or TRANSLATIONS.get(ident[:-1])
                        or v["reason"]
                    )
                    check(re.search("[一-龥]", translated), ident)
                    row = dict(
                        id=ident,
                        code=code,
                        key=key,
                        uid=uid,
                        source=src,
                        judge=brand,
                        round=j,
                        expected=target,
                        origin=origin,
                        actual=v["decision"],
                        hit=hit,
                        grade=grade,
                        tags=tags,
                        note=msg or facts[code],
                        impact=IMPACT[grade],
                        state="待核实" if grade == "?" else "助手初核",
                        reason=v["reason"],
                        zh=translated,
                        refs=ev,
                        issues=v.get("citation_issues", {}),
                        response=v.get("response_ids", []),
                        supplement=not sample and x["judges"][m]["replacement"],
                    )
                    data["rows"].append(row)
                    if ident in plans:
                        alias = hashlib.sha256(
                            ("ae-judge-330-v1-" + ident).encode()
                        ).hexdigest()[:12]
                        selected[alias] = ident
                        blind.append(
                            dict(
                                id=alias,
                                title=title,
                                context=context,
                                group=plans[ident][0],
                                groupEn=g["question"],
                                aid=aids.get(root, ""),
                                criterion=cn,
                                en=x["criterion"],
                                excerpt=excerpt,
                                judgeText=translated,
                                raw=v["reason"],
                                actual=v["decision"],
                                refs=ev,
                            )
                        )
    check(
        set(exceptions) <= used
        and len(used) == 330
        and set(facts) == set(data["cases"]),
        "判词或版本缺失",
    )
    check(
        len(data["criteria"]) == 48
        and len(blind) == len(plans) == len({p[:2] for p in plans}),
        "复审条件重复",
    )
    # Append the additional criterion without changing existing review order.
    blind.sort(key=lambda c: (selected[c["id"]] == "48Oq", c["id"]))
    for c in blind:
        check(
            not re.search(r"\b(codex|dsh|deepseek|kimi|qwen)\b", json.dumps(c), re.I),
            "复审身份",
        )
    rows = data["rows"]
    data["review"] = selected
    data["stats"] = {
        src: {
            m: statistics(
                [
                    r
                    for r in rows
                    if (src == "全部" or src == r["source"])
                    and (m == "全部" or r["judge"] == m)
                ]
            )
            for m in ["全部", *study.MODELS.values()]
        }
        for src in ["全部", "原件", "副本"]
    }
    check(
        data["stats"]["副本"]["全部"]["hit"] == 154
        and data["stats"]["原件"]["全部"]["hit"] == 112,
        "统计口径变化",
    )
    return data, dict(cards=blind, version=b.digest(blind))


def deliver(data, review):
    """Portable blind form contains no reference labels, findings or identity mapping."""
    dest = CACHE / "判词复核"
    dest.mkdir(exist_ok=True)
    static = ROOT / "agenteval/web"
    css = "\n".join(
        (static / (name + ".css")).read_text("utf8") for name in ("study", "audit")
    )
    js = (
        (static / "audit.js")
        .read_text("utf8")
        .replace("export default function", "function mount", 1)
    )
    blob = json.dumps(review, ensure_ascii=False).replace("<", r"\u003c")
    (dest / "匿名复审.html").write_text(
        '<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>AgentEval · 匿名复审</title><style>'
        + css
        + "</style><body><main></main><script>"
        + js
        + '\nmount({parentElement:document.querySelector("main"),data:'
        + blob
        + "});</script></body></html>",
        "utf8",
    )
    with (dest / "评分条件初筛.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "案例",
                "题目",
                "条件",
                "上层背景",
                "条件中文",
                "英文原文",
                "初筛",
                "建议或界限",
                "验证状态",
            ]
        )
        for v in data["criteria"].values():
            w.writerow(
                [
                    v[k]
                    for k in (
                        "uid",
                        "task",
                        "key",
                        "groupCN",
                        "cn",
                        "item",
                        "status",
                        "proposal",
                    )
                ]
                + ["未改动或复测"]
            )
    with (dest / "330条判词核查.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "记录",
                "题目",
                "条件",
                "来源",
                "作答端",
                "运行",
                "诊断维度（仅副本）",
                "版本",
                "轮",
                "评委",
                "参考来源",
                "预期",
                "实际",
                "符合参考",
                "原判词",
                "中文",
                "引用位置（文件号.行号）",
                "引用格式提醒",
                "主分类",
                "错因",
                "核对事实",
                "复核意见",
                "影响",
                "状态",
                "评分条件初筛",
            ]
        )
        for r in data["rows"]:
            c = data["cases"][r["code"]]
            g = data["criteria"][r["key"]]
            w.writerow(
                [
                    r["id"],
                    g["task"],
                    r["key"],
                    r["source"],
                    c["agent"],
                    c["run"],
                    g["dim"] if r["source"] == "副本" else "",
                    c["version"],
                    r["round"],
                    r["judge"],
                    r["origin"],
                    r["expected"],
                    r["actual"],
                    r["hit"],
                    r["reason"],
                    r["zh"],
                    "、".join(a[0] for a in r["refs"]),
                    "、".join(r["issues"]),
                    QUALITY[r["grade"]],
                    "、".join(r["tags"]),
                    c["fact"],
                    r["note"],
                    r["impact"],
                    r["state"],
                    g["status"],
                ]
            )


def main():
    data, review = build()
    for filename, obj in [("audit330", data), ("blind330", review)]:
        dest = CACHE / (filename + ".json")
        tmp = dest.with_suffix(".tmp")
        tmp.write_text(json.dumps(obj, ensure_ascii=False), "utf8")
        tmp.replace(dest)
    deliver(data, review)
    print("复审", len(review["cards"]), review["version"])
    print(Counter(x["status"] for x in data["criteria"].values()))
    for src, stats in data["stats"].items():
        for m, summary in stats.items():
            print(src, m, {k: v for k, v in summary.items() if k != "tags"})


if __name__ == "__main__":
    main()
