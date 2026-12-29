"""Replay only the 41 unresolved nine-task Qwen items. Network requires --run."""

import argparse
import sqlite3
from collections import Counter
from contextlib import closing, contextmanager

import httpx
from agenteval import (
    benchmark as b,
    diagnostic_runs as api,
    line_api,
    scoring,
    store,
    triple,
)
from agenteval.reading import CACHE
from scripts import qwen_audit as audit
from scripts.qwen_supplement import checked


class FrozenStore(store.Store):
    def __init__(self):
        self.root = store.home()
        self.path = self.root / "eval.sqlite3"

    @contextmanager
    def tx(self, lock=False):
        if lock:
            raise ValueError("只读")
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)) as con:
            con.row_factory = sqlite3.Row
            yield con


def plan():
    db = FrozenStore()
    original = triple.read(CACHE / "nine.json")
    entries = audit.load(audit.ROOT / "plan.json")
    if b.digest(entries) != audit.PLAN or original["stamp"]["plan"] != audit.PLAN:
        raise ValueError("原始清单不匹配")
    cfg = dict(api.config("qwen"), triple_protocol=line_api.TRIPLE_PROTOCOL)
    prev = triple.read(db.root / "qwen-supplement-v2/results.json")

    def settings(c):
        return {k: v for k, v in c.items() if k != "ready"}

    if settings(cfg) != settings(prev["config"]):
        raise ValueError("与上次 13 条补评配置不同")
    jobs = {}
    for entry in entries:
        k, ag, rid, ver = (entry[f] for f in ("key", "agent", "run", "version"))
        task = db.task(rid)
        docs = db.docs(rid, ver)
        if (
            entry["task"] != b.digest(task)
            or entry["docs"] != b.digest(list(docs.items()))
            or task != b.catalog()[k]
            or db.unreadable(rid, ver)
            or sum(map(len, docs.values())) > cfg["main_full_text_limit"]
        ):
            raise ValueError("冻结输入不匹配 " + k + ag)
        match = [
            r
            for r in original["scores"]
            if (r["task"], r["agent"], r["run"], r["version"]) == (k, ag, rid, ver)
        ]
        if len(match) != 1:
            raise ValueError("运行不匹配")
        items = {i["id"]: (g, i) for g in task["groups"] for i in g["items"]}
        rows = {
            r["id"]: r for r in original["items"] if (r["task"], r["agent"]) == (k, ag)
        }
        if set(rows) != set(items):
            raise ValueError("原始条件不全")
        for cid in entry["ids"]:
            ident = ag + "-" + cid
            record = audit.load(audit.ROOT / "replay" / (ident + ".json"))
            g, i = items[cid]
            v = record["value"]
            if (
                record["version"] != b.digest(original["stamp"])
                or record["input"] != b.digest([(task, g, i), list(docs.items())])
                or rows[cid]["rule"]
                or audit.verdict(v) != rows[cid]["new"]
            ):
                raise ValueError("原始结果不匹配 " + ident)
            if v["decision"] == "ERROR":
                jobs[ident] = dict(
                    request=dict(task=task, group=g, item=i, docs=docs),
                    run=rid,
                    version=ver,
                )
    if len(jobs) != 41 or set(jobs) != {
        x["agent"] + "-" + x["id"] for x in original["items"] if x["new"] == "ERROR"
    }:
        raise ValueError("异常清单不一致")
    digest = b.digest(original)
    stamp = b.digest([digest, jobs, scoring.VERSION, settings(cfg)])
    return jobs, cfg, stamp, digest


def evaluate(run=False):
    jobs, cfg, stamp, digest = plan()
    folder = store.home() / "qwen-nine-supplement-v2"
    path = folder / "results.json"

    def load():
        batch = triple.read(path) or dict(
            stamp=stamp, source=digest, config=cfg, rows={}
        )
        if (
            batch["stamp"] != stamp
            or batch["source"] != digest
            or set(batch["rows"]) - jobs.keys()
        ):
            raise ValueError("补评来源不一致")
        for ident, v in batch["rows"].items():
            p = jobs[ident]["request"]
            checked(v, p["item"]["id"], p["docs"], cfg)
        return batch

    if not run:
        return load()
    if not cfg["ready"]:
        raise ValueError("Qwen 未就绪")
    folder.mkdir(exist_ok=True)
    with triple.exclusive(folder / "run.lock"), httpx.Client() as client:
        batch = load()
        if batch.get("current"):
            raise ValueError("有未核实的请求，需要先核对本地响应归档")
        for ident, sample in jobs.items():
            if ident in batch["rows"]:
                continue
            batch["current"] = ident
            triple.write(path, batch)
            row = api.request("qwen", cfg, sample, client)
            batch["rows"][ident] = row
            batch["current"] = None
            triple.write(path, batch)
            p = sample["request"]
            checked(row, p["item"]["id"], p["docs"], cfg)
            print(
                len(batch["rows"]), ident, row["decision"], row["attempts"], flush=True
            )
            if row["decision"] == "ERROR":
                raise RuntimeError("请求异常，暂停核对")
        return batch


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true")
    batch = evaluate(parser.parse_args().run)
    print(
        "Qwen",
        len(batch["rows"]),
        "/ 41",
        Counter(v["decision"] for v in batch["rows"].values()),
    )
