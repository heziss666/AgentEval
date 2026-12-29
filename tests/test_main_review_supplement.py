from scripts.main_review import compare, supplemental_comparison


def test_compare_with_supplement_matches_exact_submission_and_preserves_blind_labels():
    mapping = {"R01": ("Ec", "E.02.02"), "R02": ("Ed", "E.02.02")}
    originals = {
        mapping["R01"]: ["PASS", "FAIL", "ERROR"],
        mapping["R02"]: ["PASS", "FAIL", "PASS"],
    }
    human = {"R01": "FAIL", "R02": "PASS"}
    rows = {"E.02.02": {"decision": "FAIL"}}
    before = compare(human, mapping, originals)
    combined = supplemental_comparison(human, mapping, originals, rows)
    assert combined["agree"] == combined["comparable"] == 2
    assert before["qwen"]["unresolved"] == 1
    assert compare(human, mapping, originals) == before
    human["R01"] = "DISPUTED"
    assert supplemental_comparison(human, mapping, originals, rows)["comparable"] == 1
