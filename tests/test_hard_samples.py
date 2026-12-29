import json
import hashlib
import os
from agenteval import credentials, judge
from scripts.hard_samples import build
from scripts.run_hard_judge import DIGEST


def test_local_dotenv_is_scoped(tmp_path, monkeypatch):
    path = tmp_path / ".env"
    path.write_text(
        "# foo\n DASHSCOPE_API_KEY = 'example-q'\nMOONSHOT_API_KEY=example-k\nEXTRA=value\n",
        encoding="utf-8-sig",
    )
    monkeypatch.setattr(credentials, "ENV_FILE", path)
    monkeypatch.chdir(tmp_path.parent)
    assert credentials.token("kimi") == "example-k"
    assert credentials.token("qwen") == "example-q"
    assert all(v not in os.environ for v in credentials.VARS.values())
    monkeypatch.setenv("DASHSCOPE_API_KEY", "override")
    assert credentials.token("qwen") == "override"
    monkeypatch.setenv("AGENTEVAL_JUDGE_MODEL", "kimi-k3.1-pro")
    monkeypatch.setenv("AGENTEVAL_JUDGE_URL", "https://api.moonshot.cn/v1")
    assert judge.config()["ready"]
    assert "example-k" not in json.dumps(judge.config())


def test_hard_pairs_are_frozen_and_blind():
    pack = build()
    assert (
        hashlib.sha256(
            json.dumps(pack, ensure_ascii=False, indent=2).encode()
        ).hexdigest()
        == DIGEST
    )
    assert sorted(pack["order"]) == list(range(20))
    for a, b in zip(pack["cases"][::2], pack["cases"][1::2]):
        assert (a["expected"], b["expected"]) == ("PASS", "FAIL")
        assert a["request"]["docs"] != b["request"]["docs"]
        for s in (a, b):
            assert set(s["request"]) == {"task", "group", "item", "docs"}
            for key in ("task", "group", "item"):
                assert a["request"][key] == b["request"][key]
            for anchor in s["anchors"]:
                i, n = map(int, anchor.split(":"))
                assert (
                    list(s["request"]["docs"].values())[i].splitlines()[n - 1].strip()
                )
