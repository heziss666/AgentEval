"""Print sanitized adapter readiness. Does not run agent prompts."""

from agenteval.store import Store
from agenteval.runtime import discover
from agenteval import judge
from agenteval.benchmark import catalog

if __name__ == "__main__":
    db = Store()
    print("JobBench:", list(catalog()))
    for k in ("codex", "dsh"):
        a = discover(k)
        print(k, a["version"], a["detail"])
    print("Judge configured:", judge.config()["ready"])
