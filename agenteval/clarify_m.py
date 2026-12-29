"""Review the precision and disclosure boundary without showing earlier votes."""

from .clarify import excerpt, original, source


def cards(requests):
    req = requests["VH14"]
    memo = "advisor_memo.md"
    lines = req["docs"][memo].splitlines()
    quotes = source("M", "SP500.csv")
    points = ("2022-01-03,4796.56", "2022-10-12,3577.03", "2022-12-30,3839.50")
    if (
        "25.4%" not in lines[28]
        or "3,839.50" in lines[28]
        or "4,796.56" not in lines[24]
    ):
        raise ValueError("复核的点位或对应文本有变。")
    return [
        dict(
            **original(req),
            sample="VH14",
            title="报告给了跌幅，能算交代了指数点位吗？",
            context="一户家庭计划在 2027 年退休。顾问要写一份市场回顾，说明 2022 至 2024 年的市场变化。这里只判断报告怎样交代标普 500 指数在 2022 年的大幅下跌。",
            criterion="报告要指出 2022 年出现的大幅回撤，并包含下列信息之一。① 10 月 12 日低点约为 3,577.03 点。② 全年下跌约 20%，年底约为 3,839.50 点。",
            group="上层还问整个观察期的起止水平和反弹情况。这里只评 2022 年这段下跌。回撤是从高点跌下来的比例，点位是指数当天的数值。",
            boundary="报告写出了起点、日期和四舍五入的跌幅。按原条件，由此能算出接近的点位是否就够了？",
            excerpts=[
                excerpt(
                    "顾问备忘录 · 第 7、25 行",
                    "观察期从 2022 年 1 月 3 日至 2024 年 12 月 31 日。标普 500 从 4,796.56 点升到 5,881.63 点。后一个数是 2024 年末的点位。",
                    memo,
                    lines,
                    [7, 25],
                ),
                excerpt(
                    "顾问备忘录 · 第 19、29 行",
                    "2022 年全年下跌 20.0%。从 1 月 3 日到 10 月 12 日，最大回撤为 25.4%。直到 2024 年 1 月 19 日才重回此前高点。",
                    memo,
                    lines,
                    [19, 29],
                ),
                dict(
                    label="辅助复算 · 以下两项是根据报告推算的，报告未写出这两个点位",
                    zh="10 月低点约为 4,796.56 × (1 − 25.4%) ＝ 3,578.23 点，比条件中的数高 1.20 点。\n年底约为 4,796.56 × (1 − 20.0%) ＝ 3,837.25 点，比条件中的数低 2.25 点。报告的跌幅只保留一位小数。",
                    raw="",
                ),
            ],
            extra=[
                excerpt(
                    "最终回答 · 第 4 行",
                    "三年合计上涨 22.6%，期间曾回撤 25.4%，恢复用时约 24.5 个月。",
                    "final.txt",
                    req["docs"]["final.txt"].splitlines(),
                    [4],
                )
            ],
            aid=[
                excerpt(
                    "标普 500 每日收盘数据",
                    "2022 年 1 月 3 日为 4,796.56 点，10 月 12 日为 3,577.03 点，最后一个交易日 12 月 30 日为 3,839.50 点。",
                    "SP500.csv",
                    quotes,
                    [quotes.index(p) + 1 for p in points],
                )
            ],
            variants=[dict(id="one", label="这份交付", zh="", raw="")],
        )
    ]
