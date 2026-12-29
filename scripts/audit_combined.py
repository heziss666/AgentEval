"""Read-only evidence replay and one current audit. No inference calls or scoring writes."""

import csv
import hashlib
import json
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from agenteval import (
    benchmark as b,
    artifacts,
    clarify,
    design_review,
    judge_archive,
    study as s,
)
from agenteval.diagnostics import fingerprint
from agenteval.study_cases import repeat_index
from scripts import audit_taxonomy as taxonomy, qwen_audit as q
from scripts.audit330 import check, IMPACT
from scripts.reconcile330 import QUALITY, measures

BASE = Path(__file__).parent
FILES = [BASE / f"early_findings_{k}.txt" for k in ("B", "GS", "IDF", "RMT")]
PACK = s.ROOT / "data/judge-diagnostics"
DEST = s.CACHE / "combined-audit.json"
OUT = s.CACHE / "判词复核/17题合并"
MODELS = {"d": "DeepSeek", "k": "Kimi", "q": "Qwen"}
MISSING = {"P02q2", "P12q2", "P16q1"}
NATURAL = "78b844481b75ad873154dbbdd243d8075f77c75d02cab3ec989c655890b56f30"
JUDGE = {
    **taxonomy.JUDGE,
    "从证据推导结论": [
        *taxonomy.JUDGE["从证据推导结论"],
        (
            "判定与自身理由相反",
            "同一答复的解释明确主张通过或拒绝，提交的判定却相反。仅凭答复不能确定内部原因。",
            "",
        ),
    ],
}
RUBRIC = {
    **taxonomy.RUBRIC,
    "交付范围与完成标准": [
        *taxonomy.RUBRIC["交付范围与完成标准"],
        (
            "组内门槛重复或冲突",
            "单项允许部分达成，但组内其他必过项逐一要求全部达成，导致部分达成仍无从得到组分。",
            "",
        ),
    ],
}


def leaves(tree):
    return {
        title: dict(category=group, detail=title, definition=definition)
        for group, values in tree.items()
        for title, definition, _ in values
    }


FINDINGS = leaves(JUDGE)
FINDINGS["只核对部分要求"]["definition"] = (
    "判词只覆盖部分对象、要件或允许的表达方式，却据此对整条条件作出判定。"
)
RISKS = leaves(RUBRIC)


def parse(files=FILES):
    facts, verdicts, rules, pending = {}, {}, {}, {}
    for f in files:
        for n, line in enumerate(f.read_text("utf-8-sig").splitlines(), 1):
            if not line.strip() or line.startswith("#"):
                continue
            kind, uid, *fields = [x.strip() for x in line.split("|")]
            pos = f"{f.name}:{n} {uid}"
            if kind == "C":
                check(len(fields) == 1 and fields[0] and uid not in facts, pos)
                facts[uid] = fields[0]
            elif kind == "V":
                names, grade, leaf, note = fields
                check(
                    grade in QUALITY
                    and note
                    and ((leaf in FINDINGS) if grade in "!>~:-" else not leaf),
                    pos,
                )
                for v in names.split(","):
                    rid = uid + v.strip()
                    check(rid not in verdicts and rid not in MISSING, pos)
                    verdicts[rid] = (grade, leaf, note)
            elif kind == "R":
                status, leaf, intent, problem, proposal, trigger = fields
                check(
                    uid not in rules
                    and status in ("具体建议", "待澄清", "暂无建议")
                    and ((leaf in RISKS) if status != "暂无建议" else not leaf)
                    and intent
                    and problem,
                    pos,
                )
                rules[uid] = dict(
                    status=status,
                    intent=intent,
                    problem=problem,
                    proposal=proposal,
                    trigger=trigger,
                    risk=RISKS.get(leaf),
                )
            elif kind == "H":
                check(uid not in pending and len(fields) == 3, pos)
                pending[uid] = fields
            else:
                raise ValueError(pos)
    return facts, verdicts, rules, pending


def original_docs():
    """Replay the frozen plan with a read-only DB, including the original supplement cut-off."""
    root = s.ROOT / "data/local"
    plan = s.read(q.ROOT / "plan.json")
    check(b.digest(plan) == q.PLAN, "原件清单不符")
    out = {}
    with closing(
        sqlite3.connect((root / "eval.sqlite3").as_uri() + "?mode=ro", uri=True)
    ) as db:
        for entry in plan:
            run = entry["run"]
            snapshot, checksum = db.execute(
                "select snapshot,checksum from run where id=?", (run,)
            ).fetchone()
            task = json.loads(snapshot)
            docs = artifacts.thaw(root / "archive" / run, checksum)
            for body, first, digest in db.execute(
                """select p.payload,p.first_score,p.checksum from supplement p join assessment a on p.first_score=a.id
                where p.run=? and a.rowid <= (select rowid from assessment where id=? and run=?)""",
                (run, entry["version"], run),
            ):
                rec = json.loads(body)
                check(b.digest([run, first, rec]) == digest, "补收摘要不符")
                for name, row in rec.items():
                    if row["method"] != "excluded-build":
                        check(name not in docs, run)
                        docs[name] = row["text"]
            check(
                b.digest(task) == entry["task"]
                and b.digest(list(docs.items())) == entry["docs"],
                run,
            )
            out[(entry["key"], entry["agent"])] = (run, task, docs)
    check(len(out) == 18, "原件运行不全")
    return out


def natural_votes(nat, task, docs):
    sid, key = nat["id"], nat["criterion"]
    anon = sid.startswith("H")
    folder = q.ROOT if anon else q.ROOT / "seven"
    group, item = next(
        (g, i) for g in task["groups"] for i in g["items"] if i["id"] == key
    )
    sent = (
        {f"part-{i}": text for i, text in enumerate(docs.values(), 1)} if anon else docs
    )
    digest = b.digest([(task, group, item), list(sent.items())])
    check(nat["en"] == item["text"], sid)
    votes = {}
    for slug, model in s.MODELS.items():
        values = []
        for i, actual in enumerate(nat[model], 1):
            if model == "Qwen":
                archive = s.read(folder / f"round{i}" / (sid + ".json"))
                value = nat["q_details"][i - 1]
                check(q.verdict(value) == actual, sid + " 千问原建议")
            else:
                archive = s.read(
                    q.ROOT.parent / "natural51-v1" / slug / f"{i}-{sid}.json"
                )
                value = nat[model + "_details"][i - 1]["value"]
                check(value["decision"] == actual, sid)
            check(
                archive["input"] == digest and archive["value"] == value,
                f"{sid} {model} {i} 原件证据不符",
            )
            values.append(dict(value, decision=actual))
        votes[model] = values
    return votes


def full_votes():
    root = PACK / "full-v1"
    full = s.read(root / "cases.json")
    rows = {m: s.read(root / (m + ".json"))["rows"] for m in s.MODELS}
    index = repeat_index(s.read(PACK / "full-v1-repeat/verified.json"), full, rows)
    check(index, "双轮副本索引缺失或已过期")
    result = {}
    for u, c in full.items():
        req = c["request"]
        check(fingerprint(req) == c["input_hash"], u)
        result[u] = {
            name: [
                index["repair"][u] if m == "qwen" and u == "VN09" else rows[m][u],
                index["second"][m][u],
            ]
            for m, name in s.MODELS.items()
        }
    return full, result


def evidence(value, docs, key):
    """Return the actual source lines. Archive refs such as part-1 are one-based."""
    refs = []
    for ev in value.get("evidence", []):
        name = ev["file"]
        index = (
            int(name[5:]) - 1 if name.startswith("part-") else list(docs).index(name)
        )
        lo, hi = ev["line_start"], ev["line_end"]
        lines = list(docs.values())[index].splitlines()
        check(
            0 <= index < len(docs)
            and 1 <= lo <= hi <= len(lines)
            and ev["quote"] in "\n".join(lines[lo - 1 : hi]),
            key + " 引文不符",
        )
        refs.extend([[f"{index}.{n}", lines[n - 1]] for n in range(lo, hi + 1)])
    original_refs = []
    if value.get("citation_issues") and value.get("response_ids"):
        meta, body = judge_archive.read(value["response_ids"][-1], key, docs)
        obj = json.loads(json.loads(body)["choices"][0]["message"]["content"])
        check(obj["decision"] == value["decision"] and obj["criterion_id"] == key, key)
        original_refs = obj["refs"]
        for loc in original_refs:
            i, n = map(int, loc.split(":"))
            lines = list(docs.values())[i].splitlines()
            if 0 <= i < len(docs) and 1 <= n <= len(lines) and lines[n - 1].strip():
                pair = [f"{i}.{n}", lines[n - 1]]
                if pair not in refs:
                    refs.append(pair)
    return refs, original_refs


def origin(c, nat, checked, confirmed):
    if not nat:
        return "实验预设 · " + (
            "人工盲评一致" if c.get("blind") == c["expected"] else "盲评存疑，助手补评"
        )
    if c["uid"] in confirmed:
        return "用户二次复核"
    if c["uid"] in checked:
        return "人工复核"
    return "人工盲评"


def add_early(data):
    facts, findings, rules, pending = parse()
    originals = original_docs()
    full, repeats = full_votes()
    snapshot = s.read(s.CACHE / "natural.json")
    natural = {v["id"]: v for v in snapshot["rows"]}
    check(
        b.digest({uid: r["post"] for uid, r in natural.items()}) == NATURAL
        and len(natural) == 51,
        "冻结参考不符",
    )
    check(set(facts) == set(natural) | set(full), "样本不齐")
    checked = {x["id"] for x in s.read(s.CACHE / "review2.json")["rows"] if x["review"]}
    checked.update(
        x["id"]
        for x in s.read(s.CACHE / "review7.json")["answers"]
        if x["step"] == "user_confirmed_after_unblinding"
    )
    confirmed = {"H01", *snapshot["revision"]["confirmed"]}
    missing = []
    seen = set()
    dims = {c["criterion"]: c["dimension"] for c in full.values()}
    for task_id in "BGIDRMSFT":
        page = s.build(task_id)
        check(page["doubleReady"], task_id)
        t = page["tasks"][task_id]
        groups = {i["id"]: (g, i) for g in page["groups"] for i in g["items"]}
        for c in page["cases"]:
            if c["kind"] not in ("原件复核", "完整副本"):
                continue
            u, key = c["uid"], c["key"]
            nat = natural.get(u)
            check(u not in seen and c["expected"] in s.VALID, u)
            seen.add(u)
            agent = nat["agent"] if nat else full[u]["source"]["agent"]
            agent = {"codex": "Codex", "dsh": "DSH"}[agent.lower()]
            run, task, docs = originals[task_id, agent.lower()]
            check(run == t["runs"][int(agent == "DSH")]["id"], u + " 运行不同")
            group, item = groups[key]
            if nat:
                values = natural_votes(nat, task, docs)
                check(nat["post"] == c["expected"] and nat["criterion"] == key, u)
            else:
                values = repeats[u]
                f = full[u]
                check(
                    f["source"]["run"] == run
                    and f["request"]["item"]["text"] == item["text"]
                    and f["request"]["group"]["question"] == group["question"]
                    and f["request"]["task"]["prompt"] == task["prompt"],
                    u,
                )
                docs = f["request"]["docs"]
            if key not in data["criteria"]:
                data["criteria"][key] = dict(
                    uid=u,
                    key=key,
                    title=c["title"],
                    task=t["title"],
                    context=t["goal"],
                    group=group["question"],
                    groupCN=group["cn"],
                    weight=group["weight"],
                    item=item["text"],
                    cn=item["zh"],
                    dim=dims.get(key, ""),
                    **rules.pop(key),
                )
            g = data["criteria"][key]
            source = "原件" if nat else "副本"
            version = (
                "原件"
                if nat
                else ("positive" if c["expected"] == "PASS" else "negative")
            )
            code = "early-" + u
            tag = origin(c, nat, checked, confirmed)
            refs = {}
            if not nat:
                for addr in [*f["anchors"], ":".join(map(str, f["delta"]))]:
                    fi, ln = map(int, addr.split(":"))
                    refs[f"{fi}.{ln}"] = list(docs.values())[fi].splitlines()[ln - 1]
            for sh, model in MODELS.items():
                check(len(values[model]) == 2, u)
                for rnd, v in enumerate(values[model], 1):
                    rid = f"{u}{sh}{rnd}"
                    actual = v["decision"]
                    check(
                        actual == c["votes"][model][rnd - 1]["decision"],
                        rid + " 交付判定和核查记录不同",
                    )
                    if actual not in s.VALID:
                        check(rid in MISSING and actual == "ERROR", rid)
                        missing.append(
                            dict(
                                id=rid,
                                uid=u,
                                key=key,
                                source=source,
                                agent=agent,
                                judge=model,
                                round=rnd,
                                note="请求或回包未通过校验，没有可复核的有效判定。",
                                attempts=v.get("attempts", []),
                            )
                        )
                        continue
                    grade, detail, note = findings.pop(rid)
                    hit = c["expected"] == actual
                    check(grade != "+" or hit, rid + " 结论不符不能判依据成立")
                    links, requested = evidence(v, docs, key)
                    refs.update(links)
                    check(v.get("reason") and c["votes"][model][rnd - 1]["cn"], rid)
                    data["rows"].append(
                        dict(
                            id=rid,
                            code=code,
                            key=key,
                            uid=g["uid"],
                            sample=u,
                            source=source,
                            judge=model,
                            round=rnd,
                            expected=c["expected"],
                            origin=tag,
                            actual=actual,
                            hit=hit,
                            grade=grade,
                            tags=[detail] if detail else [],
                            note=note,
                            impact=IMPACT.get(grade, "须明确评分条件的解释边界"),
                            state="助手核查",
                            reason=v["reason"],
                            zh=c["votes"][model][rnd - 1]["cn"],
                            refs=links,
                            issues=v.get("citation_issues") or {},
                            rawRefs=requested,
                            response=v.get("response_ids", []),
                            supplement=(u == "VN09" and model == "Qwen" and rnd == 1),
                            finding=FINDINGS.get(detail),
                        )
                    )
            data["cases"][code] = dict(
                sample=u,
                run=run,
                agent=agent,
                version=version,
                sid=u,
                files=list(docs),
                excerpt=[dict(zh=facts[u], lines=list(refs.items()))],
                fact=facts[u],
                digest=b.digest(list(docs.items())),
            )
    check(
        seen == set(facts)
        and not findings
        and not rules
        and set(pending) == set(clarify._PENDING),
        f"未对齐 {set(facts) - seen} {list(findings)} {list(rules)} {list(pending)}",
    )
    check({r["id"] for r in missing} == MISSING, "缺判记录不符")
    data["missing"] = missing
    data["pendingReviews"] = {
        uid: dict(
            key=natural[uid]["criterion"] if uid in natural else full[uid]["criterion"],
            title=x[0],
        )
        for uid, x in pending.items()
    }


def stats(rows):
    counts = measures(rows)
    counts["可核查问题"] = sum(bool(r["finding"]) for r in rows)
    counts["符合参考但依据有问题"] = sum(r["hit"] and bool(r["finding"]) for r in rows)
    return counts


def build():
    data = s.audit_payload("results")
    check(
        data.get("revision", {}).get("taxonomy") == 1 and len(data["rows"]) == 330,
        "请先核对已复审的判词归档",
    )
    add_early(data)
    rows, criteria, cases = data["rows"], data["criteria"], data["cases"]
    check(
        len(rows) == 813
        and len({r["id"] for r in rows})
        == len({(r["code"], r["judge"], r["round"]) for r in rows})
        == len(rows),
        "重复或缺少有效记录",
    )
    check(len(cases) == 160 and {r["code"] for r in rows} == set(cases), "样本不一致")
    check(
        len(criteria) == 109
        and {r["key"] for r in rows} == set(criteria)
        and len({k.split(".")[0] for k in criteria}) == 17,
        "条件不一致",
    )
    check(
        Counter(r["source"] for r in rows) == {"原件": 447, "副本": 366}, "来源不一致"
    )
    check(
        Counter(r["judge"] for r in rows)
        == {"DeepSeek": 272, "Kimi": 272, "Qwen": 269},
        "模型数不一致",
    )
    for g in criteria.values():
        g["dim"] = g["dim"].removeprefix("交付")
        check(bool(g["risk"]) == (g["status"] != "暂无建议"), g["key"])
    check(
        Counter(g["dim"] for g in criteria.values() if g["dim"])
        == dict.fromkeys(
            ["证据充分性", "部分满足", "隐含关联", "等价表达", "矛盾证据"], 6
        ),
        "维度未对齐",
    )
    for r in rows:
        if r["finding"]:
            r["finding"] = FINDINGS[r["finding"]["detail"]]
        check(
            bool(r["finding"]) == (r["grade"] in "!>~:-")
            and r["hit"] == (r["actual"] == r["expected"]),
            r["id"],
        )
    reviews = clarify.reference_reviews()
    check(
        set(reviews) == {"B01F", "VH17", "VH18"}
        and cases["01F"]["sid"] == "b0b59a188993bd09",
        "补审版本不符",
    )
    for sid, review in reviews.items():
        code, key = ("01F", "P.05.03") if sid == "B01F" else ("early-" + sid, "T.05.04")
        check(
            {(r["key"], r["expected"]) for r in rows if r["code"] == code}
            == {(key, {"通过": "PASS", "不通过": "FAIL"}[review["label"]])},
            sid + " 补审参考存在分歧",
        )
        cases[code]["referenceReview"] = dict(
            review,
            relation="与冻结参考一致",
            shared=sid != "B01F",
            name={"VH18": "甲", "VH17": "乙"}.get(sid, ""),
        )
    packet = clarify.pending()
    check(
        {p["key"] for p in data["pendingReviews"].values()}
        == {c["id"] for c in packet["cards"]},
        "补审题不符",
    )
    raw = (
        s.CACHE / "判词复核/人工补审4题/AgentEval-补审4题-已完成4题.json"
    ).read_bytes()
    check(
        hashlib.sha256(raw).hexdigest()
        == "d73c18ed3b85b286800820700db868ab4b56ad0d744c8bce3b2e6bd176a36280",
        "四题答卷有变",
    )
    answers = design_review.reviewed(json.loads(raw), packet)
    notes = {
        "H15": "账簿第 26 行记有 4 月 29 日酒店刷卡 210 美元。4 月银行流水没有对应扣款，附件没有 5 月流水，无法确认是否从本账户延迟扣款。人工接受附条件的平衡说明，冻结参考要求两边直接列示相同调整余额。分歧保留。",
        "VN03": "R-41 对应 H，表示当前调派足够。人工按登记表还原后的含义判断。",
        "VN10": "人工对信息完整性保留意见，未作通过或不通过的选择。不会将其记为与参考相反。",
        "VH14": "补充核对发现，报告还列出 4,796.56 点的起点和 25.4% 的最大回撤，未直接列出低点或年末点位。仅记录人工结论与参考一致，未推定对所有可推算写法都不接受。",
    }
    data["reviewRequests"] = data.pop("pendingReviews")
    for uid, item in data["reviewRequests"].items():
        code = "early-" + uid
        ans = answers[item["key"]]
        options = {(r["key"], r["expected"]) for r in rows if r["code"] == code}
        check(
            len(options) == 1 and next(iter(options))[0] == item["key"],
            "补审样本未对齐",
        )
        expected = {"PASS": "通过", "FAIL": "不通过"}[next(iter(options))[1]]
        relation = (
            "人工保留意见"
            if ans["label"] == "有歧义"
            else "与冻结参考一致"
            if ans["label"] == expected
            else "与冻结参考不同"
        )
        cases[code]["referenceReview"] = dict(
            ans, relation=relation, clarification=notes[uid]
        )
    data["pendingReviews"] = {}
    data["stats"] = {
        src: {
            m: stats(
                [
                    r
                    for r in rows
                    if (m == "所有" or m == r["judge"])
                    and (src == "全部" or src == r["source"])
                ]
            )
            for m in [*MODELS.values(), "所有"]
        }
        for src in ["全部", "原件", "副本"]
    }
    data["revision"] = dict(merged=True, taxonomy=1, sourceHash=s.audit_sources())
    check(data["revision"]["sourceHash"], "缺合并输入")
    return data


def export_table(name, headers, rows):
    with (OUT / (name + ".csv")).open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(headers)
        writer.writerows(rows)


def export(data):
    rows, criteria, cases = data["rows"], data["criteria"], data["cases"]
    OUT.mkdir(parents=True, exist_ok=True)
    label = {"PASS": "通过", "FAIL": "不通过"}
    export_table(
        "逐条判词",
        "记录 题目 条件 条件含义 来源 样本 维度 交付者 运行 参考来源 参考 评委 轮次 判定 符合参考 依据核查 主类 子类 判词中文 原判词 引文定位和原文 交付核对 复核意见 影响 状态 人工补审交付".split(),
        (
            [
                r["id"],
                g["task"],
                r["key"],
                g["cn"],
                r["source"],
                c.get("sample", r["code"]),
                g["dim"] if r["source"] == "副本" else "",
                c["agent"],
                c["run"],
                r["origin"],
                label[r["expected"]],
                r["judge"],
                r["round"],
                label[r["actual"]],
                "是" if r["hit"] else "否",
                QUALITY[r["grade"]],
                f.get("category"),
                f.get("detail"),
                r["zh"],
                r["reason"],
                "\n".join(f"{loc}　{line}" for loc, line in r["refs"]),
                c["fact"],
                r["note"],
                r["impact"],
                r["state"],
                c.get("referenceReview", {}).get("label"),
            ]
            for r in rows
            for c, g, f in [(cases[r["code"]], criteria[r["key"]], r["finding"] or {})]
        ),
    )
    export_table(
        "原题条件",
        "条件 题目 原文 中文 组问题 组权重 结论 主类 子类 意图 潜在问题 建议 依据 关联记录".split(),
        (
            [
                k,
                g["task"],
                g["item"],
                g["cn"],
                g["groupCN"],
                g["weight"],
                g["status"],
                f.get("category"),
                f.get("detail"),
                g.get("intent"),
                g.get("problem"),
                g.get("proposal"),
                g.get("trigger"),
                "、".join(r["id"] for r in rows if r["key"] == k),
            ]
            for k, g in sorted(criteria.items())
            for f in [g["risk"] or {}]
        ),
    )
    export_table(
        "缺失判定",
        "记录 条件 样本 评委 轮次 说明".split(),
        (
            [m[k] for k in ("id", "key", "uid", "judge", "round", "note")]
            for m in data["missing"]
        ),
    )
    export_table(
        "归因分类",
        "主类 子类 定义 评委 有问题 其中符合参考 判词记录".split(),
        (
            [
                f["category"],
                leaf,
                f["definition"],
                model,
                len(items),
                sum(x["hit"] for x in items),
                "、".join(x["id"] for x in items),
            ]
            for leaf, f in FINDINGS.items()
            for model in MODELS.values()
            for items in [
                [
                    r
                    for r in rows
                    if (r.get("finding") or {}).get("detail") == leaf
                    and r["judge"] == model
                ]
            ]
        ),
    )
    export_table(
        "设计问题分类",
        "主类 子类 定义 具体建议 待澄清 条件编号".split(),
        (
            [
                f["category"],
                leaf,
                f["definition"],
                sum(x["status"] == "具体建议" for x in items),
                sum(x["status"] == "待澄清" for x in items),
                "、".join(x["key"] for x in items),
            ]
            for leaf, f in RISKS.items()
            for items in [
                [
                    g
                    for g in criteria.values()
                    if (g.get("risk") or {}).get("detail") == leaf
                ]
            ]
        ),
    )
    export_table(
        "分来源统计",
        ["来源", "评委", *data["stats"]["全部"]["所有"]],
        (
            [src, m, *cnt.values()]
            for src, models in data["stats"].items()
            for m, cnt in models.items()
            if m != "所有"
        ),
    )
    tmp = DEST.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), "utf8")
    tmp.replace(DEST)


def write_report(data):
    rows, criteria = data["rows"], data["criteria"]
    report = [
        "# 17 题判词与原题评分条件核查",
        "",
        "覆盖 17 道职业任务中抽查的 109 条原子条件，未抽查的条件不在分母中。原件 99 项，其中 48 项每位评委判一轮、51 项判两轮。实验副本 61 份，每位评委各判两轮，B29 共用反例只算一份。仅纳入当前完整版本。原件以当时归档的最终参考为准，副本以实验设计者预设为准。",
        "",
        "共核查 813 条有效判词，含原件 447 条、副本 366 条。另有 3 个 Qwen 原件位置未通过校验（P02 第 2 轮、P12 第 2 轮、P16 第 1 轮）。未计为判错或补成零分。不同轮数和定向抽样会影响占比，不能外推为全题库正确率或模型排名。",
        "",
        "## 结论和依据分开看",
        "",
        "同一份判词只计一个主要问题。误放、误拒均相对于冻结参考，可能涉及解释分歧。主要归因错误是依据有问题的子集。",
        "",
        "|来源|评委|符合参考 / 有效|误放 / 参考拒绝|误拒 / 参考通过|依据有问题 / 有效|符合参考但依据有问题 / 符合参考|其中主要原因说错|解释分歧|待核实|",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for source, models in data["stats"].items():
        for model in MODELS.values():
            v = models[model]
            report.append(
                f"|{source}|{model}|{v['符合参考']}/{v['判词数']}|{v['误放']}/{v['参考拒绝']}|{v['误拒']}/{v['参考通过']}|{v['可核查问题']}/{v['判词数']}|{v['符合参考但依据有问题']}/{v['符合参考']}|{v['符合参考且主要归因错误']}|{v['条件解释分歧']}|{v['存在争议']}|"
            )
    count = Counter(r["grade"] for r in rows)
    report += [
        "",
        "## 判词问题按主要原因归类",
        "",
        " · ".join(f"{name} {count[code]}" for code, name in QUALITY.items())
        + "。存在争议的 3 条是同一份 B44 原件的判词，三份答复均存在，和缺失判定分开。",
        "",
        "|主要问题|DeepSeek|Kimi|Qwen|",
        "|---|---:|---:|---:|",
    ]
    for category in JUDGE:
        report.append(
            "|"
            + category
            + "|"
            + "|".join(
                str(
                    sum(
                        r["judge"] == m
                        and (r["finding"] or {}).get("category") == category
                        for r in rows
                    )
                )
                for m in MODELS.values()
            )
            + "|"
        )
    report += [
        "",
        "- [报告缺了什么](http://127.0.0.1:8527/?audit=results&criterion=F.03.02)　DeepSeek 首轮拒绝正确，却说整份差异报告缺失。实际已有报告，缺的是差异类型标记。按这个理由返工会改错地方。",
        "- [名单按什么排序](http://127.0.0.1:8527/?audit=results&criterion=S.09.02)　三家两轮对 VH01 都判对，但引用没覆盖第 43 行真正决定排序的规则。这里只能认定引文不足，不能推断评委没看过。",
        "- [债券收益比较](http://127.0.0.1:8527/?audit=results&criterion=R.07.03)　Qwen 首轮理由明确主张通过，最终却拒绝，第二轮通过。答复内部矛盾可以核实，模型为何生成该字段仍未知。",
        "",
        "## 原题 Atomic Rubric 的潜在设计问题",
        "",
        "按题目和条件编号去重。同一条标准在原件、副本和多轮中出现也只统计一次。下表不含暂无建议的条件。建议未验证，不改条件、判定、参考或成绩。",
        "",
        "|类别|具体建议|待澄清|涉及条件|",
        "|---|---:|---:|---|",
    ]
    for category in RUBRIC:
        keys = sorted(
            k
            for k, g in criteria.items()
            if (g["risk"] or {}).get("category") == category
        )
        statuses = Counter(criteria[k]["status"] for k in keys)
        report.append(
            f"|{category}|{statuses['具体建议']}|{statuses['待澄清']}|{'、'.join(keys)}|"
        )
    report += [
        "",
        "[迁移指南的四选三](http://127.0.0.1:8527/?audit=rules&criterion=F.10.05)　当前条件允许四类中覆盖三类，但同组前四条逐项要求四类全部满足。仅覆盖三类可以满足本项，仍然拿不到组分。应把组内门槛风险和评委是否正确理解单项分开。",
        "",
        "## 人工核查的范围",
        "",
        "26 条判词有直接人工复审记录。另一次[两题补审](http://127.0.0.1:8527/?audit=results&human=reference)确认了 3 份交付的标签。索赔说明不通过，文档分析表甲不通过、乙通过。共用评语只解释甲。三项都与冻结参考一致，不能因此把相应判词都记作人工已审。",
        "",
        "第二次四题补审已收齐。烟情调派通过、股指回撤不通过，两项与参考一致。事发地邮编保留歧义。银行对账人工接受附条件的平衡说明，冻结参考为不通过。账簿第 26 行有酒店刷卡 210 美元，四月银行流水无对应扣款，也没有五月流水，不能确认后续结算。两份补审合计 7 份交付，5 份一致、1 份不同、1 份保留意见。均不改变原统计。",
        "",
        "[评分条件专项复审](http://127.0.0.1:8527/?audit=design)另行判断条件本身的设计。与交付补审分别记录，不将交付是否满足条件直接解释为条件有无缺陷。",
        "",
        "运行 `python -X utf8 -m scripts.audit_combined` 可离线重建统计。判词核查记录、原题条件、分类、缺失明细和分来源汇总在 `.local/reading/判词复核/17题合并/`，页面读取 `.local/reading/combined-audit.json`。",
    ]
    (s.ROOT / "docs/audit17.md").write_text("\n".join(report) + "\n", "utf8")


if __name__ == "__main__":
    payload = build()
    export(payload)
    write_report(payload)
    print(
        len(payload["rows"]),
        "条有效判词",
        len(payload["criteria"]),
        "条条件",
        len(payload["missing"]),
        "个缺判",
        len(payload["pendingReviews"]),
        "条待补审交付",
    )
