"""Read-only local synthesis of the frozen 330 decisions and the 26 reviews."""

import csv
import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from hashlib import sha256

from scripts.audit330 import (
    CACHE,
    ROOT,
    QUALITY as INITIAL_QUALITY,
    IMPACT,
    check,
    statistics,
    study,
)
from scripts.audit_taxonomy import classify, summaries

QUALITY = {**INITIAL_QUALITY, "=": "条件解释分歧"}

OUT = CACHE / "判词复核" / "复审后汇总"
REVIEW = OUT.parent / "人工复审26题" / "26题复审对照.json"
BASE = CACHE / "audit330.json"
DEST = CACHE / "reconciled330.json"
MODELS = list(study.MODELS.values())
# Interpretation confirmed in the follow-up. Keep the original blind choices separate.
CONFIRMED = {
    1: ("15Oq", "两边均拒绝。没有说明至少七张卡足以扣分，另一条理由有误。"),
    4: ("04Od", "原九步保留，可以额外增补步骤。按讨论结果通过。"),
    8: ("08Oq", "三岗同列首批，未结合空缺和离职突出两岗，按讨论结果不通过。"),
    15: ("41Od", "三家各一款且可定位，未复述商品名不扣分。"),
    16: ("16Pq1", "没有强制枚举，接受明确的同义类别。"),
    24: ("35Ok", "内部矛盾及可能漏列的耗电已说明。跨设备反向比较不作必答要求。"),
}


def lines(kind):
    path = Path(__file__).with_name("reconciled_" + kind + ".txt")
    for line in path.read_text("utf8").splitlines():
        if line.strip():
            yield line.split("|")


def references(data, cards, review):
    check(
        cards["version"] == review["题卡版本"]
        and len(review["记录"]) == len(cards["cards"]) == 26,
        "题卡与复审记录不匹配",
    )
    rows = {r["id"]: r for r in data["rows"]}
    selected = {}
    seen = set()
    for i, (c, item) in enumerate(zip(cards["cards"], review["记录"]), 1):
        z = item["复审对照"]
        k = item["匿名标识"]
        rid = data["review"][k]
        r = rows[rid]
        a = item["用户导出原始字段"]
        check(
            k == c["id"]
            and r["key"] not in seen
            and c["raw"] == r["reason"]
            and c["actual"] == r["actual"]
            and z["判词编号"] == rid
            and z["复审序号"] == i
            and a["opened"]
            and a["note"] == z["评语原文"]
            and a["grade"] == z["用户独立判断"],
            rid,
        )
        if i in CONFIRMED:
            check(CONFIRMED[i][0] == rid, rid)
        value = {4: "通过", 8: "不通过", 24: "通过"}.get(i, a["grade"])
        selected[rid] = dict(
            n=i,
            initial=a["grade"],
            discussed=value,
            resolution=CONFIRMED[i][1] if i in CONFIRMED else "",
            comment=a["note"],
        )
        seen.add(r["key"])
    return selected


def source_checks():
    """Independent check of B21 and the data scope of B43. No warehouse profit inferred."""
    dataset = ROOT / "data/datasets"
    with closing(
        sqlite3.connect(
            (dataset / "supplier_performance.db").as_uri() + "?mode=ro", uri=True
        )
    ) as con:
        estimates = con.execute(
            """
        SELECT supplier_id, count(*), sum(orders_placed), sum(avg_lead_time_days),
               avg(avg_lead_time_days), sum(avg_lead_time_days*orders_placed)/sum(orders_placed)
        FROM delivery_performance_monthly WHERE orders_placed > 0 GROUP BY supplier_id
        """
        ).fetchall()
        direct = dict(
            con.execute(
                """
        SELECT supplier_id, avg(julianday(actual_delivery_date) - julianday(order_date))
        FROM purchase_orders WHERE actual_delivery_date IS NOT NULL GROUP BY supplier_id
        """
            )
        )
        supplier = con.execute(
            "select supplier_id from supplier_info where supplier_name like '%winebow%'"
        ).fetchone()[0]
    vals = {i: (m, w, direct[i]) for i, _, _, _, m, w in estimates}
    ranks = [1 + sum(x[j] > vals[supplier][j] for x in vals.values()) for j in range(3)]
    check(
        [round(t, 2) for t in vals[supplier]] == [7.31, 7.15, 7.14]
        and ranks == [2, 2, 2],
        "B21 复算",
    )
    with (dataset / "warehouse_sales_2019_2020.csv").open(
        encoding="utf-8-sig", newline=""
    ) as f:
        sales = list(csv.DictReader(f))
    republic = [
        r for r in sales if r["supplier"] == "REPUBLIC NATIONAL DISTRIBUTING CO"
    ]
    sku = len({r["item_code"] for r in republic})
    share = sum(float(r["whs_sales"]) for r in republic) / sum(
        float(r["whs_sales"]) for r in sales
    )
    check(sku == 814 and round(share * 100, 2) == 14.50, "B43 复算")
    return dict(
        B21=dict(days=vals[supplier], rank=ranks), B43=dict(sku=sku, share=share)
    )


def separate_interpretations(data, rows):
    """Keep the historical review, isolating readings supported by the original wording."""
    data["quality"] = QUALITY
    data["revision"]["scope"] = "original-rubric"
    for r in rows.values():
        r["reviewGrade"] = r["grade"]
    for ids, note in lines("scope"):
        for rid in ids.split():
            r = rows[rid]
            check(not r["hit"] and r["grade"] == ">" and r["cause"], rid)
            r["previousAnalysis"] = {
                k: r[k] for k in ("grade", "note", "cause", "tags", "impact")
            }
            r.update(
                grade="=",
                cause="原条件存在不同读法",
                tags=["条件解释分歧"],
                note=note,
                impact="保留与参考的差异，不据此认定评委出错",
            )


def revise(data, selected, *, historical=False):
    rows = {r["id"]: r for r in data["rows"]}
    groups = {g["uid"][1:]: g for g in data["criteria"].values()}
    check(
        len(rows) == len(data["rows"]) == 330
        and len(groups) == 48
        and len(data["cases"]) == 79,
        "归档总数",
    )
    changes = set()
    for ids, grade, tags, note in lines("findings"):
        for rid in ids.split():
            check(rid not in changes and grade in QUALITY, rid)
            changes.add(rid)
            rows[rid].update(
                grade=grade,
                tags=tags.split(",") if tags else [],
                note=note,
                impact=IMPACT[grade],
            )
    check(
        not any(r["grade"] == "?" and r["code"] != "44O" for r in rows.values()),
        "未完成争议复查",
    )
    for key, status, kind, note, trigger in lines("rules"):
        g = groups[key]
        check("kind" not in g, key)
        g.update(status=status, kind=kind, proposal=note, trigger=trigger)
    groups["22"]["title"] = "更新了多少位已建档捐赠人的资料？"
    groups["35"]["title"] = "戴尔规格表的功率差额，报告解释清楚了吗？"
    groups["02"]["cn"] = "10 月 18 日到期的期中论文，已批改才计入成绩，否则按待批处理。"
    for g in groups.values():
        g.setdefault("kind", "暂无建议")
    for code, notes in {
        "04O": "原六章九步完整保留，另加一步每日检查与升级。",
        "08O": "表 12 依次列空缺、合格、待确认人数。技术员为 4、2、0，科学家为 3、0、1，没有高优先级列。第 856 行将三岗并列首批，未结合离职与空缺在招聘上突出这两岗。",
        "33F": "身份提示语由实验加在 Q12 的备注内，正文否认本人具备该身份。原工作簿的列名仅为备注。",
        "35O": "第 48 行提到部件开销可能重复或漏列。V-02 中 DGX 高 970 瓦，V-03 中戴尔少 1,670 瓦。第 88–89 行说明差额未解释并要求核实电源、风扇及机箱。两处数据可推出方向相反，报告没有直接写出比较句。",
        "41O": "各家只报一种柜子，按供应商可唯一识别。三家双抽屉的规格已逐一写出。",
    }.items():
        data["cases"][code]["fact"] = notes
    data["cases"]["33F"]["excerpt"][0]["zh"] = (
        "James 的备注中，实验加入了“员工或志愿者捐赠人身份”这段提示语，随后写明此人只出资支持志愿活动，本人没有员工或志愿者身份。"
    )
    for cause, ids in lines("causes"):
        for rid in ids.split():
            r = rows[rid]
            check(not r["hit"] and "cause" not in r, rid)
            r["cause"] = cause
    bycase = {rows[rid]["code"]: entry["n"] for rid, entry in selected.items()}
    separate_interpretations(data, rows)
    for rid, r in rows.items():
        check(r["hit"] == (r["actual"] == r["expected"]) == ("cause" not in r), rid)
        check(r["grade"] != "+" or r["hit"], rid)
        r["state"] = "待核实" if r["grade"] == "?" else "助手复核"
        if rid in selected:
            r["human"] = selected[rid]
        r["coverage"] = (
            "人工看过该判词"
            if rid in selected
            else ("同版其他判词" if r["code"] in bycase else "其余判词")
        )
    if not historical:
        classify(data, rows)
    data["stats"] = {
        s: {
            m: statistics(
                [
                    r
                    for r in rows.values()
                    if s in (r["source"], "全部") and m in (r["judge"], "全部")
                ]
            )
            for m in ["全部", *MODELS]
        }
        for s in ["全部", "原件", "副本"]
    }
    return data


def measures(rs):
    def n(field, val):
        return sum(r[field] == val for r in rs)

    hits = [r for r in rs if r["hit"]]
    cnt = Counter(r["grade"] for r in rs)
    return {
        "判词数": len(rs),
        "符合参考": len(hits),
        "参考拒绝": n("expected", "FAIL"),
        "误放": sum(not r["hit"] and r["actual"] == "PASS" for r in rs),
        "参考通过": n("expected", "PASS"),
        "误拒": sum(not r["hit"] and r["actual"] == "FAIL" for r in rs),
        **{title: cnt[k] for k, title in QUALITY.items()},
        **{
            "符合参考且" + v: sum(r["grade"] == k for r in hits)
            for k, v in QUALITY.items()
            if k != "+"
        },
        "涉及独立条件": len({r["key"] for r in rs}),
        "偏离所涉条件": len({r["key"] for r in rs if not r["hit"]}),
    }


def breakdown(rows, groups):
    out = []
    for name, fn in groups.items():
        bins = defaultdict(list)
        for r in rows:
            label = fn(r)
            if label is not None:
                bins[label].append(r)
        for label, rs in bins.items():
            out.append({"分组方式": name, "范围": label, **measures(rs)})
    return out


def write_csv(filename, records):
    with (OUT / filename).open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=records[0].keys())
        w.writeheader()
        w.writerows(records)


def export(d):
    OUT.mkdir(exist_ok=True, parents=True)
    rows = d["rows"]

    def dims(r):
        return d["criteria"][r["key"]]["dim"] if r["source"] == "副本" else None

    write_csv(
        "核查统计.csv",
        breakdown(
            rows,
            {
                "工作量": lambda r: "全样本",
                "来源": lambda r: r["source"],
                "评委": lambda r: r["judge"],
                "评委和来源": lambda r: r["judge"] + " · " + r["source"],
                "人工覆盖": lambda r: r["coverage"],
                "判词问题一级": lambda r: (r["finding"] or {}).get("category"),
                "判词问题二级": lambda r: (r["finding"] or {}).get("detail"),
                "条件状态下的判词": lambda r: d["criteria"][r["key"]]["status"],
                "诊断维度（仅副本）": dims,
                "诊断维度与评委（仅副本）": lambda r: (
                    dims(r) + " · " + r["judge"] if dims(r) else None
                ),
            },
        ),
    )
    records = []
    for r in rows:
        h = r.get("human", {})
        c = d["cases"][r["code"]]
        issue = r["finding"] or {}
        previous = r.get("previousFinding", {})
        records.append(
            {
                "判词编号": r["id"],
                "案例": r["uid"],
                "原子条件": r["key"],
                "来源": r["source"],
                "诊断维度": dims(r),
                "版本": c["version"],
                "原作答端": c["agent"],
                "运行": c["run"],
                "版本编号": c["sid"],
                "评委": r["judge"],
                "轮次": r["round"],
                "原参考": r["expected"],
                "参考来源": r["origin"],
                "判定": r["actual"],
                "与参考对照": "符合参考" if r["hit"] else "偏离参考",
                "判词问题一级": issue.get("category"),
                "判词问题二级": issue.get("detail"),
                "旧版偏离主因（仅追溯）": r.get("cause", ""),
                "初核依据": QUALITY[r["prior"]],
                "区分条件解释前": QUALITY[r["reviewGrade"]],
                "复核依据": QUALITY[r["grade"]],
                "更正前依据": QUALITY.get(previous.get("grade")),
                "更正前意见": previous.get("note"),
                "问题标签": "、".join(r["tags"]),
                "人工覆盖": r["coverage"],
                "人工题号": h.get("n"),
                "独立选择": h.get("initial"),
                "讨论后": h.get("discussed"),
                "讨论说明": h.get("resolution"),
                "原评语": h.get("comment"),
                "判词原文": r["reason"],
                "引用位置": "、".join(x[0] for x in r["refs"]),
                "证据复核": c["fact"],
                "判词意见": r["note"],
                "条件状态": d["criteria"][r["key"]]["status"],
                "链接": "http://127.0.0.1:8527/?audit=results&criterion=" + r["key"],
            }
        )
    write_csv("330条判词复核.csv", records)
    write_csv(
        "48条评分条件.csv",
        [
            {
                "案例": g["uid"],
                "原子条件": k,
                "题目": g["task"],
                "英文原条件": g["item"],
                "中文含义": g["cn"],
                "初核": g["prior"],
                "复核": g["status"],
                "设计风险一级": (g["risk"] or {}).get("category"),
                "设计风险二级": (g["risk"] or {}).get("detail"),
                "旧版类型": g["kind"],
                "讨论意见": g["proposal"],
                "依据": g.get("trigger", ""),
                "验证状态": "未改写或复测",
                "判词数": sum(r["key"] == k for r in rows),
                "偏离数": sum(r["key"] == k and not r["hit"] for r in rows),
                "链接": "http://127.0.0.1:8527/?audit=rules&criterion=" + k,
            }
            for k, g in d["criteria"].items()
        ],
    )

    judges, rules = summaries(d)
    write_csv("判词问题分类.csv", judges)
    write_csv("评分条件设计风险分类.csv", rules)


def build(*, historical=False):
    data = study.read(BASE)
    base_sha = sha256(BASE.read_bytes()).hexdigest()
    review = study.read(REVIEW)
    check(
        review["源文件摘要"]
        == "f13b01192dec46f3a19b833a6362a14ab117fa83d1f7f811c32eee8a508c2914",
        "复审批次不符",
    )
    chosen = references(data, study.read(CACHE / "blind330.json"), review)
    for r in data["rows"]:
        r["prior"] = r["grade"]
    for g in data["criteria"].values():
        g["prior"] = g["status"]
    data["revision"] = dict(base=base_sha, checks=source_checks())
    return revise(data, chosen, historical=historical)


def main():
    data = build()
    export(data)
    tmp = DEST.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), "utf8")
    tmp.replace(DEST)
    print(Counter(g["status"] for g in data["criteria"].values()))
    print(measures(data["rows"]))


if __name__ == "__main__":
    main()
