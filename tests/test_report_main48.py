from copy import deepcopy

import pytest

from scripts import report_main48 as rep


def test_exclude_disputed_and_retain_error_direction():
    gold = {"B01": "PASS", "B02": "FAIL", "B03": "DISPUTED"}
    pred = {"B01": "FAIL", "B02": "PASS", "B03": "PASS"}
    result = rep.metric(gold, pred, gold)
    assert result["n"] == 2
    assert result["false_pass"] == ["B02"]
    assert result["false_fail"] == ["B01"]
    with pytest.raises(ValueError):
        rep.metric(gold, {**pred, "B01": "ERROR"}, gold)


def test_counterfactual_uses_whole_groups_and_keeps_unseen_errors():
    mapping = {f"B0{i}": ("Cd", f"C.0{i}.01") for i in (1, 2, 3)}
    index = {
        "Cd": {
            "rows": {
                "C.01.01": {"decision": "PASS"},
                "C.02.01": {"decision": "FAIL"},
                "C.03.01": {"decision": "FAIL"},
                "C.03.02": {"decision": "FAIL"},
            },
            "summary": {
                "weight": 6,
                "score": 33.33,
                "earned": 2,
                "groups": [
                    {"id": "C01", "state": "PASS", "weight": 2, "n": 1, "passed": 1},
                    {"id": "C02", "state": "FAIL", "weight": 2, "n": 1, "passed": 0},
                    {"id": "C03", "state": "FAIL", "weight": 2, "n": 2, "passed": 0},
                ],
            },
        }
    }
    snapshot = deepcopy(index)
    effect = rep.effects(index, mapping, {"B01": "FAIL", "B02": "PASS", "B03": "PASS"})
    assert [g["delta"] for g in effect["changes"]] == [-2, 2]
    assert effect["scores"]["Cd"] == dict(original=33.33, simulated=33.33)
    assert index == snapshot
    assert rep.score(58, 64) == 90.63
