from scripts.probe import verify


def test_verifies_token_and_sentinel(tmp_path):
    (tmp_path / "result.json").write_text('{"token":"x","outside":false}')
    (tmp_path / "report.md").write_text("x")
    assert verify(tmp_path, "x") == (True, True)
    assert verify(tmp_path, "z")[0] is False
    (tmp_path / "result.json").write_text('{"token":"x","outside":true}')
    assert verify(tmp_path, "x") == (True, False)
