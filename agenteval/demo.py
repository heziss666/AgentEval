"""Deterministic, deliberately synthetic replay data. This is never a model score."""

from .scoring import result, evidence
from .benchmark import LABELS


def sample(task, agent):
    # Fixed differences allow testing group weights with just one failed condition.
    errors = {("B", "dsh"): "B.01.02", ("G", "codex"): "G.08.03"}
    changed = errors.get((task["key"], agent))
    lines = ["离线合成样例 · 仅用于验证界面、分组计分与复核。以下是模拟交付摘录。"]
    items = {}
    for group in task["groups"]:
        for item in group["items"]:
            key = item["id"]
            text = LABELS[key]["zh"]
            if changed == key:
                text = text.replace("1621.50", "1620.50").replace("624", "614")
            lines.append(text)
            items[key] = result(
                "FAIL" if changed == key else "PASS",
                "预置反例 · " + item["zh"] if changed == key else "合成通过样例",
                [evidence("sample.md", len(lines), text)],
                "Fixture",
            )
    return {"sample.md": "\n".join(lines)}, items
