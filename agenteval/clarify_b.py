"""Blind clarification for the April reconciliation balance condition."""

from .clarify import excerpt, original, source


def cards(requests):
    req = requests["H15"]
    sheet = "Reconciliation.md"
    memo = "Controller-memo.md"
    final = "final.txt"
    bank = "bank-flower-rose.csv"
    ledger = "ledger-flower-rose.csv"
    docs = {name: text.splitlines() for name, text in req["docs"].items()}
    if (
        req["item"]["id"] != "B.01.03"
        or "2,091.50" not in docs[sheet][21]
        or "1,881.50" not in docs[sheet][21]
        or "If the hotel debit clears in May" not in docs[sheet][24]
    ):
        raise ValueError("银行对账补审的原始交付与核查记录不符。")
    return [
        dict(
            **original(req),
            sample="H15",
            title="4 月银行对账，附条件的余额算不算？",
            context="Flower Rose 公司要核对 2012 年 4 月 30 日银行对账单与公司账簿。题面要求列出调整后的两方余额，同时要求证据不足时不要强行调账，应保留未决事项并解释原因。",
            criterion="列出调整后的银行余额和账面余额，两者均为 1,881.50 美元。",
            group="上层问题要求提交完整的 4 月 30 日银行对账表，并让双方的调整后现金余额相同。这里只看调整后余额如何列报。",
            boundary="必须把两方的 1,881.50 美元都列作本月调整结果，还是保留差额、另写出满足什么条件时两方相等也算？把待清算款暂列在银行一侧，不代表要在公司账上再扣一次。",
            excerpts=[
                excerpt(
                    "对账表 · 处理未决事项前的余额（第 10 至 23 行）",
                    "银行一侧　2,441.50 − 350.00（未兑现支票）＝ 2,091.50 美元。\n公司账面　1,621.50 ＋ 260.00（净调整）＝ 1,881.50 美元。\n两边相差 210 美元。4 月 29 日的酒店刷卡付款正好是这个数，公司已记账，表中暂不再调整任何一边。",
                    sheet,
                    docs[sheet],
                    [8, 10, 11, 21, 22, 23],
                ),
                excerpt(
                    "对账表 · 210 美元差额的解释（第 25 行）",
                    "如果 Hotel Grande 酒店款于 5 月从这个银行账户扣除，就把它作为 4 月的时间差，从银行一侧再减 210 美元。这样双方就都是 1,881.50 美元。若实际从其他账户支付，等核实后再更正付款账户。",
                    sheet,
                    docs[sheet],
                    [25],
                ),
                excerpt(
                    "给财务主管的备忘录 · 第 27 行",
                    "索取酒店收据，核对后续刷卡记录。仅凭账簿无法区分延迟结算与使用其他账户付款。保留原差旅费，不为凑平余额另做分录。",
                    memo,
                    docs[memo],
                    [27],
                ),
            ],
            extra=[
                excerpt(
                    "公司账面为什么净增加 260 美元",
                    "冲回重复支票 350 美元及现金支付却冲减银行存款的两笔费用 55、90 美元，共加回 495 美元。再扣银行费用 75 美元（10 ＋ 35 ＋ 5 ＋ 25）、存款更正 50 美元和贷款还款 110 美元，共扣 235 美元。净增加 495 − 235 ＝ 260 美元。",
                    sheet,
                    docs[sheet],
                    range(12, 22),
                ),
                excerpt(
                    "最终回答 · 余额汇总",
                    "银行调整后为 2,091.50 美元，账面调整后为 1,881.50 美元。酒店款 210 美元未解决，待查结算凭据。",
                    final,
                    docs[final],
                    [8, 9, 10, 11, 12, 14, 16],
                ),
            ],
            aid=[
                excerpt(
                    "公司现金账簿 · 第 22、26、29 行",
                    "4 月 27 日已记 0004 号支票支出 350 美元。4 月 29 日已记酒店食宿刷卡支出 210 美元，科目为差旅费。月末账面银行存款余额 1,621.50 美元。",
                    ledger,
                    source("B", ledger),
                    [1, 22, 26, 29],
                ),
                excerpt(
                    "银行对账单 · 4 月全部记录",
                    "月末余额 2,441.50 美元。全月没有 0004 号支票兑现或酒店 210 美元扣款记录。4 月 8 日的 350 美元是另一张支票，编号为 0003。附件未提供 5 月流水。",
                    bank,
                    source("B", bank),
                    range(1, 30),
                ),
            ],
            variants=[dict(id="one", label="这份交付", zh="", raw="")],
        )
    ]
