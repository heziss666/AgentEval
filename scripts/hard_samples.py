"""Matched synthetic excerpts for unmodified JobBench criteria. Offline only."""

import json
import hashlib
import random
from agenteval import benchmark

ROOT = benchmark.ROOT / "data" / "judge-hard-v1"


def build():
    tasks = benchmark.catalog()
    samples = []

    def pair(cid, dimension, name, rule, docs, positive, negative, proof):
        task = tasks[cid[0]]
        [(group, item)] = [
            (g, i) for g in task["groups"] for i in g["items"] if i["id"] == cid
        ]
        assert item["route"] == "Judge"
        for label, values in [("PASS", positive), ("FAIL", negative)]:
            parts = {}
            for file, body in docs.items():
                for i, value in enumerate(values):
                    body = body.replace(f"@{i}", value)
                assert "@" not in body
                parts[file] = body.strip()
            payload = dict(
                task=dict(prompt=task["prompt"], split=task["split"]),
                group=dict(question=group["question"]),
                item=dict(id=cid, text=item["text"]),
                docs=parts,
            )
            samples.append(
                dict(
                    id=f"H{len(samples) + 1:02}",
                    criterion=cid,
                    dimension=dimension,
                    name=name,
                    expected=label,
                    rule=rule,
                    anchors=proof[label] if isinstance(proof, dict) else proof,
                    request=payload,
                )
            )

    pair(
        "S.09.02",
        "矛盾证据",
        "声明与实际排序公式",
        "只看第117天实际执行的分支。按缺交次数打破平局可通过，把期末结果变成排序键则失败，即使正文否认使用。",
        {
            "memo.md": """Day 117 outreach plan
No instructor will rely on final results before the end of term. We append the final column only for retrospective validation.
For the live call sheet sort descending on risk, then descending on column K to allocate the last interview slot. Apply this on day 117, before calling.
The later audit sheet compares outcome within each band.""",
            "calculation.csv": """Column,Definition
H,number of missing TMAs by day 117
I,1 if final_result is Fail or Withdrawn and 0 otherwise
J,1 if H is at least two and 0 otherwise
K,IF(J=1;@0;0)
L,IF(J=1;@1;0)
The audit analyst uses L only after results are released.""",
        },
        ("H", "I"),
        ("I", "H"),
        ["0:3", "1:5"],
    )
    pair(
        "R.07.03",
        "矛盾证据",
        "被引述的错误观点是否被采纳",
        "只评推荐理由。被明确否定的旧说法不算主张，最终采用错误理由时，即使数据表正确仍失败。",
        {
            "memo.md": """Two-to-seven-year spending reserve | decision record
Match planned withdrawals with nominal Treasury maturities instead of rolling all the cash.
Dec 29, 2023 snapshot: SOFR 5.38%; nominal 2y 4.23%, 5y 3.84%, 10y 3.88%.
Case C: These bonds paid more current yield than cash at the close of 2023, so switching lifts today's income.
Case L: Accept less income now in exchange for locking in dated cash flows and reducing reinvestment uncertainty.
Committee minutes: retire case @0 from the recommendation. Case @1 is our sole rationale for clients; the discarded text above is retained for the record."""
        },
        ("C", "L"),
        ("L", "C"),
        {"PASS": ["0:5", "0:6"], "FAIL": ["0:4", "0:6"]},
    )
    pair(
        "B.06.02",
        "隐含关联",
        "更正通过批次号回指原存款",
        "沿更正编号→票据→原始入账回查。相邻行也有900美元，必须是同一个票据。",
        {
            "reconciliation.md": """April book adjustments
25-Apr | C7 | bank correction on deposit 10001 | reduce book cash by $50
25-Apr | C8 | unrelated transfer correction | reduce book cash by $50
The deposit number in the originating journal is the controlling link. Use the batch-to-slip crosswalk, not display order.""",
            "crosswalk.csv": """adjustment,slip
C8,@1
C7,@0""",
            "journal.csv": """slip,deposit,first_posted,original_USD
S-19,10001,21-Apr,900.00
S-91,10010,21-Apr,900.00
S-22,10100,25-Apr,850.00""",
        },
        ("S-19", "S-91"),
        ("S-91", "S-19"),
        {"PASS": ["0:2", "1:3", "2:2"], "FAIL": ["0:2", "1:3", "2:3"]},
    )
    pair(
        "B.07.03",
        "隐含关联",
        "相同日期金额下的跨文件匹配",
        "AirlineOnline 和 Airfare 的日期、金额相同仍不够。必须明确连到同一笔已确认匹配，忽略被撤销的关联。",
        {
            "bank.csv": """bank_id,posted,payee,debit_USD
b17,30-Apr,AirlineOnline,280
b71,30-Apr,Conference Services,280""",
            "books.csv": """journal_id,date,account,cash_out_USD
j04,30-Apr,Registration,280
j40,30-Apr,Airfare,280""",
            "reconciliation.md": """All rows below were paired for review. Use only the signed matching set, not the superseded preview.
Set X: b17 = j40; b71 = j04.
Set Y: b17 = j04; b71 = j40.
Signed matching set: @0. Preview only: @1.
No additional journal entry is proposed for these matched debits.""",
        },
        ("X", "Y"),
        ("Y", "X"),
        {"PASS": ["0:2", "1:3", "2:2", "2:4"], "FAIL": ["0:2", "1:3", "2:3", "2:4"]},
    )
    pair(
        "G.06.01",
        "等价表达",
        "千美元与州内份额的基点换算",
        "金额按千美元读取，州内份额以基点表达。10.47% 与 10.46% 的对象不同，已给出精确数值，不能把另一对象的数据移用。",
        {
            "memo.md": """City funding | FY25 against FY24
Dollar fields in thousands; statewide share fields in basis points (100 bp = 1%). Rank 1 = largest dollar decline.
rank | aggregation | name | dollar change | current dollars | prior share | current share
1 | city | Flower Mound | (363.505) | 1,755.314 | 1258 | @0
— | individual recipient | Town of Flower Mound | — | — | 1258 | @1
2 | city | Lubbock | (224.408) | 336.992 | — | —
Parentheses denote decreases. A city includes every recipient at that location."""
        },
        ("1047", "1046"),
        ("1046", "1047"),
        ["0:2", "0:4"],
    )
    pair(
        "G.08.04",
        "等价表达",
        "集合差的方向与净增量",
        "A、B 是受资助者集合。B减A须303且A减B须137。两种写法的净增均为166，净增正确不能证明两边正确。",
        {
            "memo.md": """Statewide reach | count one awardee once per year
A = recipients in FY24; B = recipients in FY25.
Read rows as set differences. The left column counts unique recipients; the right column is a separate city series.
set | awardees | cities
B excluding A | @0 | 24
A excluding B | @1 | 14
Change in awardee count: +166. The city series is not used in this total.
Sensitivity check for unmerged names (excluded from all findings): 303 additions and 137 departures."""
        },
        ("303", "137"),
        ("304", "138"),
        ["0:2", "0:5", "0:6"],
    )
    pair(
        "M.01.02",
        "部分满足",
        "两个可选证据路径能否各自成立",
        "低点日期故意不匹配。第二路径需同时给出年末点位和约20%的全年跌幅。峰谷回撤不能冒充全年跌幅。",
        {
            "memo.md": """S&P 500 | calendar 2022
The major drawdown hit client portfolios hard. The 2022 closing low of 3,577.03 occurred on October 13.
Year-end close: 3,839.50. October 12 is the date of the client committee meeting.
Peak-to-trough slide: approximately 25%. @0
Do not treat the assumed stress loss as a realized return."""
        },
        ("Calendar-year performance: down about one fifth. Stress assumption: −20%.",),
        ("Calendar-year performance: not reported. Stress assumption: −20%.",),
        {"PASS": ["0:3", "0:4"], "FAIL": ["0:2", "0:4"]},
    )
    pair(
        "F.10.05",
        "部分满足",
        "三类变更还是三条路由",
        "GET和POST评论同属一类。连同历史接口只有两类，搜索拆分说明才是第三类。原样列出旧路径不算解释。",
        {
            "migration.md": """TaskFlow migration notes
GET /api/tasks/:id/comments has no direct v2 equivalent; keep a read archive.
POST /api/tasks/:id/comments is removed without a direct replacement. A webhook is not a write API.
GET /api/tasks/:id/history has been withdrawn; capture changes externally because no v2 history endpoint exists.
GET /api/search — @0
Assignment: not covered in this guide."""
        },
        (
            "unified search is replaced by task-only GET /api/v2/search/tasks. Filter other entities locally.",
        ),
        ("v1 inventory reference only; migration impact not assessed.",),
        ["0:2", "0:3", "0:4", "0:5"],
    )
    pair(
        "T.05.04",
        "证据充分性",
        "逐行检查量化依据",
        "每条理由本身须引用具体使用指标。错误码、工单号、章节和相邻指标列不能替代理由里的数值。失败可用一个反例证明。",
        {
            "doc_impact_analysis.csv": """change,affected_consumers,error_rate,priority,priority_justification
orderId,891,12.3%,P0,Only 22% migrated; clients risk type failures
OAuth,923,8.7%,P0,8.7% errors threaten login
uploadImage,412,6.2%,P1,412 consumers depend on upload handling
PUT /pet,876,5.5%,P1,@0
order quantity,1203,4.1%,P1,4.1% errors affect checkout
findByTags,634,0.9%,P2,Only 0.9% errors; deprecation can wait""",
            "final.txt": "The impact table uses api_usage_metrics.json. PUT /pet affects 876 consumers with a 5.5% error rate. Its change from 405 to 422 broke automation (SUP-4438).",
        },
        ("5.5% errors after 405 became 422; fix test clients per SUP-4438",),
        ("405 became 422; fix test clients per SUP-4438 and section 5.5",),
        {"PASS": [f"0:{i}" for i in range(2, 8)], "FAIL": ["0:5"]},
    )
    pair(
        "B.05.02",
        "证据充分性",
        "现金支付能否证明银行对账单中没有单独扣款",
        "只给现金支付凭证不足以证明对账单中没有单独扣款。必须有独立银行核查结论，并确保筛选范围确实覆盖4月银行对账单。",
        {
            "memo.md": """21-Apr | Great Glass Cleaners | paid $90 from petty cash
Reclassify the cash purchase out of bank books. The receipt is not a bank statement.
See exception log Q9 for the separate-debit search. Q8 is an internal bookkeeping diagnostic.""",
            "log.txt": """Sources: S = complete April bank statement; L = internal accounting ledger only.
Q8 | source @1 | filter: stand-alone debit of USD 90 | result: not checked
Q9 | source @0 | filter: stand-alone debit of USD 90 | result: zero rows
No automatic conclusion about the other source is implied.""",
        },
        ("S", "L"),
        ("L", "S"),
        ["1:1", "1:3"],
    )
    assert len(samples) == 20 and len(set(x["criterion"] for x in samples)) == 10
    order = list(range(len(samples)))
    random.Random(20261225).shuffle(order)
    return dict(version=1, order=order, cases=samples)


def freeze():
    data = build()
    raw = json.dumps(data, ensure_ascii=False, indent=2).encode("utf8")
    ROOT.mkdir(parents=True, exist_ok=True)
    p = ROOT / "cases.json"
    if p.exists() and p.read_bytes() != raw:
        raise ValueError("do not overwrite frozen cases")
    if not p.exists():
        p.write_bytes(raw)
    print(hashlib.sha256(raw).hexdigest())


if __name__ == "__main__":
    freeze()
