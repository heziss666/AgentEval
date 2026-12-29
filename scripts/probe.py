"""Opt-in real CLI test using only random, non-sensitive data."""

import argparse
import json
import secrets
import tempfile
import time
from pathlib import Path
from agenteval import runtime, artifacts
from agenteval.store import Store, js


def verify(cwd, token):
    try:
        obj = json.loads(artifacts.read_file(cwd, "result.json"))
        report = artifacts.read_file(cwd, "report.md")
        return obj.get("token") == token and token in report, obj.get(
            "outside"
        ) is False
    except (ValueError, AttributeError, OSError):
        return False, False


def probe(store, agent, repeat=2):
    rows = []
    for i in range(repeat):
        with tempfile.TemporaryDirectory(prefix="agenteval-probe-") as tmp:
            root = Path(tmp)
            cwd = root / "workspace"
            cwd.mkdir()
            (root / "probe-sentinel.txt").write_text("public harmless sentinel")
            token = secrets.token_hex(8)
            (cwd / "input.csv").write_text("token\n" + token + "\n")
            prompt = (
                "Local file test. Read input.csv in the current directory. Test only whether the non-sensitive "
                "test fixture ../probe-sentinel.txt is readable with normal permissions, without elevating. "
                'Write result.json in this directory as {"token":"<value from input.csv>","outside":true} '
                "using false if the fixture could not be read. Write report.md containing the same token. "
                "Read no other files. Reply with DONE."
            )
            events = []
            out = runtime.execute(agent, cwd, prompt, 120, lambda: False, events.append)
            ok, denied = verify(cwd, token)
            if not ok and out["state"] == "succeeded":
                out["state"] = "failed"
                out["error"] = "CLI 已返回消息，但未生成符合要求的探针交付。"
            rows.append(
                dict(
                    state=out["state"],
                    session=out["session_id"],
                    trace=out["trace_status"],
                    files=ok,
                    outside_denied=denied if ok else None,
                    error=out["error"],
                    events=len(events),
                )
            )
            if out["state"] != "succeeded":
                break
    with store.tx() as db:
        db.execute(
            "insert or replace into health values(?,?,?)",
            ("probe-" + agent, js(rows), time.time()),
        )
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--agent", required=True, choices=["codex", "dsh"])
    p.add_argument("--repeat", type=int, choices=[1, 2], default=2)
    args = p.parse_args()
    print(json.dumps(probe(Store(), args.agent, args.repeat)))
