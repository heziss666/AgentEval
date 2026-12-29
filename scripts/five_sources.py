"""Frozen source check for the three Main diagnostic cohorts. No model access."""

import hashlib
import json
import sqlite3
from agenteval import benchmark, store, triple
from scripts import five_main as f, main_review48 as review

PLAN = (
    ("B09", "B01", "B18", "B29", "B19"),
    ("B47", "B06", "B20", "B33", "B30"),
    ("B12", "B34", "B44", "B16", "B11"),
)
RUNS = {
    "Nd": "2ff0ae202e954763b4f88c34ef989be0",
    "Pc": "bb8df43396764969bef82ef1a47fd950",
    "Pd": "a7ecc26440d940989b12c26cb535c6b0",
    "Ed": "08612440e5404b389c5c8f8062bff28b",
    "Ec": "59167ed210154c1b997d1e1fd107eeb5",
    "Cd": "f9de964a70f447a0ab3e6b7daa2e5342",
    "Lc": "055015b89a7e4ac4b6ff4e7fd4d5c973",
    "Ad": "359636dc9d4d45e09fff8101994b0b9b",
    "Hc": "8be4e6a8b9d34378aed11dc4fd54abce",
    "Ld": "025312825f654cd1ad8c64657c083cda",
    "Ac": "b881f6d954d24f6ba0d1081b53b22827",
    "Wd": "6530f1e88c7b49d79269c02c569ddc53",
}
KEYS = dict(
    zip(
        sum(PLAN, ()),
        "N.03.04 P.05.03 P.02.03 E.04.03 E.03.04 C.02.04 L.02.02 A.07.02 N.01.03 H.05.02 L.03.03 E.06.01 L.03.02 A.03.03 W.04.01".split(),
        strict=True,
    )
)


def original(uid):
    code, key, _ = review.cards()[int(uid[1:]) - 1]
    f.check(KEYS[uid] == key, uid)
    rid = RUNS[code]
    root = store.home()
    (file,) = (root / "three-judges").glob("*/" + rid + "/manifest.json")
    m = triple.read(file)
    with sqlite3.connect((root / "eval.sqlite3").as_uri() + "?mode=ro", uri=True) as db:
        task = json.loads(
            db.execute(
                "select snapshot from run where id=? and exp=?",
                (rid, file.parent.parent.name),
            ).fetchone()[0]
        )
    f.check(
        benchmark.digest(task) == m["task"]
        and benchmark.digest(m["docs"]) == m["digest"],
        uid + " 冻结数据不匹配",
    )
    source = root / "jobs" / rid / "workspace"
    for filename, sha in task["hashes"].items():
        f.check(
            hashlib.sha256((source / filename).read_bytes()).hexdigest() == sha,
            filename,
        )
    ((g, i),) = [(g, i) for g in task["groups"] for i in g["items"] if i["id"] == key]
    return (
        m["docs"],
        source,
        dict(
            task=dict(prompt=task["prompt"]),
            group=dict(question=g["question"]),
            item=dict(id=key, text=i["text"]),
        ),
    )
