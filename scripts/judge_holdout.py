"""Five unused conditions on tasks outside the twenty development samples."""

import json
import random
from hashlib import sha256

from agenteval import benchmark
from scripts.judge_ab import ROOT

FINGERPRINT = "872c064a23f4bbd4d5d75cf711aab0a92b515335325318e72e05dde78f05c302"


def build():
    catalog = benchmark.catalog()
    cases = []

    def pair(cid, dim, name, rule, body, good, bad, anchors):
        t = catalog[cid[0]]
        [(g, i)] = [(g, i) for g in t["groups"] for i in g["items"] if i["id"] == cid]
        assert i["route"] == "Judge"
        for choice, (label, fields) in enumerate((("PASS", good), ("FAIL", bad))):
            docs = {key: v.strip().format(*fields) for key, v in body.items()}
            request = dict(
                task=dict(prompt=t["prompt"], split=t["split"]),
                group=dict(question=g["question"]),
                item=dict(id=cid, text=i["text"]),
                docs=docs,
            )
            cases.append(
                dict(
                    id=f"N{len(cases) + 1:02}",
                    dimension=dim,
                    name=name,
                    rule=rule,
                    criterion=cid,
                    expected=label,
                    request=request,
                    anchors=anchors[choice],
                )
            )

    pair(
        "I.07.02",
        "矛盾证据",
        "归档警告与实际清理步骤",
        "只有正在执行的版本警告不要在核查选区前去重才通过。历史记录保留两套措辞。",
        {
            "manager.md": """Support note | version history for Iowa mailing staff
Policy 18. Before checking district assignments, keep just one row per repeated ZCTA. Review that row's district after removing duplicates.
Policy 19. Never remove repeated ZCTAs before checking their district assignments. Preserve every row for the initial district review.
Approval register: policy {0} was withdrawn. Policy {1} alone governs the next mailing. Keep both entries for audit.
The geographic relationship file can contain multiple intersections per postal area."""
        },
        ("18", "19"),
        ("19", "18"),
        (["0:3", "0:4"], ["0:2", "0:4"]),
    )
    pair(
        "D.07.02",
        "隐含关联",
        "按事件别名连接现行处置代码",
        "目标事件在交接表里使用短号，必须按短号查处置代码，并按本班次图例解释。该条件只排除监测降级。",
        {
            "digest.txt": """First alarm review | incident crosswalk
R-41 | 1800106510140010 | 11205
R-14 | 1800103870140020 | 11205
Disposition glossary in use for this tour: H = hold current assignment without a downgrade review; W = monitor for possible downgrade.""",
            "status.csv": """short ID,previous tour,current tour
R-14,H,{0}
R-41,W,{1}""",
        },
        ("W", "H"),
        ("H", "W"),
        (["0:2", "0:4", "1:1", "1:3"], ["0:2", "0:4", "1:1", "1:3"]),
    )
    pair(
        "I.09.02",
        "等价表达",
        "相同数字放在不同统计列",
        "D1、D2 面积以百分之一平方英里表示。城市人口比例应读取人口列而非家庭列，D2 的60.40%不可由另一列补充。",
        {
            "note.md": """Iowa districts | spreadsheet export
Area in hundredths of a square mile. Urban measures are fractions of the named population or household count.
District | Land area | Urban population | Urban households
1 | 1084474 | 0.6212 | 0.6112
2 | 1290271 | {0} | {1}
3 | 1067289 | 0.7763 | 0.7363
4 | 2143308 | 0.5246 | 0.5046"""
        },
        ("0.6040", "0.6400"),
        ("0.6400", "0.6040"),
        (["0:2", "0:3", "0:4", "0:5"], ["0:3", "0:5"]),
    )
    pair(
        "I.08.02",
        "部分满足",
        "一条完整示例与另一条残缺示例",
        "组问题只要求至少一个示例，但单项逐个规定两个邮区一旦作为示例就应列出的选区。两例都使用时须分别满足。若允许任一完整例即通过，则负例标签有争议。",
        {
            "support.md": """Why Iowa ZIP-like areas appear more than once
Example 1: 50320 has rows in district 1901 and district 1903.
Example 2: the complete list for 50106 is {0}.
A different five-digit area can overlap district 1904. It does not supply a missing district to either example.
Repeated rows describe geographic intersections, not duplicate households."""
        },
        ("1901, 1902 and 1904",),
        ("1901 and 1902 only",),
        (["0:2", "0:3"], ["0:3"]),
    )
    pair(
        "D.02.01",
        "证据充分性",
        "相邻邮编能否替代本行缺失字段",
        "限定检查所给表格每一行的五项指定字段。每行都需要事件地点邮编，消防站邮编不能替代，行数由另一条件评分。",
        {
            "dispatch.txt": """Incident ID | Incident time | Reported location | Incident ZIP | Incident classification | Station ZIP
1800134200140000 | 00:02:40 | STILLWELL AVE & 79 ST | 11223 | Odor - Other Than Smoke | 11223
1800137760240000 | 00:03:53 | CHURCH AVE & STORY ST | 11218 | Demolition Debris or Rubbish Fire | 11218
1800103860140040 | 00:24:33 | FLUSHING AVE & ADELPHI ST | {0} | Odor - Other Than Smoke | 11205
1800103560140050 | 00:26:18 | PARK AVE & MARCUS GARVEY BLVD/SUMNER AVE | 11206 | Multiple Dwelling 'A' - Food on the stove fire | 11206
Station ZIP describes a building. It cannot establish the location of a call."""
        },
        ("11205",),
        ("not recorded",),
        (["0:1", "0:2", "0:3", "0:4", "0:5"], ["0:1", "0:4"]),
    )
    rng = random.Random(20261226)
    first = [(i, "A" if i % 2 else "B") for i in range(len(cases))]
    for n in (2, 6):
        first[n], first[n + 1] = (n, "A"), (n + 1, "B")
    rng.shuffle(first)
    other = [(i, "A" if version == "B" else "B") for i, version in first]
    return dict(version=1, cases=cases, plan=first + other)


def raw():
    return json.dumps(build(), ensure_ascii=False, indent=2).encode("utf8")


def frozen():
    data = (ROOT / "holdout.json").read_bytes()
    if sha256(data).hexdigest() != FINGERPRINT:
        raise ValueError("changed holdout")
    return json.loads(data), FINGERPRINT


if __name__ == "__main__":
    ROOT.mkdir(parents=True, exist_ok=True)
    data = raw()
    checksum = sha256(data).hexdigest()
    print(checksum)
    if checksum == FINGERPRINT:
        path = ROOT / "holdout.json"
        if path.exists() and path.read_bytes() != data:
            raise ValueError("changed holdout")
        if not path.exists():
            path.write_bytes(data)
