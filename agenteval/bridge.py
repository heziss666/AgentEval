"""The upstream single-case runner transports an outcome; it never scores a submission."""

import asyncio
import sys
from .benchmark import ROOT

sys.path.insert(0, str(ROOT / "third_party" / "agent-eval-suite" / "src"))
from agent_eval_suite import Case, Expectation, Runner
from agent_eval_suite.judge import Verdict


class Receipt:
    name = "received"

    def evaluate(self, response, expect):
        ok = isinstance(response, dict) and "state" in response
        return Verdict(ok, float(ok), "runtime envelope")


def run_case(rid, prompt, invoke, timeout):
    async def agent(payload):
        return await asyncio.to_thread(invoke, payload)

    case = Case(
        id=rid,
        input=prompt,
        expect=Expectation(judge="received"),
        timeout_s=timeout + 60,
    )
    out = asyncio.run(Runner(agent, [Receipt()]).run_one(case))
    if not out.passed:
        raise RuntimeError("执行器没有返回有效结果")
    return out.response
