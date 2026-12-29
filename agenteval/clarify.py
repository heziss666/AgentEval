"""Read the frozen clarifications separately from the current blind-review queue."""

import csv
import hashlib
import json
from . import study
from .diagnostics import fingerprint


# Bind line numbers and translations to the actual texts sent to the judges.
REQUESTS = (
    (
        "main-five-v1",
        "b0b59a188993bd09",
        "494623d3004156732cf35e352a2fe4e9d4042f7e0787d993c23d902411f3c059",
    ),
    (
        "full-v1",
        "VH18",
        "06e6fa56a051f81a1548f9a30f9dfc3fb34f48ed43b20d20169138d545f03875",
    ),
    (
        "full-v1",
        "VH17",
        "b9e2876dd97c42f6c3cd31d474c8120740b9907059b12cdb8194ec5a9e067a20",
    ),
)


def source(task, filename):
    digest = study.b.catalog()[task]["hashes"][filename]
    if hashlib.sha256(study.b.material(filename)).hexdigest() != digest:
        raise ValueError("原题附件与冻结记录不符。")
    data = study.read(study.CACHE / (digest + ".json"))
    if not data:
        raise ValueError("缺少附件的本地提取文本。")
    return data[0].splitlines()


def excerpt(label, zh, filename, lines, numbers):
    raw = filename + "\n" + "\n".join(f"{n}　{lines[n - 1]}" for n in numbers)
    return dict(label=label, zh=zh, raw=raw)


def original(req):
    return dict(
        id=req["item"]["id"], en=req["item"]["text"], groupEn=req["group"]["question"]
    )


def claims(req):
    memo = "outputs/procurement/purchase_recommendation.md"
    sheet = "outputs/procurement/vendor_evaluation.xlsx"
    docs = req["docs"]
    db = "vendor_history.db"
    return dict(
        **original(req),
        title="两起保修索赔，风险说清楚了吗？",
        context="公司要为 150 名员工更换办公家具。采购员要用历史订单和未解决的保修索赔给三家供应商打分，过往表现占总分的 20%。这里只看供应商 Pinnacle 的索赔。",
        criterion="评估应指出，Pinnacle 有两起尚未解决的保修索赔，涉及结构问题或安全隐患。无需列出具体编号、申报日期或照抄事故描述。",
        group="上层还考查准时交货率（5 单中 1 单，20%）和平均质量分（3.18）。这两项在别处评分。",
        boundary="两起索赔是否都要能看出涉及结构或安全？还是说清总数，并指出其中一起的风险就够了？",
        excerpts=[
            excerpt(
                "采购建议书 · 第 48、50 行",
                "Pinnacle 有两起保修索赔尚未解决。9 号是办公桌维修请求，问题类型待定。10 号是椅子在使用时气压杆下沉，涉及安全。未解决是数据库登记的状态，尚未单独核实最新进展。",
                memo,
                docs[memo].splitlines(),
                [48, 50],
            ),
            excerpt(
                "供应商评分表 · 过往表现（A21）",
                "表中顺序为 Meridian、Atlas、Pinnacle。三家的未结索赔分别为 0、0、2 起，最后一家注明“其中 1 起涉及安全”。上一行的“5 年结构保修”是 Pinnacle 承诺的保修期限。",
                sheet,
                docs[sheet].splitlines(),
                [43, 57, 58],
            ),
        ],
        extra=[],
        aid=[
            excerpt(
                "供应商历史数据库 · 保修索赔表",
                "9 号（2024 年 6 月 10 日）办公桌的桌腿连接处焊缝开裂，桌子不稳，归为结构问题。10 号（2024 年 10 月 25 日）有人坐在椅子上时气压杆突然下沉，归为安全问题。两起都属于 Pinnacle，状态均为待处理。",
                db,
                source("P", db),
                [36, 37],
            )
        ],
        variants=[dict(id="one", label="这份交付", zh="", raw="")],
    )


def priority(a, b):
    name = "doc_impact_analysis.csv"
    lines = a["docs"][name].splitlines()
    other = b["docs"][name].splitlines()
    rows = list(csv.DictReader(lines))
    if (
        len(lines) != 30
        or len(other) != 30
        or [i for i, pair in enumerate(zip(lines, other), 1) if pair[0] != pair[1]]
        != [25]
    ):
        raise ValueError("两份分析表与复审材料不匹配。")

    def evidence(label, zh, numbers):
        return excerpt(label, zh, name, lines, [1, *numbers])

    direct = {
        2: "新增宠物的示例用语",
        3: "宠物编号的取值",
        4: "下单示例",
        5: "按状态查询的参数弃用",
        7: "上传图片限制",
        8: "库存返回格式",
        9: "登录响应头",
        11: "按标签查找的替代方案",
        15: "删除订单的编号类型",
        17: "图片格式",
        18: "预留状态",
        19: "按标签查找停用计划",
        20: "新增宠物的授权流程",
        21: "订单编号类型修正",
        22: "登录令牌类型",
        23: "下单数量校验",
        24: "上次登录日期",
        30: "新增宠物的授权网址和流程",
    }
    values = []
    for n, what in direct.items():
        r = rows[n - 2]
        values.append(
            f"第 {n} 行　{what}（{r['priority']}）　{int(r['affected_consumers']):,} 个使用方，出错率 {r['error_rate_pct']}%"
        )
    metrics = "api_usage_metrics.json"
    tickets = "support_tickets_excerpt.csv"
    return dict(
        **original(a),
        title="给文档问题排优先级，理由中的数字够用吗？",
        context="Petstore 接口升级后，客户报错增多。团队要给 29 处文档问题排优先级，从最紧急的 P0 排到 P3。甲、乙两份表只有第 25 行（更新宠物资料）的理由不同。请分别判断整份表。",
        criterion="每一行的“优先级理由”都要引用使用统计文件 api_usage_metrics.json 里的具体数字（出错率、使用方数量或迁移比例），用来说明这一行为什么排在这个等级。",
        group="上层还问，删除订单时的编号类型变更（出错率 12.3%，迁移率 22%）和新增宠物时的授权流程变更（出错率 8.7%，迁移率 34%）是否排在 P0，按标签查找功能的弃用（出错率 0.9%）是否排在 P2 或 P3。这里只判断理由中的量化依据。",
        boundary="某一功能没有统计数据时，借用另一功能的数字比较先后是否足够？另外，同一行其他列里的数字能否替代理由栏里的引用？",
        variants=[
            dict(
                id="a",
                label="甲 · 第 25 行理由",
                zh="工单 SUP-4438 反映，输入校验失败时返回 422，而客户预期是 405。参见 3.0.1 版。",
                raw=name + " · 第 25 行\n" + lines[0] + "\n" + lines[24],
            ),
            dict(
                id="b",
                label="乙 · 第 25 行理由",
                zh="使用统计显示，876 个使用方，出错率 5.5%。相关工单 SUP-4438。统计期为 2025 年 9 月 1 日至 12 月 7 日。使用方数量不等于已证实受影响的客户数。",
                raw=name + " · 第 25 行\n" + other[0] + "\n" + other[24],
            ),
        ],
        excerpts=[
            dict(
                label="第 25 行 · 两份表的其他列相同",
                zh="更新宠物资料（PUT /pet）时输入校验失败，返回的状态码从 405 改成 422。两份都定为 P1，使用方数量列都填了 876，出错率列都填了 5.5%。4438 是工单编号，3.0.1 是版本号。",
                raw=name
                + " · 第 25 行，前 8 列\n"
                + lines[0].rsplit(",", 2)[0]
                + "\n"
                + lines[24].split("P1,")[0]
                + "P1",
            ),
            evidence(
                "另外 5 行 · 都用新增宠物作比较",
                "这五项自己的使用量和出错率均填“未知”。理由都写道：“本接口没有直接统计。新增宠物（POST /pet）有 923 个使用方，出错率为 8.7%，中断风险有数据可查，本项排在它之后。”\n第 6、10、12、16、29 行依次涉及删除宠物的权限、更新用户的说明、创建用户的登录要求、批量创建用户的输入格式和订单编号范围。新增宠物的授权问题在第 20、30 行，均列为 P0。",
                [6, 10, 12, 16, 29, 20, 30],
            ),
            evidence(
                "另有 5 行 · 涉及所有接口",
                "错误响应说明、品牌拼写、服务网址、限流重试和旧术语这五项影响所有接口。理由都写道：“仅影响范围内的登录接口就有 2,103 个使用方，涉及面广，需统筹处理。”",
                [13, 14, 26, 27, 28],
            ),
        ],
        extra=[
            evidence(
                "其余 18 行 · 理由中列出的本接口数据", "\n".join(values), list(direct)
            ),
            excerpt(
                "最终回答 · 第 7 行",
                "表中使用方数量表示使用这个接口的客户或应用数量，尚未核实其中多少客户受具体问题影响。",
                "final.txt",
                a["docs"]["final.txt"].splitlines(),
                [7],
            ),
        ],
        aid=[
            excerpt(
                "接口使用统计",
                "新增宠物（POST /pet）有 923 个使用方，出错率 8.7%。更新宠物资料（PUT /pet）有 876 个使用方，出错率 5.5%。登录（GET /user/login）有 2,103 个使用方，出错率 2.4%。",
                metrics,
                source("T", metrics),
                [34, 37, 38, 83, 86, 87, 74, 77, 78],
            ),
            excerpt(
                "客户工单 SUP-4438",
                "客户按文档预期收到 405，却收到了 422，导致集成测试失败。",
                tickets,
                source("T", tickets),
                [6],
            ),
        ],
    )


def payload():
    """Reproduce the original two-card export for validation only."""
    base = study.ROOT / "data/judge-diagnostics"
    archives = {
        name: study.read(base / name / "cases.json")
        for name in {v[0] for v in REQUESTS}
    }
    req = []
    for name, sid, sha in REQUESTS:
        r = archives[name].get(sid, {}).get("request")
        if not r or fingerprint(r) != sha:
            raise ValueError("补审副本缺失或不匹配。")
        req.append(r)
    cards = [claims(req[0]), priority(*req[1:])]
    return dict(version=fingerprint(cards), cards=cards)


_ARCHIVED_SHA = "2a25194f744ced7291e7c50e8ad17612e5b468487ab0293f24b428f70db971dc"
_REVIEW_VARIANTS = {
    "P.05.03": {"one": "B01F"},
    "T.05.04": {"a": "VH18", "b": "VH17"},
}


def _review_results(export, packet):
    """Bind each response to the displayed version, preserving the original shared reason."""
    cards = packet["cards"]
    if (
        not isinstance(export, dict)
        or export.get("version") != packet["version"]
        or type(export.get("index")) is not int
        or not 0 <= export["index"] < len(cards)
        or not isinstance(export.get("answers"), dict)
        or set(export["answers"]) != set(_REVIEW_VARIANTS)
        or [card["id"] for card in cards] != list(_REVIEW_VARIANTS)
    ):
        raise ValueError("已提交的补审题目与归档版本不符。")
    result = {}
    for card in cards:
        criterion = card["id"]
        expected = _REVIEW_VARIANTS[criterion]
        answer = export["answers"][criterion]
        if (
            not isinstance(answer, dict)
            or not isinstance(answer.get("reason"), str)
            or not answer["reason"].strip()
            or not isinstance(answer.get("variants"), dict)
            or set(answer["variants"]) != set(expected)
            or [v["id"] for v in card["variants"]] != list(expected)
        ):
            raise ValueError("已提交的补审缺少判断、理由或对应版本。")
        for variant, sample in expected.items():
            label = answer["variants"][variant]
            if label not in ("通过", "不通过"):
                raise ValueError("归档补审中没有明确判断。")
            result[sample] = dict(label=label, reason=answer["reason"])
    return result


def reference_reviews():
    """Human readings only. They do not replace the experiment's frozen labels."""
    path = study.CACHE / "判词复核/人工补审2题/AgentEval-补审-2题.json"
    if not path.is_file():
        return {}
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != _ARCHIVED_SHA:
        raise ValueError("已提交的补审文件与原始存档不符。")
    return _review_results(json.loads(raw), payload())


_PENDING = {
    "H15": "53b2a953a14f23472ab7646785be815a8f4c0c612ac5f439bcce087c38af0e15",
    "VN03": "5c36a38c0e839526c4cec1dde11f1f49a8bbbd943747335295bdefbfc34e8895",
    "VN10": "1f31452ec78c4def2a6eee896807425ccf5fa3924dfbf8d72bfd5071930b6930",
    "VH14": "3869fc08a872d3b65f586e57ce62530bb263052d900931cec2fb823b1ffe48ef",
}
_NAV_TITLES = {
    "B.01.03": "银行对账余额",
    "D.07.02": "烟情调派意见",
    "D.02.01": "事发地邮编",
    "M.01.02": "股指回撤点位",
}


def _bank_request():
    data = study.build("B")
    side = data["tasks"]["B"]["default"][0]
    run = data["history"][0][side]
    if run["state"] != "succeeded" or run["id"] != "4a97da3d708c4aa98487eab42ee7ca78":
        raise ValueError("银行对账交付与归档运行不符。")
    for group in data["groups"]:
        for item in group["items"]:
            if item["id"] == "B.01.03":
                return dict(
                    docs={
                        name: "\n".join(doc["lines"])
                        for name, doc in run["docs"].items()
                    },
                    group=dict(question=group["question"]),
                    item=dict(id=item["id"], text=item["text"]),
                )
    raise ValueError("缺少银行对账的原始条件。")


def _blind_packet(cards, requests):
    """Whitelist blind fields and enforce the order and unique criterion for each card."""
    if [c.get("sample") for c in cards] != list(_PENDING):
        raise ValueError("待补审样本顺序或数量与归档不符。")
    blind = []
    seen = set(_REVIEW_VARIANTS)
    for card in cards:
        origin = original(requests[card["sample"]])
        if origin["id"] in seen or any(card.get(k) != v for k, v in origin.items()):
            raise ValueError("待补审条件重复或与原题不符。")
        seen.add(origin["id"])
        safe = dict(
            origin,
            nav=_NAV_TITLES[origin["id"]],
            **{
                k: card[k]
                for k in ("title", "context", "criterion", "group", "boundary")
            },
        )
        for key in ("excerpts", "extra", "aid"):
            safe[key] = [{k: x[k] for k in ("label", "zh", "raw")} for x in card[key]]
        safe["variants"] = [dict(id="one", label="这份交付", zh="", raw="")]
        blind.append(safe)
    return dict(cards=blind, version=fingerprint(blind))


def pending():
    """Show only the four unresolved questions. No judge outputs are sent to the page."""
    from . import clarify_b, clarify_idf, clarify_m

    cases = study.read(study.ROOT / "data/judge-diagnostics/full-v1/cases.json")
    requests = {}
    for sid, expected in _PENDING.items():
        request = _bank_request() if sid == "H15" else cases.get(sid, {}).get("request")
        if not request or fingerprint(request) != expected:
            raise ValueError("待补审交付缺失或与冻结记录不符。")
        requests[sid] = request
    cards = [
        card
        for module in (clarify_b, clarify_idf, clarify_m)
        for card in module.cards(requests)
    ]
    return _blind_packet(cards, requests)
