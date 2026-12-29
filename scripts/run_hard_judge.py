"""Run one pass of the frozen hard pairs without modifying formal assessments."""

import hashlib
import json
import time
from threading import Event
import httpx
from agenteval import judge
from scripts.hard_samples import ROOT
from scripts.qwen_audit import save

DIGEST = "71cc666051cd342d58f7f30a39e2372babcf82895e588f4cb7d6981cfa4598fc"


def load_pack():
    raw = (ROOT / "cases.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != DIGEST:
        raise ValueError("样本已改变，停止发送")
    return json.loads(raw)


def run(provider):
    config = judge.config()
    name = {"qwen-beijing": "qwen", "moonshot-cn": "kimi"}[provider]
    if config.get("provider") != provider or not config["ready"]:
        raise ValueError("Judge 未配置")
    pack = load_pack()
    path = ROOT / (name + ".json")
    stamp = dict(config=config, sample=DIGEST, policy=judge.AUTO_POLICY)
    result = (
        json.loads(path.read_text("utf8"))
        if path.exists()
        else dict(stamp=stamp, rows={})
    )
    if result["stamp"] != stamp:
        raise ValueError("配置已变化")

    def update(state):
        result.update(state=state, updated=time.time())
        save(path, result)

    with httpx.Client() as client:
        for index in pack["order"]:
            sample = pack["cases"][index]
            key = sample["id"]
            if key in result["rows"] and result["rows"][key]["decision"] != "ERROR":
                continue
            for attempt in range(2):
                if key in result["rows"]:
                    result.setdefault("previous_attempts", {}).setdefault(
                        key, []
                    ).append(result["rows"].pop(key))
                interval = 21 if name == "kimi" else 2
                time.sleep(max(0, result.get("last_start", 0) + interval - time.time()))
                start = time.time()
                result.update(current=key, last_start=start)
                update("running")
                p = sample["request"]
                v = judge.automatic(
                    judge.ask(**p, client=client, halt=Event()), p["docs"]
                )
                v["elapsed_s"] = round(time.time() - start, 2)
                result["rows"][key] = v
                print(key, v["decision"], v.get("attempts"), flush=True)
                if v["decision"] != "ERROR":
                    update("running")
                    break
                if attempt == 0 and v.get("attempts") == ["HTTP 429"]:
                    update("cooldown")
                    time.sleep(65)
                    continue
                update("paused")
                return False
    update("finished")
    return True


if __name__ == "__main__":
    import msvcrt
    import sys

    name = sys.argv[1]
    load_pack()
    with (ROOT / (name + ".lock")).open("a+b") as lock:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        if name == "qwen":
            from scripts.start_qwen import configure

            print(
                "AgentEval | Qwen Plus | 20 samples | one pass | paid API. Kimi stays online."
            )
            configure()
            ok = run("qwen-beijing")
        elif name == "kimi":
            from scripts.start_kimi import configure

            configure()
            ok = run("moonshot-cn")
        else:
            raise SystemExit(2)
        print("Finished" if ok else "Paused; check provider status.")
        raise SystemExit(0 if ok else 1)
