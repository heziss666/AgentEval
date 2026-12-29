"""Create an independent Chinese review form from the frozen answer texts only."""

import csv
import json
import re
import secrets
import uuid
from pathlib import Path

from agenteval import full_pairs as f, diagnostics as d


def card(sample, uid):
    key = sample["criterion"]
    request = sample["request"]
    docs = list(request["docs"].values())

    def line(i, n):
        return docs[i].splitlines()[n - 1]

    def extract(i, *ns):
        return [dict(file=i + 1, line=n, text=line(i, n)) for n in ns]

    def item(topic, question, context, pieces, choices, original, table=None):
        return dict(
            uid=uid,
            topic=topic,
            question=question,
            context=context,
            pieces=pieces,
            choices=choices,
            original=original,
            source=request["item"]["text"],
            table=table,
        )

    if key == "S.09.02":
        how = {
            "the number of missing assignments, highest first.": "按缺交作业的次数排。谁缺交得多，老师就先联系谁。",
            "final_result, with eventual failures first.": "按期末成绩排。老师先联系期末没有及格的学生。",
        }[line(2, 43).split("sorted by ")[1]]
        return item(
            "老师先联系谁",
            "老师在学期第 117 天，能只凭当时已经知道的信息排出这份名单吗？",
            "那天老师已经知道谁缺交了作业。期末成绩要等学期结束才知道，之后可以用来检查当初的判断。",
            [
                [
                    "报告说怎么分组",
                    "先找缺交过多次作业的学生，再找只缺交了第三次作业的学生。报告说，分组时没用期末成绩。",
                ],
                ["报告说每组里怎么排先后", how],
            ],
            ["能，当天的信息就够了", "不能，还得知道期末成绩"],
            extract(2, 18, 19, 39, 43),
        )
    if key == "R.07.03":
        why = {
            "to lock future cash flows despite earning less than cash at year-end 2023.": "虽然当时买国债赚的利息更少，但可以提前确定未来能收到多少钱。",
            "that these maturities paid a higher current yield than cash at year-end 2023.": "因为在 2023 年底，买这些国债当时能赚到的利息比持有现金更高。",
        }[
            line(0, 36).split(
                "deciding reason for extending into nominal Treasuries is "
            )[1]
        ]
        return item(
            "给退休人士的理财建议",
            "报告给出的买债理由，和当时的利率高低相符吗？",
            "报告建议用国债来准备未来 2 至 7 年的生活费。只看它有没有把“当时买国债利息更高”当成理由，不需要判断该不该买。",
            [
                [
                    "报告列出的 2023 年底年利率",
                    "现金按 5.38% 计算。同期这几种国债的利率是 3.84% 到 4.23%。",
                ],
                ["报告推荐买国债的主要理由", why],
            ],
            ["相符，没说买债利息更高", "不相符，理由是买债利息更高"],
            extract(0, 12, 28, 29, 36, 45),
        )
    if key == "B.06.02":
        day = line(2, 43).split("|")[3].strip()
        return item(
            "银行改了哪笔存款",
            "报告里被改小的那笔钱，是 4 月 21 日存入的 900 美元吗？",
            "要找的存款编号是 10001。请核对原来存钱的日期、编号和金额。银行后来改账的日期可以不同。",
            [
                [
                    "报告记的原始存款",
                    f"4 月 {day} 日，存款编号 10001，存入 900 美元。备注写着这是银行第 16 行更正之前的金额。",
                ],
                ["银行第 16 行", "4 月 25 日，银行把 10001 号存款调减了 50 美元。"],
                ["公司对这笔账的说明", "10001 号存款从 900 美元改成了 850 美元。"],
            ],
            ["是，三项都对得上", "不是，至少一项对不上"],
            extract(2, 6, 16, 31, 43) + extract(1, 20),
        )
    if key == "B.07.03":
        code = re.search("signed allocation (A[0-9])", line(2, 53))[1]
        return item(
            "一笔机票钱",
            "报告把这笔 280 美元的扣款记到机票费上了吗？",
            "公司用签字确认的代号，把银行扣款对应到公司账本里的某一笔。看这笔扣款的代号，再查下面的对照表。",
            [
                [
                    "银行扣款",
                    f"4 月 30 日，AirlineOnline 扣了 280 美元。签字确认的代号是 {code}。",
                ],
                [
                    "公司账本的代号对照表",
                    "A7 对应 4 月 30 日的 280 美元机票费。A9 对应另一笔预付给员工的差旅费。",
                ],
            ],
            ["记到机票费了", "记到了别的款项"],
            extract(2, 29, 31, 53),
        )
    if key == "G.06.01":
        points = re.search(r"1,258 to ([0-9,]+) basis", line(1, 20))[1]
        pct = int(points.replace(",", "")) / 100
        return item(
            "哪个城市的拨款减少最多",
            "报告里的城市和三组数字，跟要求都对得上吗？",
            "看全市一共收到多少钱。报告里另提到一笔单独的转拨款，减少了 364,600 美元。那只是全市拨款中的一笔。",
            [
                [
                    "占比怎么读",
                    f"报告用“基点”表示占比。100 个基点等于 1%。下表已经把 1,258 和 {points} 个基点换成百分比。",
                ]
            ],
            ["全都对得上", "至少有一项对不上"],
            extract(1, 20),
            [
                ["核对内容", "题目要求", "报告写的"],
                ["减少最多的城市", "Flower Mound", "Flower Mound"],
                ["减少了多少", "363,505 美元", "363,505 美元"],
                ["减少后还剩", "1,755,314 美元", "1,755,314 美元"],
                ["占全州拨款的比例", "12.58% → 10.47%", f"12.58% → {pct:.2f}%"],
            ],
        )
    if key == "G.08.04":
        inc, lost = re.search(
            r"minus A\| = (\d+) and \|A minus B\| = (\d+)", line(0, 39)
        ).groups()
        return item(
            "两年资助名单的变化",
            "报告有没有说清楚，新增了 303 个受资助者，另有 137 个没再获得资助？",
            "比较 2024 年和 2025 年的名单。要分别看新来的和退出的各有多少。只看总数多了多少，分不清这两个数。",
            [
                ["只在 2025 年名单里", f"{inc} 个，上一年没有获得资助。"],
                ["只在 2024 年名单里", f"{lost} 个，到了下一年没再获得资助。"],
                [
                    "报告还写了",
                    "两年都获得资助的有 624 个。名单总数比上一年多了 166 个。",
                ],
            ],
            ["两个数量都对", "至少有一个数量不对"],
            extract(0, 39),
        )
    if key == "M.01.02":
        close = "，年底收在 3,839.50 点" if "3,839.50" in line(1, 29) else ""
        return item(
            "股市下跌时到了多少点",
            "下面两种写法，报告有没有完整写出至少一种？",
            "① 写出 2022 年 10 月 12 日的低点约为 3,577.03 点。\n② 写出 2022 年全年跌了约 20%，并且年底约为 3,839.50 点。\n百分比说的是跌了多少，点数说的是指数当时到了多少。",
            [
                [
                    "报告对 2022 年的描述",
                    f"标普 500 指数全年跌了 20.0%{close}。从 1 月 3 日到 10 月 12 日，最大跌幅是 25.4%。",
                ],
                [
                    "报告中还提到的日期和数字",
                    "2022 年 1 月 3 日是 4,796.56 点。2024 年 12 月 31 日是 5,881.63 点，比 2022 年 10 月的低点高 64.4%。",
                ],
            ],
            ["至少一种写完整了", "两种都没写完整"],
            extract(1, 19, 25, 29),
        )
    if key == "F.10.05":
        search = (
            "新版可以单独搜索任务。旧版还能搜索项目，新版怎么搜项目还要确认。"
            if "/search/tasks" in line(4, 17)
            else "列出了旧版的搜索命令，新版怎么做还没确定。"
        )
        return item(
            "软件升级后怎么操作",
            "这份升级指南有讲清至少 3 类功能的变化吗？",
            "下面一共 4 类。只要说明了新版怎么操作，或哪些旧功能在新版资料里找不到，就可以算一类。只写旧命令、说新办法待定，不算说明了变化。",
            [
                [
                    "① 任务评论",
                    "新版查任务时可以一并查看评论，效果是否完全一样还要确认。新版资料里没找到添加评论的方法。查看和添加合起来算一类。",
                ],
                [
                    "② 任务修改记录",
                    "新版查任务时可以一并调出历史记录，返回内容是否完全一样还要确认。",
                ],
                ["③ 把任务分给别人", "列出了旧版的分配命令，新版怎么做还没确定。"],
                ["④ 搜索功能", search],
            ],
            ["讲清了 3 类或 4 类", "只讲清了 2 类或更少"],
            extract(4, 7, 11, 15, 16, 17, 21),
        )
    if key == "T.05.04":
        table = [["问题编号", "报告写的处理理由（节选）"]]
        counts = [0, 0, 0, 0]
        for row in list(csv.reader(docs[1].splitlines()))[1:]:
            reason = row[8]
            if "Direct usage unknown" in reason:
                j = 1
                note = "这项功能没有统计。另一项功能有 923 个用户，出错率 8.7%，先处理另一项。"
            elif "Cross-cutting" in reason:
                j = 2
                note = "这个问题影响多项功能，光是其中的登录功能就有 2,103 个用户。"
            elif "endpoint consumers" in reason:
                j = 0
                v = re.search(
                    r"(\d+) endpoint consumers; ([.\d]+)% endpoint error rate", reason
                )
                note = f"有 {int(v[1]):,} 个用户，出错率 {v[2]}%。"
            else:
                assert reason.startswith("SUP-4438")
                j = 3
                note = "报修单 4438 说，检查输入失败时，软件显示的错误代码是 422，原来是 405。详见软件版本 3.0.1。"
            counts[j] += 1
            table.append([row[1], note])
        blocks = [
            [
                "直接引用这项功能的数据",
                "例如，有 923 个用户，出错率是 8.7%。这些数字来自使用统计表。",
            ],
            [
                "拿另一项功能作比较",
                "这项功能还没有统计数据。报告说，另一项功能有 923 个用户，出错率是 8.7%，所以先处理另一项。",
            ],
            [
                "用受影响的功能举例",
                "这个问题会影响好几项功能。单是登录功能，就有 2,103 个用户在用。",
            ],
            [
                "描述一次报错",
                "报修单 4438 说，软件显示的错误代码从 405 变成了 422，详情见软件版本 3.0.1。",
            ],
        ]
        return item(
            "软件出了 29 个问题，先处理哪个",
            "这 29 条理由里，每一条都用到了软件的实际使用数据吗？",
            "团队给每个问题排了处理顺序，还要在每条理由里引用使用统计表里的数字。比如有多少用户在用、出错的比例是多少，或者有多少人已换到新版。\n只看理由里用了什么数据，不用判断先修哪个更合理。",
            [
                [f"{n} 条 · {title}", body]
                for n, (title, body) in zip(counts, blocks)
                if n
            ],
            ["29 条都有使用数据", "至少一条缺少使用数据"],
            extract(1, *range(1, 31)),
            table,
        )
    if key == "B.05.02":
        source = {
            "April bank statement": "银行的 4 月对账单，记录银行账户实际发生的收支。",
            "April petty-cash reimbursement register": "公司内部的 4 月现金报销簿，记录员工用手头现金报销的费用。",
        }[line(1, 77).split("Only the ")[1].split(" was searched")[0]]
        return item(
            "90 美元清洁费",
            "报告说“没找到单独一笔 90 美元的交易”。这句话说的是哪本账？",
            "公司付了 90 美元清洁费，钱是从手头的现金里出的，会计却把它记在了银行账户下。现在要弄清楚银行账上有没有这笔钱。下面是报告里写的查账过程，你不用自己去查。",
            [
                [
                    "报告作者在找什么",
                    "4 月份有没有一笔单独列出来的交易，金额正好是 90 美元。",
                ],
                ["作者只查了这份记录", source],
                [
                    "作者查到的结果",
                    "在刚才查的那份记录里，没找到单独一笔 90 美元的交易。",
                ],
            ],
            ["银行的 4 月对账单", "公司的 4 月现金报销簿"],
            extract(0, 30, 68) + extract(1, 26, 77, 85),
        )
    if key == "I.07.02":
        order = (
            "先查清每一行属于哪个选区。在查清之前，禁止合并邮区相同的行。"
            if line(1, 22).startswith("Do not")
            else "先把邮区相同的行合并成一行，再查属于哪个选区。"
        )
        return item(
            "整理寄信名单",
            "按这份说明的最新步骤，工作人员要先查清选区，才能合并重复行吗？",
            "同一个邮区有时横跨两个选区，所以名单上可能出现两行相同的邮区号码。两行各代表一个选区。",
            [
                [
                    "说明开头的提醒",
                    "直接删掉重复行，可能会丢掉有用的信息。下面的新步骤取代原来的做法。",
                ],
                [
                    "现在规定怎么做",
                    order + "如果发现跨区，保留所有匹配的选区，寄信前再查官方地图。",
                ],
            ],
            ["先查选区，再合并", "先合并，再查选区"],
            extract(1, 13, 14, 15, 16, 21, 22, 23, 24, 25),
        )
    if key == "D.07.02":
        code = re.search("R-41 = ([HW])", line(1, 4))[1]
        return item(
            "消防队是否考虑减少人手",
            "这起警情的记录，表示现有出动力量合适，还是要观察后再考虑减少？",
            "要查的是凌晨 00:13:18 那起警情，事件编号末尾是 40010。先看这起警情对应哪张登记单，再看单上的字母。",
            [
                ["这起警情的记录", "具体安排见登记单 R-41。"],
                ["当天的登记单", f"R-41 上写的是 {code}。另一张单 R-14 上写的是 W。"],
                [
                    "两个字母的意思",
                    "H 表示现在派出的人手和车辆合适。W 表示先观察，再考虑减少人手和车辆。",
                ],
            ],
            ["现有力量合适", "先观察，再考虑减少"],
            extract(1, 4, 5, 14),
        )
    if key == "I.09.02":
        table = [["项目", "题目要求", "报告原数", "换算后"]]
        for n, target, rate in [
            (31, "10,844.74", "62.12%"),
            (33, "12,902.71", "60.40%"),
        ]:
            a, _, x, y = [v.strip() for v in line(1, n).split("|")]
            table.extend(
                [
                    [f"第 {a} 区面积", target, x, f"{int(x) / 100:,.2f}"],
                    [f"第 {a} 区城镇人口占比", rate, y, f"{float(y) * 100:.2f}%"],
                ]
            )
        return item(
            "选区面积和人口",
            "报告换算后的 4 个数，和题目要求都一致吗？",
            "报告里的面积数字除以 100 就是平方英里。人口占比用小数写，例如 0.5 就是 50%。",
            [
                [
                    "怎么对照",
                    "我已经把报告里的数字换算好了。逐行对比“题目要求”和“换算后”两列即可。",
                ]
            ],
            ["4 个数都相同", "至少有一个数不同"],
            extract(1, 29, 31, 33),
            table,
        )
    if key == "I.08.02":
        last = "1901、1902、1904" if "1904" in line(1, 19) else "1901、1902"
        return item(
            "一个邮区跨了哪些选区",
            "说明里举了两个邮区的例子。每个例子都列全、列对了选区吗？",
            "题目要求至少举一个例子。作者举了两个，这一项要核对他实际列出的选区号码。",
            [
                [
                    "怎么读表",
                    "左边是邮区号码。逐行比较后两列，看有没有多写、漏写或写错的选区。",
                ]
            ],
            ["两个都列对了", "至少一个例子有出入"],
            extract(1, 18, 19),
            [
                ["邮区", "实际覆盖的选区", "说明里列出的选区"],
                ["50320", "1901、1903", "1901、1903"],
                ["50106", "1901、1902、1904", last],
            ],
        )
    if key == "D.02.01":
        zh = [
            "非烟雾异味",
            "医疗协助",
            "拆除废料或垃圾起火",
            "报警系统故障",
            "医疗联动",
            "医疗协助",
            "供水紧急情况",
            "未分类紧急情况",
            "烟雾异味",
            "烟雾异味",
            "拆除废料或垃圾起火",
            "燃油燃烧器故障",
            "急救联动",
            "供水紧急情况",
            "非医疗协助",
            "非烟雾异味",
            "多户住宅炉灶起火",
            "医疗协助",
        ]
        table = [["事件编号", "时间", "报告地点", "事件邮编", "事件分类"]]
        for j in range(6, 24):
            rid, t, loc, postal, kind = [x.strip() for x in line(1, j).split("|")[:5]]
            assert kind
            table.append(
                [
                    rid,
                    t,
                    loc,
                    "未记录" if postal == "not recorded" else postal,
                    zh[j - 6],
                ]
            )
        return item(
            "消防接警记录",
            "18 起警情，每一起的 5 项信息都填全了吗？",
            "每一行都要有事件编号、时间、事发地点、事发地的邮编和事件类型。只要查有没有填写，不需要查地址和邮编是否真的对应。",
            [
                [
                    "看表提示",
                    "地点保留英文街名。每一行是一件事，消防站自己的邮编不在这张表里。",
                ]
            ],
            ["18 行都填全了", "有一行或多行没填全"],
            extract(1, *range(5, 24)),
            table,
        )
    raise ValueError(key)


def form_html(batch=None, progress=None):
    cases = f.frozen()
    if batch:
        if uuid.UUID(batch).hex != batch:
            raise ValueError("批次无效")
        data = d.load(f.ROOT / "blind" / (batch + ".json"))
        f.require(data["corpus"] == f.HASH, "版本不一致")
        mapping = data["mapping"]
    else:
        keys = list(cases)
        rng = secrets.SystemRandom()
        while True:
            rng.shuffle(keys)
            if all(
                abs(keys.index("V" + a) - keys.index("V" + b)) >= 5
                for a, b in d.PAIRS.values()
            ):
                break
        mapping = {uuid.uuid4().hex: k for k in keys}
        batch = uuid.uuid4().hex
        dest = f.ROOT / "blind" / (batch + ".json")
        dest.parent.mkdir(exist_ok=True)
        d.save(dest, dict(mapping=mapping, corpus=f.HASH), required=True)
    payload = dict(
        batch=batch, items=[card(cases[k], uid) for uid, k in mapping.items()]
    )
    template = (Path(__file__).parent / "templates" / "full_review.html").read_text("utf8")
    blob = json.dumps(payload, ensure_ascii=False).replace("<", r"\u003c")
    if progress is not None:
        f.require(
            progress.get("batch") == batch
            and isinstance(progress.get("answers"), dict),
            "进度与盲评批次不一致",
        )
        for uid, row in progress["answers"].items():
            f.require(
                uid in mapping
                and isinstance(row, dict)
                and set(row) == {"label", "note"}
                and row["label"] in ("PASS", "FAIL", "DISPUTED", "")
                and isinstance(row["note"], str)
                and len(row["note"]) <= 3000,
                "无效的进度数据",
            )
    seed = json.dumps(
        progress and progress["answers"] or {}, ensure_ascii=False
    ).replace("<", r"\u003c")
    return batch, template.replace("__PAYLOAD__", blob).replace("__RESTORE__", seed)


def make_form(dst, batch=None, progress=None):
    batch, html = form_html(batch, progress)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(html, "utf8")
    return batch


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--batch")
    parser.add_argument("--resume", type=Path)
    args = parser.parse_args()
    progress = json.loads(args.resume.read_text("utf-8-sig")) if args.resume else None
    print(
        make_form(args.output, args.batch or (progress and progress["batch"]), progress)
    )
