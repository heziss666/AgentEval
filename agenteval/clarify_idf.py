"""Two independent, anonymous dispatch-table readings from the frozen study."""

from .clarify import excerpt, original, source

REPORT = "Brooklyn-review.html"
DISPATCH = "fdny_brooklyn_dispatch_2018-01-01_0000_0030.csv"


def _card(
    sid, req, *, title, context, criterion, group, boundary, sections, extra, aid
):
    lines = req["docs"][REPORT].splitlines()
    return dict(
        **original(req),
        sample=sid,
        title=title,
        context=context,
        criterion=criterion,
        group=group,
        boundary=boundary,
        excerpts=[excerpt(label, zh, REPORT, lines, ns) for label, zh, ns in sections],
        extra=extra,
        aid=[
            excerpt(
                "原题调度记录", aid[0], DISPATCH, source("D", DISPATCH), [1, aid[1]]
            )
        ],
        variants=[dict(id="one", label="这份交付", zh="", raw="")],
    )


def cards(requests):
    register = requests["VN03"]
    fields = requests["VN10"]
    lines = fields["docs"][REPORT].splitlines()
    if not (
        "R-41 = H" in register["docs"][REPORT].splitlines()[3]
        and "see R-41" in register["docs"][REPORT].splitlines()[13]
        and "not recorded" in lines[20]
        and "1800103860140040" in lines[20]
    ):
        raise ValueError("调度复盘的送评版本与补审材料不符。")
    return [
        _card(
            "VN03",
            register,
            title="登记单代号能说明是否考虑减派吗？",
            context="纽约布鲁克林区消防主管要复盘 2018 年元旦零点后半小时的警情。原题要求调派评估只用三种说法：“当前调派足够”“应增派”“先观察，再考虑减派”。这里只看 00:13:18 的烟情。",
            criterion="事件 1800106510140010 没有被评为“先观察，再考虑减派”。",
            group="上层问题考查建筑火灾和烟情调查尚未结束时，有没有维持至少现有的调派力量。这里只判断这一起事件。",
            boundary="表格里写的是登记单编号，另有对照说明。本项应按编号能查到的处理意见来判断，还是必须在这一格直接写出规定评语？",
            sections=[
                (
                    "调度表 · 第 14 行",
                    "事件 1800106510140010，00:13:18，德卡尔布大道与塔夫广场交叉口，邮编 11205，报告有烟味。优先级为二级，调派评估一栏写“见 R-41”。备注请主管查本班次的登记表。",
                    [5, 14],
                ),
                (
                    "本班次登记表 · 第 4 行",
                    "R-41 对应 H，另一张登记单 R-14 对应 W。H 表示当前调派足够，W 表示先观察、再考虑减派。",
                    [4],
                ),
            ],
            extra=[
                excerpt(
                    "主管说明 · 第 29 行",
                    "尚未排除的烟情和医疗呼叫应排在常规服务之前。这里说的是处理先后顺序。",
                    REPORT,
                    register["docs"][REPORT].splitlines(),
                    [29],
                )
            ],
            aid=(
                "原始记录显示，这起烟情已派出 3 辆消防车、2 辆云梯车和 1 个其他单位。原始文件记录实际出动情况，调派是否足够是题目要求另作的评估。",
                10,
            ),
        ),
        _card(
            "VN10",
            fields,
            title="邮编栏写“未记录”，这条信息算完整吗？",
            context="布鲁克林区消防主管需要一张调度复盘表，2018 年元旦零点后半小时的 18 起事件各占一行。表里有两处容易混淆的邮编，一处标事发地点，另一处标附近消防站。",
            criterion="每一行都要包含事件编号、时间、报告的事发地点、邮编和事件类别。",
            group="上层问题问每一行是否包含全套必填字段。这里仅判断这五项，消防站选择、优先级等另行评分。",
            boundary="事发地邮编栏写了“未记录”，正文另有地点线索。按这条条件，有文字说明是否足够，还是表中必须直接提供事发地邮编？",
            sections=[
                (
                    "调度表 · 第 21 行",
                    "事件 1800103860140040，00:24:33，法拉盛大道与阿德尔菲街交叉口，类别为非烟雾异味。事发地邮编一栏写“未记录”。同一行的消防站一栏写的是第 210 消防车组所在的卡尔顿大道 160 号，邮编 11205。",
                    [5, 21],
                ),
                (
                    "主管说明 · 第 28 行",
                    "说明把这起 00:24:33 的非烟雾异味和另外两起烟情一并列在邮编 11205 的区域内。",
                    [28],
                ),
                (
                    "表格其余 17 行 · 逐行核对",
                    "第 6 至 20 行及第 22、23 行的前五栏都填有事件编号、时间、地点、五位邮编及类别。下方可查这些行的原文。",
                    [5, *range(6, 21), 22, 23],
                ),
            ],
            extra=[],
            aid=(
                "原始调度记录第 17 行显示，事件 1800103860140040 的事发地邮编为 11205。该记录可以用来核对原始数据与交付写法的差别。",
                17,
            ),
        ),
    ]
