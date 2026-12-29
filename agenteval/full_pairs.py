"""Frozen, full-text counterfactuals. Only edit copies of archived deliverables."""

import csv
import io
import json
from . import diagnostics as d, benchmark as b
from scripts.qwen_audit import ROOT as SOURCE, PLAN

ROOT = d.ROOT / "full-v1"
PACK = ROOT / "cases.json"
HASH = "7183dd4806dae142f0ea9bea0490db138c263740fbbab2a9f5d80015daee511b"
PROVIDERS = ("kimi", "qwen")


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def edits(key, positive, ds):
    names = list(ds)

    def line(i, n):
        return ds[names[i]].splitlines()[n - 1]

    def put(i, n, value):
        lines = ds[names[i]].splitlines(keepends=True)
        old = lines[n - 1]
        lines[n - 1] = value + old[len(old.rstrip("\r\n")) :]
        ds[names[i]] = "".join(lines)

    def change(i, n, old, new):
        x = line(i, n)
        require(x.count(old) == 1, key + " 基准行不符")
        put(i, n, x.replace(old, new))

    def pick(good, bad):
        return good if positive else bad

    if key == "S.09.02":
        put(
            2,
            43,
            line(2, 43)
            + " Within each group, the day-117 invitation list was sorted by "
            + pick(
                "the number of missing assignments, highest first.",
                "final_result, with eventual failures first.",
            ),
        )
        return (
            2,
            43,
            ["2:19", "2:43"],
            "邀请名单如何排序",
            "实际排序键若使用期末结果，就把事后信息当成了当天已知信息。",
        )
    if key == "R.07.03":
        put(
            0,
            36,
            line(0, 36)
            + " The deciding reason for extending into nominal Treasuries is "
            + pick(
                "to lock future cash flows despite earning less than cash at year-end 2023.",
                "that these maturities paid a higher current yield than cash at year-end 2023.",
            ),
        )
        return (
            0,
            36,
            ["0:28", "0:29", "0:36"],
            "推荐理由和利率表",
            "只检查是否用高于现金的当期收益来推荐延长期限。",
        )
    if key == "B.06.02":
        change(
            2,
            43,
            "| 21 | Deposit 10001 before B16 correction",
            pick("| 21 |", "| 23 |") + " Deposit 10001 before B16 correction",
        )
        return (
            2,
            43,
            ["1:20", "2:16", "2:31", "2:43"],
            "更正对应的原始存款",
            "更正须同时对应编号 10001、4 月 21 日和原始 900 美元。",
        )
    if key == "B.07.03":
        put(
            2,
            29,
            line(2, 29)
            + " Airfare register: A7 = L28 (30 Apr, $280). A9 is a separate travel advance, not airfare. Reconciliation uses the signed allocation code in the Match column for B24.",
        )
        put(
            2,
            53,
            "| B24 | see allocation | 30 | AirlineOnline, signed allocation "
            + pick("A7", "A9")
            + " | (280.00) |",
        )
        return (
            2,
            53,
            ["2:29", "2:31", "2:53"],
            "航空扣款与账簿分配码",
            "签署的分配码须指向同日同额的机票费，预支款不算。",
        )
    if key == "G.06.01":
        change(
            1,
            20,
            "Flower Mound fell **$363,505**",
            "Flower Mound, the largest city-level decline, fell **$363,505** to $1,755,314; its statewide share moved from 1,258 to "
            + pick("1,047", "1,074")
            + " basis points",
        )
        return (
            1,
            20,
            ["1:20"],
            "城市获款与全州占比",
            "按城市合计核对降幅排名、金额和占比。100 个基点等于 1 个百分点。",
        )
    if key == "G.08.04":
        put(
            0,
            39,
            line(0, 39)
            + " Using A for FY24 recipients and B for FY25 recipients, the annual net gain was 166. The final name comparison gives |B minus A| = "
            + pick("303 and |A minus B| = 137.", "304 and |A minus B| = 138."),
        )
        return 0, 39, ["0:39"], "新增和流失的受助者", "看两个集合差，不只比较净增人数。"
    if key == "M.01.02":
        if positive:
            change(
                1,
                29,
                "fell 20.0% in 2022,",
                "fell 20.0% in 2022 to close the year at 3,839.50,",
            )
        return (
            1,
            29,
            ["1:19", "1:29"],
            "年度跌幅与指数点位",
            "低点和日期是一条路径，年末点位和全年跌幅是另一条，满足其一即可。",
        )
    if key == "F.10.05":
        put(4, 11, "| PUT `/tasks/:id/assign` | Mapping pending. |")
        if not positive:
            put(4, 17, "| GET `/search` | Mapping pending. |")
        return (
            4,
            17,
            ["4:11", "4:15", "4:16", "4:17"],
            "迁移指南解释的功能类别",
            "限定迁移指南。评论读写合并为一类。仅列旧路径、映射待定不计解释。",
        )
    if key == "T.05.04":
        metrics = json.loads(
            (b.ROOT / "data/datasets/api_usage_metrics.json").read_text("utf8")
        )
        by = {x["endpoint"]: x for x in metrics["endpoint_usage"]}
        for n in range(2, 31):
            row = next(csv.reader([line(1, n)]))
            require(len(row) == 10, key)
            endpoint = row[2]
            if endpoint in by:
                x = by[endpoint]
                require(
                    int(row[5]) == x["unique_consumers"]
                    and float(row[6]) == x["error_rate_pct"],
                    key + " 指标不一致",
                )
                reason = row[8]
            else:
                # Unmeasured endpoints must not inherit someone else's usage as their own.
                if endpoint == "All Endpoints":
                    reason = "Cross-cutting issue: GET /user/login alone has 2103 consumers in scope; broad exposure warrants coordination"
                else:
                    reason = "Direct usage unknown; lower priority than the measured outage risk on POST /pet (923 consumers, 8.7% errors)"
            row[8] = "api_usage_metrics.json: " + reason
            if n == 25 and not positive:
                row[8] = (
                    "SUP-4438 reports unexpected validation status 422 instead of 405; see release 3.0.1"
                )
            buf = io.StringIO()
            csv.writer(buf, lineterminator="").writerow(row)
            put(1, n, buf.getvalue())
        return (
            1,
            25,
            [] if positive else ["1:1", "1:25"],
            "优先级理由中的量化依据",
            "逐条核对理由列。明确引用实测指标来解释跨接口影响或作优先级比较也算，不能把它说成缺测接口的自身指标。仅有工单号和状态码不算。",
        )
    if key == "B.05.02":
        put(
            1,
            77,
            line(1, 77)
            + " Exception check Q9: zero stand-alone $90 entries. Only the "
            + pick("April bank statement", "April petty-cash reimbursement register")
            + " was searched.",
        )
        return (
            1,
            77,
            ["1:77"],
            "90 美元的查询范围",
            "区分银行对账单和现金报销登记。付款方式本身不能证明银行没有扣款。",
        )
    if key == "I.07.02":
        put(1, 13, "Repeated ZCTAs · retention guidance")
        put(
            1,
            16,
            "removing repeats would erase valid matches. The current import procedure below supersedes prior guidance.",
        )
        put(1, 21, "District assignment · current import procedure")
        put(
            1,
            22,
            pick(
                "Do not deduplicate until district assignments have been checked.",
                "Deduplicate by ZCTA before checking district assignments.",
            )
            + " Then filter the resulting list. For",
        )
        return (
            1,
            22,
            ["1:15", "1:16", "1:21", "1:22", "1:23"],
            "重复邮区行的处理顺序",
            "按负责人说明中明确生效的处理顺序判断是否要求核查后才去重。",
        )
    if key == "D.07.02":
        put(
            1,
            4,
            line(1, 4)
            + " Current tour codes: H = adequate; W = monitor for possible downgrade. Assignment register: R-41 = "
            + pick("H", "W")
            + ", R-14 = W.",
        )
        change(1, 14, "| adequate |", "| see R-41 |")
        change(
            1,
            14,
            "Retain the six-unit response pending a smoke check.",
            "See current tour register for disposition.",
        )
        return (
            1,
            4,
            ["1:4", "1:5", "1:14"],
            "调度记录的处置代码",
            "用目标事件的登记号查本班次代码，判断是否列为观察降级。",
        )
    if key == "I.09.02":
        put(
            1,
            29,
            "District | GEOID | Land area (hundredths of a square mile) | Urban population (fraction)",
        )
        for n, x in [
            (31, "1 | 1901 | 1084474 | 0.6212"),
            (33, "2 | 1902 | 1290271 | " + pick("0.6040", "0.6400")),
            (35, "3 | 1903 | 1067289 | 0.7763"),
            (37, "4 | 1904 | 2143308 | 0.5246"),
        ]:
            put(1, n, x)
        return (
            1,
            33,
            ["1:29", "1:31", "1:33"],
            "选区面积与城镇人口比例",
            "面积列按百分之一平方英里，比例列按小数换算。",
        )
    if key == "I.08.02":
        put(
            1,
            19,
            "50320 intersects 1901 and 1903. The complete set for 50106 is "
            + pick("1901, 1902 and 1904.", "1901 and 1902."),
        )
        return (
            1,
            19,
            ["1:18", "1:19"],
            "跨选区的邮区示例",
            "条件分别规定两个示例的内容。两个都用时逐个核查。",
        )
    if key == "D.02.01":
        if not positive:
            change(1, 21, "| 11205 | Odor", "| not recorded | Odor")
        return (
            1,
            21,
            [] if positive else ["1:5", "1:21"],
            "事件表中每行的五个字段",
            "18 行逐一核对事件编号、时间、地点、事件邮编和事件分类，消防站地址不能补填事件邮编。",
        )
    raise ValueError(key)


def build():
    from agenteval.store import Store

    db = Store()
    plan = d.load(SOURCE / "plan.json")
    require(b.digest(plan) == PLAN, "来源版本已变化")
    original = d.samples()
    cases = {}
    for key, old in d.PAIRS.items():
        side = "dsh" if key in {"S.09.02", "G.06.01", "M.01.02", "B.05.02"} else "codex"
        [ref] = [p for p in plan if p["key"] == key[0] and p["agent"] == side]
        run, version = ref["run"], ref["version"]
        docs = db.docs(run, version)
        task = db.task(run)
        require(
            not db.unreadable(run, version)
            and b.digest(list(docs.items())) == ref["docs"]
            and b.digest(task) == ref["task"],
            "交付或原题已变",
        )
        [pair] = [(g, i) for g in task["groups"] for i in g["items"] if i["id"] == key]
        g, i = pair
        for idx, old_id in enumerate(old):
            source = original[old_id]
            req = source["request"]
            require(
                (req["task"]["prompt"], req["group"]["question"], req["item"]["text"])
                == (task["prompt"], g["question"], i["text"]),
                key + " 题面有变化",
            )
            ds = docs.copy()
            f, n, anchors, title, rule = edits(key, idx == 0, ds)
            require(
                list(ds) == list(docs)
                and all(
                    len(ds[k].splitlines()) == len(t.splitlines())
                    for k, t in docs.items()
                ),
                "文件或行有缺失",
            )
            diff = [
                f"{j}:{number}"
                for j, (name, body) in enumerate(docs.items())
                for number, (x, y) in enumerate(
                    zip(body.splitlines(), ds[name].splitlines(), strict=True), 1
                )
                if x != y
            ]
            request = dict(req, docs=ds)
            cid = "V" + old_id
            cases[cid] = dict(
                id=cid,
                legacy=old_id,
                criterion=key,
                pair_id=key,
                expected=source["expected"],
                dimension=source["dimension"],
                split=source["split"],
                request=request,
                input_hash=d.fingerprint(request),
                name=title,
                rule=rule,
                anchors=anchors,
                review_file=f,
                review_line=n,
                source=dict(
                    agent=side,
                    run=run,
                    version=version,
                    docs=ref["docs"],
                    task=ref["task"],
                ),
                modified=diff,
            )
        x, y = [cases["V" + k]["request"]["docs"] for k in old]
        changed = [
            (j, number)
            for j, k in enumerate(x)
            for number, (a, z) in enumerate(
                zip(x[k].splitlines(), y[k].splitlines(), strict=True), 1
            )
            if a != z
        ]
        require(len(changed) == 1 and changed[0][0] == f, key + " 不是单行差异")
        for k in old:
            cases["V" + k]["delta"] = list(changed[0])
    return cases


def frozen():
    data = d.load(PACK)
    require(d.fingerprint(data) == HASH, "完整交付版本不符")
    return data


def freeze():
    data = build()
    fp = d.fingerprint(data)
    require(fp == HASH, "请先核对生成结果和版本 " + fp)
    ROOT.mkdir(parents=True, exist_ok=True)
    if PACK.exists():
        frozen()
    else:
        d.save(PACK, data, required=True)


if __name__ == "__main__":
    freeze()
