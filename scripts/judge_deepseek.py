"""DeepSeek A-only, 30 frozen fragments and 30 full variants. No Agent or formal writes."""

from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
import argparse
import random
import time
import httpx
from agenteval import diagnostics as d, diagnostic_runs as runs, full_pairs as f, judge
from scripts.report_judge_ab import messages
from scripts.judge_ab import digest

LEGACY = "a64d8235b2e1d8b43351928924dd7bd2018c31a8328d21af182083fdec4c1ae9"
FRAGMENTS = d.ROOT / "fragments-v1"
PATHS = {"fragments": FRAGMENTS / "deepseek.json", "full": f.ROOT / "deepseek.json"}


def inputs():
    groups = {"fragments": d.samples(), "full": f.frozen()}
    f.require(d.fingerprint(groups["fragments"]) == LEGACY, "旧片段版本不符")
    for k, s in groups["fragments"].items():
        current = groups["full"]["V" + k]
        f.require(
            s["criterion"] == current["criterion"]
            and s["expected"] == current["expected"],
            "条件配对不符",
        )
    return groups


def run(workers=3):
    cfg = runs.config("deepseek")
    f.require(cfg["ready"], "请在本机配置 DEEPSEEK_JUDGE_API_KEY")
    groups = inputs()
    records = {}
    pending = []

    def save(group, state):
        obj = records[group]
        obj.update(state=state, updated=time.time())
        d.save(PATHS[group], obj, required=True)

    for group, cases in groups.items():
        path = PATHS[group]
        path.parent.mkdir(exist_ok=True)
        order = sorted(cases)
        random.Random(556901).shuffle(order)
        stamp = dict(
            corpus=d.fingerprint(cases),
            model="deepseek",
            config=cfg,
            version="A",
            system=digest(messages(cases[order[0]])[0]),
            policy=judge.AUTO_POLICY,
            order=order,
        )
        obj = d.load(path) if path.exists() else dict(stamp=stamp, rows={}, history={})
        f.require(obj["stamp"] == stamp, "配置或版本不一致")
        records[group] = obj
        for k in order:
            s = cases[k]
            req = s["request"]
            f.require(
                d.fingerprint(req) == s["input_hash"]
                and sum(map(len, req["docs"].values()))
                <= judge.text_limit(req["task"], cfg),
                "输入超长或变化",
            )
            prev = obj["rows"].get(k)
            if prev and (not prev.get("transient") or obj["history"].get(k)):
                continue
            pending.append((group, k))
    random.Random(721).shuffle(pending)
    if not pending:
        print("没有待判定样本")
        return
    for group in {t[0] for t in pending}:
        save(group, "running")

    def ask(g, k):
        start = time.time()
        s = groups[g][k]
        v = runs.request("deepseek", cfg, s, client)
        v.update(input_hash=s["input_hash"], started=start, ended=time.time())
        if v["decision"] == "ERROR" and any(
            t.startswith("HTTP ") or "Timeout" in t or "Connect" in t
            for t in v["attempts"]
        ):
            v["transient"] = True
        return v

    with (
        httpx.Client(follow_redirects=False) as client,
        ThreadPoolExecutor(max_workers=workers) as pool,
    ):
        active = {}
        stopped = False
        while active or (pending and not stopped):
            limit = (
                workers
                if any(
                    v["decision"] in d.DECISIONS
                    for obj in records.values()
                    for v in obj["rows"].values()
                )
                else 1
            )
            while pending and not stopped and len(active) < limit:
                g, k = pending.pop()
                active[pool.submit(ask, g, k)] = (g, k)
            for future in wait(active, return_when=FIRST_COMPLETED).done:
                g, k = active.pop(future)
                obj = records[g]
                v = future.result()
                if k in obj["rows"]:
                    obj["history"].setdefault(k, []).append(obj["rows"][k])
                obj["rows"][k] = v
                save(g, "running")
                print(
                    g,
                    len(obj["rows"]),
                    k,
                    v["decision"],
                    v["attempts"],
                    v.get("response_model"),
                    v["elapsed_s"],
                    flush=True,
                )
                if v.get("transient") or (
                    v["decision"] == "ERROR"
                    and not any(
                        row["decision"] in d.DECISIONS
                        for rec in records.values()
                        for row in rec["rows"].values()
                    )
                ):
                    stopped = True
    for g, obj in records.items():
        save(
            g,
            "finished"
            if len(obj["rows"]) == 30
            and not any(r.get("transient") for r in obj["rows"].values())
            else "paused",
        )


if __name__ == "__main__":
    import msvcrt

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=3)
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args()
    if not args.run:
        print({k: len(v) for k, v in inputs().items()})
    else:
        with (f.ROOT / "deepseek.lock").open("a+b") as lock:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            run(args.workers)
